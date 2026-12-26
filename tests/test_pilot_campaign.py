"""Focused preparation/authorization checks; never call an AI provider."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from app.bootstrap import seed
from app.campaign import quote_campaign
from app.capabilities import load_config
from app.errors import DomainError
from app.models import Approval, Job, SourceObservation, Workflow
from app.pilot_campaign import KEY, advance, check_plan, definition, prepare


def seed_source(session):
    seed(session)
    _, candidates = definition()
    source = SourceObservation(
        id=uuid.uuid4(),
        fingerprint="a" * 64,
        niche=candidates[0]["niche"],
        url="https://example.org/owner-supplied-test-evidence",
        title="3D printer tolerance test discussion, not sales evidence",
        excerpt="Test evidence only",
        evidence_type="public_discussion",
        reliability="low",
        provenance={},
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    session.add(source)
    session.flush()
    return source


def test_quote_includes_full_private_cycle_with_buffers():
    campaign, candidates = definition(routing_profile="balanced")
    quote = quote_campaign(campaign, load_config("models.json"))
    assert len(candidates) == 5
    assert quote["maximum_model_requests"] == 9
    assert Decimal(quote["reserved_upper_usd"]) == Decimal("2.653184")
    assert Decimal(quote["buffered_upper_pln"]) < Decimal(quote["proposed_limit_pln"])
    phases = [step["phase"] for step in quote["steps"]]
    assert phases.index("quality") < phases.index("product_review") < phases.index("marketing")
    assert campaign["constraints"]["publication"] is False


def test_preparation_is_idempotent_and_cannot_enqueue_or_grant_budget(factory, settings):
    with factory.begin() as session:
        seed_source(session)
        first = prepare(session, settings)
        second = prepare(session, settings)
        assert first["workflow_id"] == second["workflow_id"]
        assert first["approval_status"] == "pending" and not first["can_start"]
        assert first["source_count"] == 1
        assert session.scalar(select(func.count()).select_from(Job)) == 0
        workflow = session.scalar(select(Workflow).where(Workflow.idempotency_key == KEY))
        assert workflow.status == "paused"
        assert workflow.brief["max_revision_rounds"] == 3
        approval = session.get(Approval, uuid.UUID(first["approval_id"]))
        assert approval.payload["plan_hash"] == first["plan_hash"]
        assert approval.payload["private_pilot_quote"]["proposed_limit_pln"] == "1"
        assert check_plan(session, workflow)


def test_changed_evidence_requires_a_new_plan(factory, settings):
    with factory.begin() as session:
        source = seed_source(session)
        prepare(session, settings)
        workflow = session.scalar(select(Workflow).where(Workflow.idempotency_key == KEY))
        source.excerpt = "Changed after preparation"
        session.flush()
        with pytest.raises(DomainError, match="pilot_evidence_changed"):
            check_plan(session, workflow)


def test_pending_budget_cannot_start_or_resume_via_generic_control(factory, settings):
    from app.main import create_app

    secured = settings.model_copy(update={"owner_token": SecretStr("o" * 40)})
    with factory.begin() as session:
        seed_source(session)
        result = prepare(session, secured)
    app = create_app(settings=secured, engine=factory.kw["bind"])
    with TestClient(app) as client:
        headers = {
            "Authorization": "Bearer " + settings.api_token.get_secret_value(),
            "X-Owner-Token": "o" * 40,
            "Idempotency-Key": "pilot-start-guard",
        }
        assert client.post("/v1/campaign-pilot/start", json={}, headers=headers).status_code == 403
        assert (
            client.post(
                f"/v1/workflows/{result['workflow_id']}/control",
                json={"action": "resume"},
                headers=headers,
            ).status_code
            == 403
        )
        headers.pop("X-Owner-Token")
        assert (
            client.post("/v1/campaign-pilot/prepare", json={}, headers=headers).status_code == 403
        )
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_insufficient_evidence_stops_without_manufacturing(factory, settings):
    with factory.begin() as session:
        seed_source(session)
        prepare(session, settings)
        workflow = session.scalar(select(Workflow).where(Workflow.idempotency_key == KEY))
        workflow.brief = {**workflow.brief, "pilot_started_at": datetime.now(UTC).isoformat()}

        def unexpected(*args):
            pytest.fail("No product or additional call may be submitted without evidence")

        advance(session, workflow, {}, {"research_extract": {"findings": []}}, unexpected)
        assert workflow.status == "stopped"
        assert workflow.error_code == "pilot_insufficient_evidence"


def test_independent_assessments_and_final_review_precede_offer(factory, settings):
    from types import SimpleNamespace

    from app.models import Artifact

    with factory.begin() as session:
        source = seed_source(session)
        prepare(session, settings)
        workflow = session.scalar(select(Workflow).where(Workflow.idempotency_key == KEY))
        workflow.brief = {**workflow.brief, "pilot_started_at": datetime.now(UTC).isoformat()}
        finding = {
            "niche": source.niche,
            "customer": "Makers",
            "need": "Test need",
            "opportunity": "Test original product",
            "evidence_ids": [str(source.id)],
            "score": 2,
            "confidence": "low",
            "unknowns": ["No sales evidence"],
        }
        done = {
            "research_extract": {"findings": [finding]},
            "research": {"findings": [finding]},
            "finance": {"decision": "conditional"},
        }
        calls = []
        advance(session, workflow, {}, done, lambda stage, context: calls.append((stage, context)))
        assert [stage for stage, _ in calls] == ["manager", "reviewer"]
        assert calls[0][1] == calls[1][1]
        assert "decisions" not in calls[0][1]
        done.update(
            {
                role: {"recommendation": "proceed", "blockers": []}
                for role in ("manager", "reviewer")
            }
        )
        jobs = {role: SimpleNamespace(id=uuid.uuid4()) for role in ("manager", "reviewer")}
        advance(session, workflow, jobs, done, lambda *args: pytest.fail("Owner gate required"))
        session.flush()
        gate = session.get(Approval, workflow.gate_approval_id)
        assert gate.status == "pending" and workflow.status == "waiting_approval"
        gate.status, workflow.status = "approved", "running"
        product_job = Job(
            id=uuid.uuid4(),
            idempotency_key="test-product-job",
            request_hash="b" * 64,
            kind="agent.execute",
            payload={},
            status="succeeded",
            timeout_seconds=30,
            agent_id="product-creator",
            execution_snapshot={},
        )
        session.add(product_job)
        session.flush()
        artifact = Artifact(
            id=uuid.uuid4(),
            job_id=product_job.id,
            workflow_id=workflow.id,
            name="test.html",
            media_type="text/html",
            content="<!doctype html><html><body><p>Test</p></body></html>",
            manifest={"simulation": True},
            qa={"passed": True},
        )
        session.add(artifact)
        session.flush()
        jobs["product"] = product_job
        done["product"] = {"title": "Test product"}
        calls.clear()
        advance(
            session, workflow, jobs, done, lambda stage, context: calls.append((stage, context))
        )
        assert calls[0][0] == "quality"
        done["quality"] = {"verdict": "pass", "issues": [], "file_checks": {"passed": True}}
        calls.clear()
        advance(
            session, workflow, jobs, done, lambda stage, context: calls.append((stage, context))
        )
        assert calls[0][0] == "product_review"
        done["product_review"] = {"recommendation": "reject", "blockers": ["Not useful"]}
        advance(
            session,
            workflow,
            jobs,
            done,
            lambda *args: pytest.fail("Reviewer veto must stop offer"),
        )
        assert workflow.status == "stopped" and workflow.error_code == "pilot_reviewer_veto"
