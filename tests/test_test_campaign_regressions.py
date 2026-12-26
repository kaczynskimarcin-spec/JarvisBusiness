"""Local-only regression coverage for TEST campaign failures and projections."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision, evidence_bound_schema
from app.approvals import decide
from app.bootstrap import seed
from app.command_center import snapshot
from app.execution import enqueue_agent
from app.models import (
    Agent,
    AgentMemory,
    BudgetAccount,
    CostEntry,
    Job,
    ModelRoute,
    Run,
    SourceObservation,
    WorkflowStage,
)
from app.openai_provider import OpenAIProvider
from app.queue import claim_job, finish_job
from app.role_contracts import ResearchOutput
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow


def test_source_enum_is_request_scoped_in_nested_provider_schema():
    given, historical = str(uuid.uuid4()), str(uuid.uuid4())
    original = ResearchOutput.model_json_schema()
    text = json.dumps({"sources": [{"id": given}], "agent_memory": [{"id": historical}]})
    schema = evidence_bound_schema(original, text)
    refs = schema["$defs"]["Finding"]["properties"]["evidence_ids"]
    assert refs["items"]["enum"] == [given]
    assert "enum" not in original["$defs"]["Finding"]["properties"]["evidence_ids"]["items"]
    empty = evidence_bound_schema(original, "{}")
    assert empty["$defs"]["Finding"]["properties"]["evidence_ids"]["maxItems"] == 0


def test_sdk_sends_source_constraints_without_network():
    given = str(uuid.uuid4())
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={
                "id": "resp-test",
                "object": "response",
                "created_at": 1,
                "status": "completed",
                "model": "gpt-6-luna",
                "output": [
                    {
                        "id": "msg-test",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {"findings": [], "limitations": [], "collaboration": None}
                                ),
                                "annotations": [],
                            }
                        ],
                    }
                ],
            },
        )

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        provider = OpenAIProvider(api_key="fake", authorized=True, http_client=client)
        result = provider.execute(
            {
                "role": "market_research",
                "instructions": "Test",
                "route": {"model": "gpt-6-luna", "max_output_tokens": 2048},
            },
            json.dumps({"sources": [{"id": given}]}),
            "offline",
        )
    assert result["status"] == "succeeded" and len(requests) == 1
    schema = requests[0]["text"]["format"]["schema"]
    assert schema["$defs"]["Finding"]["properties"]["evidence_ids"]["items"]["enum"] == [given]


@pytest.mark.parametrize("kind", ["malformed", "missing", "outside", "valid"])
def test_host_reference_validation_preserves_billing_and_prevents_replay(factory, settings, kind):
    prepared = settings.model_copy(update={"mode": "APPROVAL_REQUIRED", "api_budget": Decimal(1)})
    source_id = uuid.uuid4()
    with factory.begin() as s:
        seed(s)
        source = SourceObservation(
            id=source_id,
            fingerprint="a" * 64,
            niche="test niche",
            url="https://example.org/source",
            title="Test",
            excerpt="Test data",
            evidence_type="public_discussion",
            reliability="low",
            provenance={},
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        s.add(source)
        s.get(Agent, "manager").task_limit_usd = 1
        for key in ("system", "agent:manager"):
            s.get(BudgetAccount, key).limit_usd = 1
        s.get(ModelRoute, "manager.test.openai.3").enabled = True
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(
                agent_id="manager",
                provider="openai",
                text=json.dumps({"sources": [] if kind == "outside" else [{"id": str(source_id)}]}),
                max_cost_usd="1",
                max_attempts=1,
            ),
            "evidence-billing-test",
            prepared,
        )
        decide(s, job.approval_id, Decision(decision="approve", reason="Offline fake outcome only"))
        job_id = job.id
    claim = claim_job(factory, "offline-worker", settings=prepared, only_job_id=job_id)
    ref = (
        "not-a-uuid"
        if kind == "malformed"
        else str(uuid.uuid4())
        if kind == "missing"
        else str(source_id)
    )
    outcome = {
        "status": "succeeded",
        "billing": "known",
        "retryable": False,
        "usage": {"input_tokens": 100, "output_tokens": 100},
        "result": {
            "recommendation": "research_more",
            "reasons": [],
            "evidence_ids": [ref],
            "confidence": "low",
            "blockers": [],
            "collaboration": None,
        },
    }
    assert finish_job(factory, claim, outcome)
    assert not finish_job(factory, claim, outcome)
    with factory() as s:
        job = s.get(Job, job_id)
        assert job.attempts == 1
        assert job.status == ("succeeded" if kind == "valid" else "failed")
        assert s.scalar(select(func.count()).select_from(CostEntry)) == 1
        entry = s.scalar(select(CostEntry))
        assert entry.amount == Decimal("0.00006000") and entry.state == "known"
        assert s.get(BudgetAccount, "system").held_usd == 0
        if kind != "valid":
            diag = s.get(Run, claim.run_id).usage["evidence_validation"]
            assert (
                diag[
                    "malformed_count"
                    if kind == "malformed"
                    else "missing_count"
                    if kind == "missing"
                    else "out_of_input_count"
                ]
                == 1
            )
            assert ref not in json.dumps(diag)
            assert s.scalar(select(func.count()).select_from(AgentMemory)) == 0


def test_dashboard_uses_enabled_test_routes_and_ignores_terminal_work(factory, settings):
    from app.collaboration import admit, create_internal

    with factory.begin() as s:
        seed(s)
        for route in s.scalars(select(ModelRoute)):
            route.enabled = route.id.endswith(".test.openai.3") or route.provider == "mock"
        workflow = create_workflow(
            s,
            WorkflowCreate(title="Failed test", niches=["test"], orchestration="legacy"),
            "projection-regression",
        )
        task = create_internal(
            s,
            workflow,
            "manager",
            "planning",
            "Prepare a local projection fixture",
            phase="planning",
        )
        admit(s, workflow, task, settings)
        job = s.get(Job, task.job_id)
        workflow.status = "failed"
        s.flush()
        live = settings.model_copy(update={"mode": "LIVE"})
        data = snapshot(s, live)
        assert {a["model"] for a in data["agents"]} == {"gpt-6-luna"}
        assert {a["planned_model"] for a in data["agents"]} == {"gpt-6-luna"}
        manager = next(a for a in data["agents"] if a["id"] == "manager")
        assert manager["status"] == "idle" and manager["active_job_count"] == 0
        assert manager["current_job"] is None and manager["latest_job"]["id"] == job.id
        assert job.status == "queued"  # Projection never edits history.


def test_failed_research_cannot_schedule_dependent_agents(factory, settings):
    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(title="Dependency test", niches=["test"], orchestration="legacy"),
            "dependency-regression",
        )
        job, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="market-research", text="{}"), "failed-extract", settings
        )
        job.status, job.error_code = "failed", "unverifiable_evidence_reference"
        s.add(WorkflowStage(workflow_id=workflow.id, stage="research_extract", job_id=job.id))
        workflow_id = workflow.id
    advance_workflows(factory, settings)
    from app.models import Workflow

    with factory() as s:
        assert s.get(Workflow, workflow_id).error_code == "stage_failed"
        assert s.scalar(select(func.count()).select_from(Job)) == 1
