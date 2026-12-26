"""Exercise existing role/queue/production paths with local-only synthetic API responses."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide
from app.bootstrap import seed
from app.capabilities import load_config
from app.errors import DomainError
from app.execution import dispatch, enqueue_agent
from app.main import create_app
from app.mock_agents import execute
from app.models import (
    Agent,
    Approval,
    Artifact,
    ArtifactFile,
    BudgetAccount,
    CommerceOffer,
    CostEntry,
    Job,
    ModelRoute,
    SharedExperience,
    SourceObservation,
    Workflow,
)
from app.openai_provider import OpenAIProvider
from app.pilot_campaign import definition, prepare
from app.product_engine import prepare_product
from app.queue import claim_job, finish_job
from app.role_contracts import CONTRACTS
from app.role_inputs import INPUT_CONTRACTS
from app.telemetry import worker_heartbeat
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


def test_luna_pilot_real_blender_artifact_qa_final_review_offer_without_network(factory, settings):
    catalog = load_config("models.json")
    live = settings.model_copy(
        update={
            "mode": "LIVE",
            "paid_calls_enabled": True,
            "api_budget": Decimal(1),
            "openai_api_key": SecretStr("offline-fake-key"),
            "owner_token": SecretStr("o" * 40),
            "usd_pln_rate": Decimal(catalog["fx"]["usd_pln"]),
            "fx_valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }
    )
    with factory.begin() as s:
        seed(s)
        _, candidates = definition()
        source = SourceObservation(
            id=uuid.uuid4(),
            fingerprint="d" * 64,
            niche=candidates[0]["niche"],
            url="https://example.org/test-discussion",
            title="3D printer tolerance test discussion",
            excerpt="Test integration source, no sales",
            evidence_type="public_discussion",
            reliability="low",
            provenance={
                "simulation": True,
                "owner_import": True,
                "market_signals": [
                    {
                        "kind": "competitor",
                        "entity": "Offline fixture alternative",
                        "quote": "Isolated asking-price fixture, not a sale",
                        "asking_price": "7.50",
                        "currency": "USD",
                    }
                ],
            },
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        s.add(source)
        for agent in s.scalars(select(Agent)):
            agent.task_limit_usd = 1
            agent.max_output_tokens = 16384
        for account in s.scalars(select(BudgetAccount)):
            account.limit_usd = 1
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = route.id.endswith(".test.openai.3")
        s.flush()
        plan = prepare(s, live)
        decide(
            s,
            uuid.UUID(plan["approval_id"]),
            Decision(decision="approve", reason="Isolated offline regression, no real API"),
        )
        workflow_id = uuid.UUID(plan["workflow_id"])
    worker_heartbeat(factory, "offline-regression", "LIVE")
    with TestClient(create_app(live, factory.kw["bind"])) as api:
        result = api.post(
            "/v1/campaign-pilot/start",
            json={},
            headers={
                "Authorization": "Bearer " + live.api_token.get_secret_value(),
                "X-Owner-Token": "o" * 40,
            },
        )
        assert result.status_code == 200
    observed = []
    for _ in range(24):
        advance_workflows(factory, live)
        with factory.begin() as s:
            workflow = s.get(Workflow, workflow_id)
            assert workflow.status != "failed", (
                workflow.error_code,
                observed,
                [
                    (j.execution_snapshot.get("stage"), j.status, j.error_code)
                    for j in s.scalars(select(Job))
                ],
            )
            if workflow.status == "waiting_approval":
                gate = s.get(Approval, workflow.gate_approval_id)
                assert gate.kind == "workflow_product"
                decide(s, gate.id, Decision(decision="approve", reason="Offline artifact only"))
            if workflow.status == "completed":
                break
        claim = claim_job(factory, "offline-regression", settings=live)
        if not claim:
            continue
        assert claim.snapshot["route"]["model"] == "gpt-6-luna"
        context = json.loads(claim.payload["text"])
        role = claim.snapshot["role"]
        INPUT_CONTRACTS[role].model_validate(context)
        value = execute(claim.snapshot, claim.payload["text"])["result"]
        if role in {"manager", "independent_reviewer"}:
            value.update(recommendation="proceed", blockers=[])
        if role == "product_creator":
            value["generation"] = {
                "design": {
                    "rationale": "Simple bounded original solid for a local integration test",
                    "solid": {
                        "nodes": [{"id": "solid", "operation": "box", "size_mm": [40, 30, 12]}],
                        "output": "solid",
                    },
                },
            }
        dispatch(factory, claim, live)  # Durable gate, no network in dispatch.
        with httpx2.Client(
            transport=httpx2.MockTransport(
                lambda request, value=value: httpx2.Response(200, json=response(value))
            )
        ) as client:
            outcome = OpenAIProvider(api_key="fake", authorized=True, http_client=client).execute(
                claim.snapshot, claim.payload["text"], claim.idempotency_key
            )
        outcome = prepare_product(outcome, claim.snapshot, claim.payload["text"])
        assert finish_job(factory, claim, outcome)
        assert not finish_job(factory, claim, outcome)
        observed.append(claim.snapshot["stage"])
    with factory() as s:
        workflow = s.get(Workflow, workflow_id)
        assert workflow.status == "completed", (workflow.status, workflow.error_code, observed)
        assert (
            observed.index("quality")
            < observed.index("product_review")
            < observed.index("marketing")
        )
        assert len(observed) == 9
        artifact = s.scalar(select(Artifact).where(Artifact.workflow_id == workflow_id))
        assert artifact.manifest["integration_test"] and artifact.manifest["simulation"]
        files = s.scalars(select(ArtifactFile).where(ArtifactFile.artifact_id == artifact.id)).all()
        assert {"stl", "glb", "png"} <= {file.name.rsplit(".", 1)[-1] for file in files}
        offer = s.scalar(select(CommerceOffer))
        assert offer.snapshot["simulation"] and offer.snapshot["facts"]["title"].startswith(
            "[TEST]"
        )
        assert s.scalar(select(func.count()).select_from(CostEntry)) == 9
        assert s.get(BudgetAccount, "system").held_usd == 0
        jobs = s.scalars(select(Job)).all()
        manager = next(j for j in jobs if j.agent_id == "manager")
        reviewer = next(
            j
            for j in jobs
            if j.agent_id == "independent-reviewer" and j.execution_snapshot["stage"] == "reviewer"
        )
        assert manager.payload == reviewer.payload
        from app.learning_analysis import production_summary

        analysis = production_summary(
            s, simulation=False, since=datetime.now(UTC) - timedelta(days=1)
        )
        assert analysis["artifacts"] == 0
        assert analysis["recent_versions"] == []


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
    from app.collaboration import enrich_input
    from app.models import TeamTask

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
    from app.collaboration import remaining_cost
    from app.models import BudgetReservation, Run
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


@pytest.mark.parametrize(
    "recommendation,blockers",
    [
        ("proceed", []),
        ("reject", []),
        ("research_more", ["Missing evidence"]),
        ("proceed", ["Unresolved blocker"]),
    ],
)
def test_manager_decides_after_three_rounds_without_rewriting_reviewer(
    factory, recommendation, blockers
):
    from app.collaboration import handle_conflict, process_result, task_result, tasks_for
    from app.models import TaskConflict, TeamTask
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import create_workflow

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Final conflict decision regression",
                niches=["test evidence"],
                provider="openai",
                max_cost_usd=1,
            ),
            "final-conflict-regression",
        )
        pair = []
        for index, agent in enumerate(["manager", "independent-reviewer"]):
            job = Job(
                id=uuid.uuid4(),
                idempotency_key=f"final-conflict-{index}",
                request_hash="a" * 64,
                kind="agent.execute",
                payload={},
                status="succeeded",
                timeout_seconds=30,
                agent_id=agent,
                execution_snapshot={},
                result={
                    "recommendation": "proceed" if index == 0 else "reject",
                    "blockers": [] if index == 0 else ["Independent objection"],
                },
            )
            s.add(job)
            s.flush()
            task = TeamTask(
                id=uuid.uuid4(),
                workflow_id=workflow.id,
                key=f"assessor-{index}",
                agent_id=agent,
                kind="assessment",
                goal="Independent assessment",
                status="succeeded",
                job_id=job.id,
                specification={},
                phase="initial_assessment",
                accepted=index == 0,
                processed=True,
            )
            s.add(task)
            pair.append(task)
        s.flush()
        conflict = TaskConflict(
            workflow_id=workflow.id,
            topic="initial-assessments",
            round=3,
            status="open",
            state={"initial_tasks": [str(t.id) for t in pair]},
        )
        s.add(conflict)
        s.flush()
        reviewer_result = dict(task_result(s, pair[1]))
        handle_conflict(s, workflow, pair)
        assert workflow.status == "running" and not workflow.gate_approval_id
        final = s.get(TeamTask, uuid.UUID(conflict.state["final_manager_task"]))
        assert final.agent_id == "manager" and final.specification["final_conflict_decision"]
        count = len(tasks_for(s, workflow))
        handle_conflict(s, workflow, pair)
        assert len(tasks_for(s, workflow)) == count
        job = Job(
            id=uuid.uuid4(),
            idempotency_key="final-conflict-decision",
            request_hash="a" * 64,
            kind="agent.execute",
            payload={},
            status="succeeded",
            timeout_seconds=30,
            agent_id="manager",
            execution_snapshot={},
            result={"recommendation": recommendation, "blockers": blockers},
        )
        s.add(job)
        s.flush()
        final.job_id = job.id
        process_result(s, workflow, final, job)
        handle_conflict(s, workflow, pair)
        assert conflict.status == "resolved" and conflict.round == 3
        assert workflow.status == (
            "running" if recommendation == "proceed" and not blockers else "stopped"
        )
        assert workflow.error_code is None
        assert task_result(s, pair[1]) == reviewer_result
        assert len(tasks_for(s, workflow)) == count
