import json
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide
from app.bootstrap import seed
from app.command_center import snapshot
from app.execution import enqueue_agent
from app.main import create_app
from app.mock_agents import execute
from app.models import AuditEvent, Job, ModelRoute, WorkerHeartbeat, Workflow, WorkflowStage
from app.queue import claim_job, finish_job
from app.telemetry import campaign_handoffs, worker_heartbeat
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow

pytestmark = pytest.mark.integration


def test_campaign_handoff_requires_completed_explicit_source_and_rolls_back(factory, settings):
    with factory.begin() as s:
        seed(s)
        source, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="market-research", text="{}"), "campaign-source", settings
        )
        source_id = source.id
    claim = claim_job(factory, "handoff-test", settings=settings, only_job_id=source_id)
    assert finish_job(factory, claim, execute(claim.snapshot, claim.payload["text"]))
    with factory.begin() as s:
        target, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="financial-analyst", text="{}"), "campaign-target", settings
        )
        sources = [source_id, source_id, target.id, uuid.uuid4()]
        with s.begin_nested() as savepoint:
            campaign_handoffs(s, "campaign-software-test", target, sources)
            assert (
                s.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(AuditEvent.event == "agent.handoff")
                )
                == 1
            )
            savepoint.rollback()
        assert (
            s.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event == "agent.handoff")
            )
            == 0
        )
        campaign_handoffs(s, "campaign-software-test", target, sources)
        event = s.scalar(select(AuditEvent).where(AuditEvent.event == "agent.handoff"))
        assert event.details["campaign_id"] == "campaign-software-test"
        assert event.details["source_job_id"] == str(source_id)
        assert event.details["target_job_id"] == str(target.id)
        assert event.details["simulation"] is True


def test_agent_can_control_queued_work_while_another_task_is_running(factory, settings):
    with factory.begin() as s:
        seed(s)
        first, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="market-research", text="{}"),
            "first-concurrent-task",
            settings,
        )
        first_id = first.id
    claim = claim_job(factory, "command-test", settings=settings, only_job_id=first_id)
    assert claim is not None
    with factory.begin() as s:
        second, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="market-research", text="{}"),
            "second-concurrent-task",
            settings,
        )
        data = snapshot(s, settings)
        agent = next(a for a in data["agents"] if a["id"] == "market-research")
        assert agent["current_job"]["id"] == first_id
        assert agent["status"] == "running"
        assert agent["active_job_count"] == 2
        assert {j["id"] for j in agent["active_jobs"]} == {first_id, second.id}


def test_snapshot_auth_empty_truth_and_no_secret_settings(factory, pg_engine, settings):
    with factory.begin() as s:
        seed(s)
    private = settings.model_copy(update={"openai_api_key": SecretStr("never-expose-this-fixture")})
    with TestClient(create_app(private, pg_engine)) as client:
        assert client.get("/v1/command-center").status_code == 401
        assert client.get("/v1/command-center/agents/manager").status_code == 401
        headers = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
        result = client.get("/v1/command-center", headers=headers)
        assert result.status_code == 200
        data = result.json()
        assert len(data["agents"]) == 9
        assert all(a["status"] == "idle" and a["provider"] == "mock" for a in data["agents"])
        assert data["metrics"]["jobs"] == 0
        assert data["metrics"]["average_duration_seconds"] is None
        assert data["infrastructure"]["worker"] == "unknown"
        assert data["infrastructure"]["n8n"] == "not_monitored"
        assert data["campaign"]["screened"] == data["campaign"]["products"] == 0
        assert "never-expose-this-fixture" not in result.text
        assert client.get("/v1/command-center/agents/missing", headers=headers).status_code == 404
        detail = client.get("/v1/command-center/agents/manager", headers=headers).json()
        assert detail["prompts"][0]["content"] and detail["jobs"] == []


def test_worker_telemetry_expiry_stop_and_upsert(factory, settings):
    with factory.begin() as s:
        seed(s)
    worker_heartbeat(factory, "test-worker", "MOCK")
    worker_heartbeat(factory, "test-worker", "MOCK", uuid.uuid4())
    with factory.begin() as s:
        assert s.scalar(select(func.count()).select_from(WorkerHeartbeat)) == 1
        assert snapshot(s, settings)["infrastructure"]["worker"] == "online"
        beat = s.get(WorkerHeartbeat, "test-worker")
        beat.seen_at = s.scalar(select(func.now())) - timedelta(seconds=31)
    with factory() as s:
        assert snapshot(s, settings)["infrastructure"]["worker"] == "offline"
    worker_heartbeat(factory, "test-worker", "MOCK", stopped=True)
    with factory() as s:
        assert snapshot(s, settings)["infrastructure"]["worker_count"] == 0


