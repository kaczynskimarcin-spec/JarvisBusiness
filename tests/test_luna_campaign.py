"""The paid Luna path with a fake OpenAI transport: strict schema, one repair, hard budget."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app.agent_schemas import Decision, evidence_bound_schema
from app.approvals import decide
from app.bootstrap import seed
from app.capabilities import load_config
from app.execution import dispatch
from app.mock_agents import execute
from app.models import (
    Agent,
    Approval,
    BudgetAccount,
    BudgetReservation,
    CostEntry,
    Job,
    ModelRoute,
    SourceObservation,
    TeamTask,
    Workflow,
)
from app.openai_provider import OpenAIProvider
from app.product_engine import prepare_product
from app.queue import claim_job, finish_job
from app.research_contracts import EvidenceResearchPlan
from app.role_contracts import CONTRACTS
from app.workflow_controls import resume_guard
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow

LIMITS = {
    "financial-analyst": ("0.12288", 4096),
    "independent-reviewer": ("0.90112", 8192),
    "learning": ("0.016384", 16384),
    "manager": ("0.57344", 8192),
    "marketing": ("0.01024", 4096),
    "market-research": ("0.12288", 4096),
    "performance": ("0.01024", 4096),
    "product-creator": ("0.24576", 8192),
    "quality": ("0.1024", 4096),
}
NICHE = "repairable cable management clips"


def question(**values):
    return {
        "hypothesis_key": None,
        "category": "utility_3d",
        "gap": "need",
        "query": "cable clip breaks",
        "adapter": "hn",
        "rationale": "Look for reported problems",
        "acceptance_criterion": "Two attributed reports",
        **values,
    }


def plan(**values):
    return {
        "direction": "continue",
        "reason": "Collect evidence before any choice",
        "hypotheses": [],
        "questions": [question()],
        **values,
    }


def test_schema_states_the_rules_that_rejected_the_old_luna_plans():
    context = {
        "sources": [],
        "research_control": {"authorized_adapters": {"hn": {}, "github.issues": {}}},
        "coordination": {"available_agents": [{"id": "manager"}, {"id": "quality"}]},
    }
    base = CONTRACTS["manager"].model_json_schema()
    defs = evidence_bound_schema(base, json.dumps(context))["$defs"]
    fields = defs["EvidenceQuestion"]["properties"]
    assert fields["hypothesis_key"] == {"type": "null"}
    assert "null" not in json.dumps(fields["category"])
    assert fields["adapter"]["enum"] == ["github.issues", "hn"]
    assert defs["TaskProposal"]["properties"]["agent_id"]["enum"] == ["manager", "quality"]
    assert defs["MessageProposal"]["properties"]["recipient"]["enum"][-1] == "owner"
    context["sources"] = [{"id": str(uuid.uuid4())}]
    defs = evidence_bound_schema(base, json.dumps(context))["$defs"]
    assert defs["EvidenceQuestion"]["properties"]["hypothesis_key"] != {"type": "null"}


def test_research_plan_is_narrowed_but_never_widened():
    unknown = EvidenceResearchPlan.model_validate(plan(questions=[question(hypothesis_key="x")]))
    assert unknown.questions[0].hypothesis_key is None
    assert EvidenceResearchPlan.model_validate(plan(direction="stop")).questions == []
    with pytest.raises(ValueError, match="unique hypotheses"):
        EvidenceResearchPlan.model_validate(
            plan(questions=[question(hypothesis_key="x", category=None)])
        )


def live(settings, budget="0.5"):
    return settings.model_copy(
        update={
            "mode": "LIVE",
            "paid_calls_enabled": True,
            "api_budget": Decimal(budget),
            "openai_api_key": SecretStr("offline-fake-key"),
            "usd_pln_rate": Decimal(load_config("models.json")["fx"]["usd_pln"]),
            "fx_valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }
    )


def start(factory, settings, *, cost="0.25", sources=2):
    with factory.begin() as s:
        seed(s)
        for agent in s.scalars(select(Agent)):
            limit, tokens = LIMITS[agent.id]
            agent.task_limit_usd, agent.max_output_tokens = Decimal(limit), tokens
        for account in s.scalars(select(BudgetAccount)):
            limit = LIMITS.get(account.key.removeprefix("agent:"), ("1",))[0]
            account.limit_usd = Decimal(1) if account.key == "system" else Decimal(limit)
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = route.id.endswith(".test.openai.3")
        for index in range(sources):
            s.add(
                SourceObservation(
                    fingerprint=str(index) * 64,
                    niche=NICHE,
                    url=f"https://example.org/{index}",
                    title="Synthetic cable clip report",
                    excerpt="Synthetic fixture: the clip broke and cannot be repaired",
                    evidence_type="public_discussion",
                    reliability="unverified",
                    provenance={"simulation": True},
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Offline Luna path",
                objective="Verify the paid path without any network",
                niches=[NICHE],
                provider="openai",
                max_cost_usd=Decimal(cost),
                max_steps=16,
                autonomous=True,
                start_paused=True,
                generation={"formats": ["html"]},
            ),
            "offline-luna",
        )
        wid = workflow.id
    advance_workflows(factory, settings)
    with factory.begin() as s:
        # Prepared is not started: no job exists before the owner's grant and start.
        assert s.scalar(select(func.count()).select_from(Job)) == 0
        grant = s.scalar(select(Approval).where(Approval.status == "pending"))
        assert grant.kind == "campaign_execution"
        decide(s, grant.id, Decision(decision="approve", reason="Offline transport only"))
    with factory.begin() as s:
        workflow = s.get(Workflow, wid)
        resume_guard(s, workflow)
        workflow.status = "running"
    return wid


def body(text, *, usage, status="completed"):
    return {
        "id": "resp-" + uuid.uuid4().hex,
        "object": "response",
        "created_at": 1,
        "status": status,
        "incomplete_details": None if status == "completed" else {"reason": "max_output_tokens"},
        "model": "gpt-6-luna",
        "output": [
            {
                "id": "msg",
                "type": "message",
                "role": "assistant",
                "status": status,
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ],
        "usage": {
            "input_tokens": usage[0],
            "output_tokens": usage[1],
            "total_tokens": sum(usage),
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }


def step(factory, settings, respond, requests, usage=(6000, 1200)):
    """One worker tick; the real adapter runs, only its HTTP transport is fake."""
    advance_workflows(factory, settings)
    claim = claim_job(factory, "offline-luna", settings=settings)
    if not claim:
        return None
    dispatch(factory, claim, settings)

    def handle(request):
        requests.append(json.loads(request.content))
        text, status = respond(claim)
        return httpx2.Response(200, json=body(text, usage=usage, status=status))

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        outcome = OpenAIProvider(api_key="fake", authorized=True, http_client=client).execute(
            claim.snapshot, claim.payload["text"], "offline"
        )
    finish_job(factory, claim, prepare_product(outcome, claim.snapshot, claim.payload["text"]))
    return claim


def answer(claim, research=None):
    result = execute(claim.snapshot, claim.payload["text"])["result"]
    allowed = CONTRACTS[claim.snapshot["role"]].model_fields
    result = {key: value for key, value in result.items() if key in allowed}
    if claim.snapshot["role"] in {"manager", "independent_reviewer"}:
        result.update(recommendation="proceed", blockers=[])
    if research and claim.snapshot["team_phase"] == "planning":
        result["collaboration"]["research_plan"] = research
    return json.dumps(result), "completed"


def test_all_nine_roles_fit_current_limits_on_luna(factory, settings):
    settings, requests, roles = live(settings), [], set()
    wid = start(factory, settings)
    for _ in range(40):
        claim = step(factory, settings, answer, requests)
        if claim:
            roles.add(claim.snapshot["role"])
        with factory() as s:
            w = s.get(Workflow, wid)
            assert w.status in {"running", "completed"}, (
                w.error_code,
                w.brief.get("execution_blocker"),
                [(j.agent_id, j.error_code) for j in s.scalars(select(Job))],
            )
            if w.status == "completed":
                break
    assert w.status == "completed" and len(roles) == 9
    for request in requests:
        assert request["model"] == "gpt-6-luna"
        assert request["text"]["format"]["type"] == "json_schema"
        assert request["text"]["format"]["strict"] is True
    with factory() as s:
        assert s.scalar(select(func.sum(CostEntry.amount))) <= Decimal("0.25")
        assert not s.scalar(select(Approval).where(Approval.status == "pending"))


@pytest.mark.parametrize("fault", ["cut", "contract", "graph"])
def test_bad_or_cut_response_is_repaired_once_then_stops(factory, settings, fault):
    settings, requests = live(settings), []
    wid = start(factory, settings)

    def broken(claim):
        text, _ = answer(claim)
        if fault == "cut":
            return text[:200], "incomplete"
        value = json.loads(text)
        if fault == "contract":
            value["collaboration"]["complete"] = True
        else:
            value["collaboration"]["tasks"][0]["depends_on"] = ["missing"]
        return json.dumps(value), "completed"

    for _ in range(6):
        step(factory, settings, broken, requests)
    assert len(requests) == 2
    feedback = json.loads(requests[1]["input"][0]["content"][0]["text"])["coordination"][
        "recovery_feedback"
    ]
    if fault == "cut":
        assert feedback["error_code"] == "openai_incomplete"
        assert "shorter" in feedback["instruction"]
    elif fault == "contract":
        errors = feedback["provider_diagnostics"]["validation_errors"]
        assert errors[0]["rule"] == "Completion cannot add new tasks"
    else:
        assert feedback["error_code"] == "task_dependency_not_found"
    with factory() as s:
        assert s.get(Workflow, wid).status == "failed"
        # Both paid attempts are accounted for and nothing stays reserved.
        assert s.scalar(select(func.count()).select_from(CostEntry)) == 2
        assert not s.scalar(select(BudgetReservation).where(BudgetReservation.status == "held"))


def test_repaired_graph_continues(factory, settings):
    settings, requests = live(settings), []
    wid = start(factory, settings)

    def respond(claim):
        text, status = answer(claim, plan(questions=[question(adapter="hn", category="document")]))
        if len(requests) == 1:
            value = json.loads(text)
            value["collaboration"]["tasks"][0]["depends_on"] = ["missing"]
            text = json.dumps(value)
        return text, status

    step(factory, settings, respond, requests)
    step(factory, settings, respond, requests)
    with factory.begin() as s:
        w = s.get(Workflow, wid)
        task = s.scalar(select(TeamTask).where(TeamTask.phase == "planning"))
        assert w.status == "running" and task.specification["recovery_attempts"] == 1


def test_repair_that_does_not_fit_the_budget_is_never_sent(factory, settings):
    settings, requests = live(settings), []
    # Enough for the first reservation; its real cost leaves too little for a second one.
    wid = start(factory, settings, cost="0.009")
    for _ in range(4):
        step(
            factory,
            settings,
            lambda claim: ("{", "incomplete"),
            requests,
            usage=(20000, 4096),
        )
    assert len(requests) == 1
    with factory() as s:
        w = s.get(Workflow, wid)
        assert w.status == "failed" and w.error_code == "no_affordable_route"
        assert s.scalar(select(func.count()).select_from(Job)) == 1


def test_invalid_follow_up_of_an_initial_assessment_is_repaired_on_frozen_evidence(
    factory, settings
):
    settings, requests, seen = live(settings), [], []

    def respond(claim):
        text, status = answer(claim)
        if claim.snapshot["role"] == "independent_reviewer" and not seen:
            seen.append(claim.payload["text"])
            value = json.loads(text)
            value["collaboration"] = {
                "tasks": [
                    {
                        "key": "early",
                        "agent_id": "product-creator",
                        "kind": "creation",
                        "goal": "Create before the decision",
                    }
                ]
            }
            text = json.dumps(value)
        elif claim.snapshot["role"] == "independent_reviewer":
            seen.append(claim.payload["text"])
        return text, status

    wid = start(factory, settings)
    for _ in range(12):
        step(factory, settings, respond, requests)
        if len(seen) == 2:
            break
    first, second = (json.loads(item) for item in seen)
    assert second["coordination"].pop("recovery_feedback")["error_code"] == (
        "initial_reanalysis_only"
    )
    assert second["sources"] == first["sources"]
    with factory() as s:
        assert s.get(Workflow, wid).status == "running"
