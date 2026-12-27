"""Exercise existing role/queue/production paths with local-only synthetic API responses."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide
from app.bootstrap import seed
from app.capabilities import load_config
from app.errors import DomainError
from app.execution import dispatch, enqueue_agent
from app.mock_agents import execute
from app.models import (
    Agent,
    Approval,
    BudgetAccount,
    CostEntry,
    Job,
    ModelRoute,
    SharedExperience,
    Workflow,
)
from app.openai_provider import OpenAIProvider
from app.queue import claim_job, finish_job
from app.role_contracts import CONTRACTS
from app.role_inputs import INPUT_CONTRACTS
from app.workflows import advance_workflows


def response(result):
    return {
        "id": "resp-offline",
        "object": "response",
        "created_at": 1,
        "status": "completed",
        "model": "gpt-6-luna",
        "output": [
            {
                "id": "msg-offline",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": json.dumps(result), "annotations": []}],
            }
        ],
        "usage": {
            "input_tokens": 100,
            "output_tokens": 100,
            "total_tokens": 200,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }


def test_controller_failure_does_not_skip_other_controllers(monkeypatch, caplog):
    from app import controller_runtime

    observed = []

    def operation(name, factory, settings):
        observed.append(name)
        if name == "workflows":
            raise RuntimeError("private-payload-marker")

    monkeypatch.setattr(controller_runtime, "advance_controller", operation)
    controller_runtime.advance_controllers(None, None)
    assert observed == [
        "approvals",
        "workflows",
        "workflow_costs",
        "commerce",
        "commerce_feedback",
        "campaign_learning",
        "evaluations",
        "recovery",
    ]
    assert "private-payload-marker" not in caplog.text


def test_terminal_workflow_cannot_claim_stale_paid_job(factory, settings):
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import create_workflow

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Terminal queue regression", niches=["test"], orchestration="legacy"
            ),
            "terminal-queue",
        )
        # Historical legacy snapshot; new requests are deliberately adaptive.
        workflow.brief = {**workflow.brief, "orchestration": "legacy"}
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="manager", text="{}", workflow_id=str(workflow.id)),
            "terminal-job",
            settings,
        )
        job.execution_snapshot = {
            **job.execution_snapshot,
            "route": {**job.execution_snapshot["route"], "provider": "openai"},
        }
        workflow.status = "failed"
        job_id = job.id
    assert (
        claim_job(factory, "terminal-workflow-test", settings=settings, include_paid=True) is None
    )
    with factory() as s:
        job = s.get(Job, job_id)
        assert job.status == "queued" and job.attempts == 0
        assert s.scalar(select(func.count()).select_from(CostEntry)) == 0


@pytest.mark.parametrize("role", list(CONTRACTS))
def test_all_nine_sdk_output_contracts_and_unknown_input_rejection(role):
    result = execute({"role": role}, "{}")["result"]
    calls = []

    def handle(request):
        calls.append(json.loads(request.content))
        return httpx2.Response(200, json=response(result))

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        outcome = OpenAIProvider(api_key="fake", authorized=True, http_client=client).execute(
            {
                "role": role,
                "instructions": "Offline contract test",
                "route": {"model": "gpt-6-luna", "max_output_tokens": 8192},
            },
            "{}",
            "offline",
        )
    assert outcome["status"] == "succeeded" and len(calls) == 1
    assert calls[0]["text"]["format"]["strict"] and calls[0]["store"] is False
    CONTRACTS[role].model_validate(outcome["result"])
    with pytest.raises(ValidationError):
        INPUT_CONTRACTS[role].model_validate({"grant_owner_access": True})


def test_test_learning_lessons_and_changes_cannot_be_activated_as_real(factory, settings):
    from app.learning_memory import persist_lessons, request_lesson_activation

    with factory.begin() as s:
        seed(s)
        job, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="learning", text="{}"), "test-learning", settings
        )
        job.execution_snapshot = {
            **job.execution_snapshot,
            "route": {**job.execution_snapshot["route"], "provider": "openai"},
            "integration_test": True,
        }
        plan = {
            "scope": "strategy",
            "target": "manager",
            "baseline_version": "test-baseline",
            "settings": [{"key": "niche_selection", "value": "Require independent demand sources"}],
            "metrics": [
                {
                    "name": "quality_score",
                    "direction": "increase",
                    "target": 1,
                    "minimum_samples": 3,
                    "measurement": "Independent source coverage",
                }
            ],
            "evaluation_plan": ["Compare controlled test cohorts"],
            "rollback_plan": "Restore the previously approved baseline",
        }
        result = {
            "proposals": [],
            "lessons": [
                {
                    "conclusion": "Integration fixtures cannot establish business evidence",
                    "recommendation": "Collect independent real observations before activation",
                    "source_job_ids": [str(job.id)],
                    "scope": "strategy",
                    "change": plan,
                }
            ],
        }
        persist_lessons(
            s,
            job,
            result,
            {
                "learning_analysis": {
                    "source_jobs": [{"id": str(job.id)}],
                    "improvement_targets": {"strategy": "test-baseline"},
                }
            },
            [],
        )
        s.flush()
        rows = s.scalars(select(SharedExperience).where(SharedExperience.job_id == job.id)).all()
        assert {row.kind for row in rows} == {"lesson", "improvement"}
        assert all(row.simulation and row.content["record_state"] == "simulation" for row in rows)
        lesson = next(row for row in rows if row.kind == "lesson")
        with pytest.raises(DomainError, match="real_independent_lesson_review_required"):
            request_lesson_activation(s, lesson.id, 3600)


def test_invalid_input_is_diagnosed_before_job_or_cost_and_redacts_values(factory, settings):
    with factory.begin() as s:
        seed(s)
        with pytest.raises(DomainError, match="invalid_role_input") as failure:
            enqueue_agent(
                s,
                AgentJobCreate(
                    agent_id="product-creator",
                    text=json.dumps({"private-field-marker": "private-value-marker"}),
                ),
                "invalid-role-regression",
                settings,
            )
        assert failure.value.input_validation["role"] == "product_creator"
        assert failure.value.input_validation["errors"][0]["location"] == ["<field>"]
        assert "private-" not in json.dumps(failure.value.input_validation)
        assert s.scalar(select(func.count()).select_from(Job)) == 0
        assert s.scalar(select(func.count()).select_from(CostEntry)) == 0


@pytest.mark.parametrize("billing", ["known", "unknown"])
def test_p0_live_retry_keeps_costs_and_requires_new_job_approval(factory, settings, billing):
    from app.models import TeamTask
    from app.workflow_controls import retry
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import create_workflow

    live = settings.model_copy(
        update={
            "mode": "LIVE",
            "paid_calls_enabled": True,
            "api_budget": Decimal(1),
            "openai_api_key": SecretStr("offline-fake-key"),
            "usd_pln_rate": Decimal(load_config("models.json")["fx"]["usd_pln"]),
            "fx_valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }
    )
    with factory.begin() as s:
        seed(s)
        for agent in s.scalars(select(Agent)):
            agent.task_limit_usd = 1
        for account in s.scalars(select(BudgetAccount)):
            account.limit_usd = 1
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = route.id.endswith(".test.openai.3")
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Offline paid retry guard fixture",
                niches=["isolated fixture"],
                provider="openai",
                max_cost_usd=1,
            ),
            "p0-live-retry",
        )
        workflow_id = workflow.id
    advance_workflows(factory, live)
    with factory.begin() as s:
        job = s.scalar(select(Job))
        assert job.status == "waiting_approval"
        decide(s, job.approval_id, Decision(decision="approve", reason="Offline transport only"))
        old_id = job.id
    claim = claim_job(factory, "offline-p0", settings=live)
    assert claim is not None
    dispatch(factory, claim, live)
    assert finish_job(
        factory,
        claim,
        {
            "status": "failed",
            "error_code": "invalid_structured_output",
            "billing": billing,
            "usage": {"input_tokens": 10, "output_tokens": 0},
            "retryable": False,
            "provider_diagnostics": {
                "validation_stage": "contract",
                "validation_errors": [{"type": "missing", "location": ["recommendation"]}],
            },
        },
    )
    advance_workflows(factory, live)
    with factory.begin() as s:
        old = s.get(Job, old_id)
        workflow = s.get(Workflow, workflow_id)
        if billing == "unknown":
            with pytest.raises(DomainError, match="retry_budget_unsettled"):
                retry(s, workflow, old, live)
            assert s.scalar(select(func.count()).select_from(Job)) == 1
        else:
            task = s.scalar(select(TeamTask).where(TeamTask.job_id == old.id))
            task.specification = {**task.specification, "recovery_attempts": 1}
            ledger_before = s.scalar(select(func.sum(CostEntry.amount)))
            assert ledger_before > 0
            prepared = retry(s, workflow, old, live)
            new = s.get(Job, uuid.UUID(prepared["job_id"]))
            assert workflow.status == "paused"
            assert new.status == "waiting_approval" and new.approval_id != old.approval_id
            assert old.status == "failed" and new.id != old.id
            assert task.specification["recovery_attempts"] == 1
            feedback = json.loads(new.payload["text"])["coordination"]["recovery_feedback"]
            assert feedback["provider_diagnostics"]["validation_errors"] == [
                {"type": "missing", "location": ["recommendation"]}
            ]
            assert s.scalar(select(func.sum(CostEntry.amount))) == ledger_before
    assert claim_job(factory, "offline-p0", settings=live) is None


def test_frozen_assessment_retry_receives_own_diagnostics_without_changing_evidence():
    from app.models import TeamTask
    from app.process import enrich_input

    frozen = {"sources": [{"id": "frozen-source"}], "coordination": {"dependencies": {}}}
    feedback = {
        "provider_diagnostics": {
            "validation_errors": [{"type": "missing", "location": ["recommendation"]}]
        }
    }
    task = TeamTask(
        phase="initial_assessment",
        frozen_input=frozen,
        specification={"recovery_feedback": feedback},
    )
    context = enrich_input(None, None, task, {"other_assessor": "must not leak"}, None)
    assert context["coordination"]["recovery_feedback"] == feedback
    assert context["sources"] == frozen["sources"]
    assert "other_assessor" not in context
    assert "recovery_feedback" not in task.frozen_input["coordination"]


def test_manual_retry_is_not_blocked_by_exhausted_automatic_recovery(factory):
    from app.models import TeamTask
    from app.workflow_controls import retry_guard
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import create_workflow, prepare_autonomy

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Recovery guard regression",
                niches=["test evidence"],
                provider="openai",
                max_cost_usd=1,
                start_paused=True,
            ),
            "recovery-guard-regression",
        )
        prepare_autonomy(s, workflow)
        approval = s.scalar(select(Approval).where(Approval.kind == "campaign_execution"))
        decide(s, approval.id, Decision(decision="approve", reason="Isolated database test"))
        job = Job(
            id=uuid.uuid4(),
            idempotency_key="recovery-guard-job",
            request_hash="a" * 64,
            kind="agent.execute",
            payload={},
            status="failed",
            max_attempts=1,
            timeout_seconds=30,
            error_code="invalid_structured_output",
            agent_id="manager",
            execution_snapshot={"workflow_id": str(workflow.id), "route": {"provider": "openai"}},
        )
        s.add(job)
        s.flush()
        s.add(
            TeamTask(
                workflow_id=workflow.id,
                key="failed-manager",
                agent_id="manager",
                kind="planning",
                goal="Test recovery guard",
                job_id=job.id,
                status="failed",
                specification={"recovery_attempts": 1},
            )
        )
        s.flush()
        retry_guard(s, workflow, job)
        with pytest.raises(DomainError, match="workflow_recovery_limit"):
            retry_guard(s, workflow, job, automatic=True)


@pytest.mark.parametrize("uncertain", [False, True])
def test_remaining_budget_counts_old_attempts_pending_quotes_and_holds_once(factory, uncertain):
    from app.models import BudgetReservation, Run
    from app.process import remaining_cost
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import create_workflow

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Budget accounting regression",
                niches=["test evidence"],
                provider="openai",
                max_cost_usd=1,
                start_paused=True,
            ),
            "remaining-budget-regression",
        )
        # A failed old attempt remains in the ledger even after TeamTask.job_id changes.
        for index, status in enumerate(["failed", "running", "queued"]):
            job = Job(
                id=uuid.uuid4(),
                idempotency_key=f"remaining-budget-{index}",
                request_hash="a" * 64,
                kind="agent.execute",
                payload={},
                status=status,
                timeout_seconds=30,
                agent_id="manager",
                execution_snapshot={
                    "workflow_id": str(workflow.id),
                    "route": {"reservation_usd": "0.2"},
                },
            )
            s.add(job)
            s.flush()
            if status == "queued":
                continue
            run = Run(
                id=uuid.uuid4(),
                job_id=job.id,
                attempt=1,
                worker_id="regression",
                provider="openai",
                model="gpt-6-luna",
                status=status,
                agent_id="manager",
            )
            s.add(run)
            s.flush()
            if status == "failed":
                s.add(
                    CostEntry(
                        run_id=run.id,
                        amount=None if uncertain else Decimal("0.1"),
                        state="uncertain" if uncertain else "known",
                        currency="USD",
                        usage={},
                    )
                )
            else:
                s.add(
                    BudgetReservation(
                        run_id=run.id,
                        job_id=job.id,
                        agent_id="manager",
                        amount_usd=Decimal("0.2"),
                        status="held",
                        call_started=True,
                    )
                )
        s.flush()
        assert remaining_cost(s, workflow) == (Decimal("0") if uncertain else Decimal("0.5"))