def test_real_mock_workflow_emits_transactional_handoffs_without_anchoring(factory, settings):
    with factory.begin() as s:
        seed(s)
        # Full artifact/QA receipts now exceed the old 16 KiB mock fixture.
        # This test covers telemetry, retaining the normal bounded 64 KiB admission.
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "mock")):
            route.max_input_tokens = 65536
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Telemetry software test", niches=["ui test"], orchestration="legacy"
            ),
            "telemetry-workflow",
        )
        workflow_id = workflow.id
    advance_workflows(factory, settings)
    with factory() as s:
        assert (
            s.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event == "agent.handoff")
            )
            == 0
        )
    for _ in range(25):
        advance_workflows(factory, settings)
        with factory.begin() as s:
            workflow = s.get(Workflow, workflow_id)
            if workflow.status == "waiting_approval":
                decide(
                    s,
                    workflow.gate_approval_id,
                    Decision(decision="approve", reason="Offline Mock test only"),
                )
            if workflow.status == "completed":
                break
        claim = claim_job(factory, "telemetry-test", settings=settings)
        if claim:
            assert claim.snapshot["route"]["provider"] == "mock"
            assert finish_job(factory, claim, execute(claim.snapshot, claim.payload["text"]))
    with factory() as s:
        workflow = s.get(Workflow, workflow_id)
        assert workflow.status == "completed", (
            workflow.error_code,
            [(j.status, j.error_code, j.agent_id) for j in s.scalars(select(Job))],
        )
        handoffs = s.scalars(select(AuditEvent).where(AuditEvent.event == "agent.handoff")).all()
        assert handoffs
        ids = {e.id for e in handoffs}
        for event in handoffs:
            source = s.get(Job, uuid.UUID(event.details["source_job_id"]))
            target = s.get(Job, uuid.UUID(event.details["target_job_id"]))
            assert source.status == "succeeded"
            assert source.agent_id == event.details["source_agent"]
            assert target.agent_id == event.details["target_agent"]
            assert event.details["simulation"] is True
            assert event.details["workflow_id"] == str(workflow_id)
        assert not any(
            e.details["source_agent"] == "manager"
            and e.details["target_agent"] == "independent-reviewer"
            for e in handoffs
        )
        stage_jobs = s.execute(
            select(WorkflowStage, Job).join(Job).where(WorkflowStage.workflow_id == workflow_id)
        ).all()
        first = {stage.stage: job for stage, job in stage_jobs}
        assert first["manager"].payload == first["reviewer"].payload
        data = snapshot(s, settings, workflow_id)
        assert data["independent_first_inputs_equal"] is True
        assert data["selected_workflow"]["completed_stages"] == 11
        assert (
            data["campaign"]["screened"]
            == data["campaign"]["analyzed"]
            == data["campaign"]["products"]
            == 0
        )
        assert data["metrics"]["spent_usd"] == "0E-8"
        assert data["agents"][0]["usage"].get("openai") is None
        assert all(
            json.loads(e.details and json.dumps(e.details))["kind"] in ("result", "control")
            for e in handoffs
        )
    advance_workflows(factory, settings)
    with factory() as s:
        assert {
            e.id for e in s.scalars(select(AuditEvent).where(AuditEvent.event == "agent.handoff"))
        } == ids


def test_snapshot_respects_missing_workflow_and_owner_controls(factory, pg_engine, settings):
    with factory.begin() as s:
        seed(s)
        w = create_workflow(
            s, WorkflowCreate(title="Control test", niches=["ui test"]), "control-test"
        )
        wid = w.id
    private = settings.model_copy(update={"owner_token": SecretStr("test-owner-token-" + "x" * 32)})
    with TestClient(create_app(private, pg_engine)) as client:
        headers = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
        assert (
            client.post(
                f"/v1/workflows/{wid}/control", headers=headers, json={"action": "pause"}
            ).status_code
            == 403
        )
        headers["X-Owner-Token"] = private.owner_token.get_secret_value()
        for action, state in (("pause", "paused"), ("resume", "running"), ("stop", "stopped")):
            assert (
                client.post(
                    f"/v1/workflows/{wid}/control", headers=headers, json={"action": action}
                ).status_code
                == 200
            )
            assert (
                client.get(f"/v1/command-center?workflow_id={wid}", headers=headers).json()[
                    "selected_workflow"
                ]["status"]
                == state
            )
        assert (
            client.get(
                f"/v1/command-center?workflow_id={uuid.uuid4()}", headers=headers
            ).status_code
            == 404
        )
