"""Offline continuation gates on the isolated jarvis_test database."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from test_pilot_campaign import seed_source

from app.agent_schemas import Decision
from app.approvals import decide
from app.capabilities import load_config
from app.execution import dispatch
from app.main import create_app
from app.mock_agents import execute
from app.models import Agent, Approval, BudgetAccount, CostEntry, Job, ModelRoute, Workflow
from app.pilot_campaign import prepare
from app.pilot_resume import prepare_resume
from app.queue import claim_job, finish_job
from app.telemetry import worker_heartbeat
from app.workflows import advance_workflows


@pytest.fixture
def stopped_pilot(factory, settings):
    live = settings.model_copy(
        update={
            "mode": "LIVE",
            "paid_calls_enabled": True,
            "api_budget": Decimal(1),
            "openai_api_key": SecretStr("offline-only"),
            "owner_token": SecretStr("o" * 40),
            "usd_pln_rate": Decimal(load_config("models.json")["fx"]["usd_pln"]),
            "fx_valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }
    )
    with factory.begin() as s:
        seed_source(s)
        for agent in s.scalars(select(Agent)):
            agent.task_limit_usd = 1
            agent.max_output_tokens = 16384
        for account in s.scalars(select(BudgetAccount)):
            account.limit_usd = 1
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = route.id.endswith(".test.openai.3")
        plan = prepare(s, live)
        decide(
            s,
            uuid.UUID(plan["approval_id"]),
            Decision(decision="approve", reason="Offline fixture"),
        )
        wid = uuid.UUID(plan["workflow_id"])
    worker_heartbeat(factory, "resume-regression", "LIVE")
    headers = {
        "Authorization": "Bearer " + live.api_token.get_secret_value(),
        "X-Owner-Token": "o" * 40,
    }
    with TestClient(create_app(live, factory.kw["bind"])) as api:
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 200
    for _ in range(5):
        advance_workflows(factory, live)
        claim = claim_job(factory, "resume-regression", settings=live)
        assert claim
        dispatch(factory, claim, live)  # Durable local gate only, never provider.execute.
        outcome = execute(claim.snapshot, claim.payload["text"])
        outcome["usage"] = {"input_tokens": 100, "output_tokens": 100}
        if claim.snapshot["role"] in {"manager", "independent_reviewer"}:
            outcome["result"].update(recommendation="proceed", blockers=[])
        assert finish_job(factory, claim, outcome)
    advance_workflows(factory, live)
    with factory.begin() as s:
        w = s.get(Workflow, wid)
        assert w.status == "waiting_approval"
        decide(
            s, w.gate_approval_id, Decision(decision="approve", reason="Offline product fixture")
        )
        w.status, w.error_code = "failed", "invalid_role_input"
        original = {
            "jobs": {str(j.id): j.result for j in s.scalars(select(Job))},
            "costs": {str(c.id): str(c.amount) for c in s.scalars(select(CostEntry))},
            "limit": str(w.max_cost_usd),
            "deadline": w.deadline,
            "gate": str(w.gate_approval_id),
            "started": w.brief["pilot_started_at"],
        }
    return live, wid, headers, original


def test_resume_preserves_results_and_budget_requires_approval_and_explicit_start(
    factory, stopped_pilot
):
    live, wid, headers, original = stopped_pilot
    with TestClient(create_app(live, factory.kw["bind"])) as api:
        assert (
            api.post(
                "/v1/campaign-pilot/resume-prepare",
                json={},
                headers={"Authorization": headers["Authorization"]},
            ).status_code
            == 403
        )
        prepared = api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers)
        assert prepared.status_code == 200, prepared.text
        data = prepared.json()
        assert data["workflow_id"] == str(wid) and data["workflow_status"] == "paused"
        assert data["approval_status"] == "pending" and not data["can_start"]
        assert data["quote"]["maximum_model_requests"] == 4
        assert [s["phase"] for s in data["quote"]["steps"]] == [
            "product",
            "quality",
            "product_review",
            "marketing",
        ]
        assert (
            api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers).json()[
                "approval_id"
            ]
            == data["approval_id"]
        )
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 403
        assert (
            api.post(
                f"/v1/workflows/{wid}/control", json={"action": "resume"}, headers=headers
            ).status_code
            == 403
        )
        advance_workflows(factory, live)
        assert claim_job(factory, "must-not-call", settings=live) is None
        with factory.begin() as s:
            decide(
                s,
                uuid.UUID(data["approval_id"]),
                Decision(decision="approve", reason="Isolated offline continuation"),
            )
            assert s.get(Workflow, wid).status == "paused"
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 200
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 403
    advance_workflows(factory, live)
    with factory() as s:
        w = s.get(Workflow, wid)
        assert str(w.max_cost_usd) == original["limit"] and w.deadline == original["deadline"]
        assert (
            str(w.gate_approval_id) == original["gate"]
            and w.brief["pilot_started_at"] == original["started"]
        )
        jobs = s.scalars(select(Job)).all()
        assert len(jobs) == 6
        assert [j.execution_snapshot["stage"] for j in jobs if j.status != "succeeded"] == [
            "product"
        ]
        assert {str(j.id): j.result for j in jobs if str(j.id) in original["jobs"]} == original[
            "jobs"
        ]
        assert {str(c.id): str(c.amount) for c in s.scalars(select(CostEntry))} == original["costs"]


@pytest.mark.parametrize("change", ["result", "held", "gate", "unknown_cost"])
def test_resume_blocks_changed_or_uncertain_checkpoint(factory, stopped_pilot, change):
    live, wid, headers, _ = stopped_pilot
    with factory.begin() as s:
        prepare_resume(s)
    with factory.begin() as s:
        w = s.get(Workflow, wid)
        if change == "result":
            job = s.scalar(select(Job).where(Job.agent_id == "market-research"))
            job.result = {**job.result, "limitations": ["changed after preparation"]}
        elif change == "held":
            s.get(BudgetAccount, "campaign:" + w.brief["research_portfolio_id"]).held_usd = Decimal(
                "0.001"
            )
        elif change == "gate":
            s.get(Approval, w.gate_approval_id).expires_at = datetime.now(UTC) - timedelta(
                seconds=1
            )
        else:
            s.scalar(select(CostEntry)).state = "uncertain"
    with TestClient(create_app(live, factory.kw["bind"])) as api:
        status = api.get("/v1/campaign-pilot", headers=headers).json()
        assert not status["can_start"] and status["blockers"]
        denied = api.post(
            f"/v1/approvals/{status['approval_id']}/decision",
            json={"decision": "approve", "reason": "Should remain blocked"},
            headers=headers,
        )
        assert denied.status_code >= 400
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 403


def test_single_product_retry_preserves_failed_attempt_and_finishes_remaining_stages(
    factory, stopped_pilot
):
    import json

    from app.models import ResearchPortfolio, WorkflowStage
    from app.product_engine import prepare_product

    live, wid, headers, original = stopped_pilot
    with TestClient(create_app(live, factory.kw["bind"])) as api:
        first = api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers).json()
        with factory.begin() as s:
            decide(
                s,
                uuid.UUID(first["approval_id"]),
                Decision(decision="approve", reason="Offline fixture"),
            )
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 200
        advance_workflows(factory, live)
        failed_claim = claim_job(factory, "product-failure-fixture", settings=live)
        dispatch(factory, failed_claim, live)
        finish_job(
            factory,
            failed_claim,
            {
                "status": "failed",
                "error_code": "product_design_scope_changed",
                "retryable": False,
                "billing": "known",
                "usage": {"input_tokens": 100, "output_tokens": 100},
            },
        )
        advance_workflows(factory, live)
        retry = api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers)
        assert retry.status_code == 200, retry.text
        data = retry.json()
        assert data["approval_status"] == "pending" and not data["can_start"]
        assert data["resume"]["production_retry"]
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 403
        assert claim_job(factory, "must-not-repeat", settings=live) is None
        with factory.begin() as s:
            w = s.get(Workflow, wid)
            root = s.get(ResearchPortfolio, uuid.UUID(w.brief["research_portfolio_id"]))
            assert root.state["execution"]["max_jobs"] == 10
            assert root.state["execution"]["max_cost_usd"] == original["limit"]
            assert len(s.scalars(select(Job)).all()) == 6
            decide(
                s,
                uuid.UUID(data["approval_id"]),
                Decision(decision="approve", reason="Offline one-time retry"),
            )
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 200
    seen = []
    for _ in range(6):
        advance_workflows(factory, live)
        claim = claim_job(factory, "retry-regression", settings=live)
        if not claim:
            continue
        seen.append(claim.snapshot["stage"])
        dispatch(factory, claim, live)
        value = execute(claim.snapshot, claim.payload["text"])
        if claim.snapshot["role"] == "product_creator":
            assert "Product response binding v1" in claim.snapshot["instructions"]
            context = json.loads(claim.payload["text"])
            value["result"]["generation"] = {
                **context["generation"],
                "design": {
                    "rationale": "Original solid for the isolated retry regression",
                    "solid": {
                        "nodes": [{"id": "box", "operation": "box", "size_mm": [40, 30, 12]}],
                        "output": "box",
                    },
                },
            }
        if claim.snapshot["role"] == "independent_reviewer":
            value["result"].update(recommendation="proceed", blockers=[])
        value["usage"] = {"input_tokens": 100, "output_tokens": 100}
        finish_job(factory, claim, prepare_product(value, claim.snapshot, claim.payload["text"]))
    advance_workflows(factory, live)
    with factory() as s:
        w = s.get(Workflow, wid)
        assert w.status == "completed", w.error_code
        assert seen == ["product", "quality", "product_review", "marketing"]
        old = s.get(Job, failed_claim.job_id)
        assert old.status == "failed" and old.attempts == 1
        stage = s.scalar(
            select(WorkflowStage).where(
                WorkflowStage.workflow_id == wid, WorkflowStage.stage == "product"
            )
        )
        assert stage.job_id != old.id
        jobs = s.scalars(select(Job)).all()
        assert len(jobs) == 10
        assert {str(j.id): j.result for j in jobs if str(j.id) in original["jobs"]} == original[
            "jobs"
        ]
        assert all(
            str(c.amount) == original["costs"][str(c.id)]
            for c in s.scalars(select(CostEntry))
            if str(c.id) in original["costs"]
        )


@pytest.mark.parametrize("previous_product_failure", [False, True])
def test_quality_resume_preserves_product_and_negative_report_then_reviews_offer(
    factory, stopped_pilot, previous_product_failure
):
    import json

    from app.models import Artifact, ResearchPortfolio, WorkflowStage
    from app.product_engine import prepare_product

    live, wid, headers, _ = stopped_pilot
    with TestClient(create_app(live, factory.kw["bind"])) as api:

        def approve_start(data):
            with factory.begin() as s:
                decide(
                    s,
                    uuid.UUID(data["approval_id"]),
                    Decision(decision="approve", reason="Isolated offline regression only"),
                )
            assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 200

        first = api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers)
        assert first.status_code == 200, first.text
        approve_start(first.json())
        if previous_product_failure:
            advance_workflows(factory, live)
            claim = claim_job(factory, "prior-product-fixture", settings=live)
            dispatch(factory, claim, live)
            finish_job(
                factory,
                claim,
                {
                    "status": "failed",
                    "error_code": "product_design_scope_changed",
                    "retryable": False,
                    "billing": "known",
                    "usage": {"input_tokens": 100, "output_tokens": 100},
                },
            )
            advance_workflows(factory, live)
            retried = api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers)
            assert retried.status_code == 200, retried.text
            approve_start(retried.json())
        for stage in ["product", "quality"]:
            advance_workflows(factory, live)
            claim = claim_job(factory, "quality-failure-fixture", settings=live)
            assert claim and claim.snapshot["stage"] == stage
            dispatch(factory, claim, live)
            outcome = execute(claim.snapshot, claim.payload["text"])
            outcome["usage"] = {"input_tokens": 100, "output_tokens": 100}
            if stage == "product":
                context = json.loads(claim.payload["text"])
                outcome["result"]["generation"] = {
                    **context["generation"],
                    "design": {
                        "rationale": "Offline technical fixture",
                        "solid": {
                            "nodes": [{"id": "box", "operation": "box", "size_mm": [40, 30, 12]}],
                            "output": "box",
                        },
                    },
                }
            else:
                dossier = json.loads(claim.payload["text"])["artifact_qa"]
                mesh = next(f for f in dossier["files"] if f["name"].endswith(".stl"))
                assert mesh["measurements"]["dimensions_mm"] == [40, 30, 12]
                assert mesh["checks"]["watertight"] and len(mesh["sha256"]) == 64
                assert "Quality evidence contract v1" in claim.snapshot["instructions"]
                outcome["result"].update(
                    verdict="fail",
                    issues=[
                        {"severity": "major", "description": "Synthetic negative review retained"}
                    ],
                )
                old_quality_id = claim.job_id
            assert finish_job(
                factory, claim, prepare_product(outcome, claim.snapshot, claim.payload["text"])
            )
        advance_workflows(factory, live)
        with factory() as s:
            w = s.get(Workflow, wid)
            assert w.status == "stopped" and w.error_code == "pilot_quality_failed"
            original_jobs = {j.id: j.result for j in s.scalars(select(Job))}
            original_costs = {c.id: c.amount for c in s.scalars(select(CostEntry))}
            artifact_ids = list(s.scalars(select(Artifact.id)))
            original_limit, deadline = w.max_cost_usd, w.deadline
        prepared = api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers)
        assert prepared.status_code == 200, prepared.text
        data = prepared.json()
        assert data["approval_status"] == "pending" and not data["can_start"]
        assert data["resume"]["retry_stage"] == "quality"
        assert data["resume"]["preserved_stage_count"] == 6
        assert [x["phase"] for x in data["quote"]["steps"]] == [
            "quality",
            "product_review",
            "marketing",
        ]
        assert api.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 403
        assert claim_job(factory, "no-paid-retry", settings=live) is None
        assert (
            api.post("/v1/campaign-pilot/resume-prepare", json={}, headers=headers).json()[
                "approval_id"
            ]
            == data["approval_id"]
        )
        approve_start(data)
    seen = []
    for _ in range(5):
        advance_workflows(factory, live)
        claim = claim_job(factory, "quality-resume-fixture", settings=live)
        if not claim:
            continue
        seen.append(claim.snapshot["stage"])
        dispatch(factory, claim, live)
        outcome = execute(claim.snapshot, claim.payload["text"])
        outcome["usage"] = {"input_tokens": 100, "output_tokens": 100}
        if claim.snapshot["stage"] == "product_review":
            outcome["result"].update(recommendation="proceed", blockers=[])
        assert finish_job(
            factory, claim, prepare_product(outcome, claim.snapshot, claim.payload["text"])
        )
    advance_workflows(factory, live)
    with factory() as s:
        w = s.get(Workflow, wid)
        assert w.status == "completed", w.error_code
        assert seen == ["quality", "product_review", "marketing"]
        assert w.max_cost_usd == original_limit and w.deadline == deadline
        assert list(s.scalars(select(Artifact.id))) == artifact_ids
        assert {
            j.id: j.result for j in s.scalars(select(Job)) if j.id in original_jobs
        } == original_jobs
        assert {
            c.id: c.amount for c in s.scalars(select(CostEntry)) if c.id in original_costs
        } == original_costs
        assert s.get(Job, old_quality_id).result["verdict"] == "fail"
        quality_stage = s.scalar(
            select(WorkflowStage).where(
                WorkflowStage.workflow_id == wid, WorkflowStage.stage == "quality"
            )
        )
        assert quality_stage.job_id != old_quality_id
        root = s.get(ResearchPortfolio, uuid.UUID(w.brief["research_portfolio_id"]))
        assert root.state["execution"]["max_jobs"] == 10 + previous_product_failure
