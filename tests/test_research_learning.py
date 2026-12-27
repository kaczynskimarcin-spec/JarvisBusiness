import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide
from app.bootstrap import seed
from app.errors import DomainError
from app.execution import enqueue_agent
from app.mock_agents import execute
from app.models import Workflow
from app.queue import claim_job, finish_job
from app.research import collect_hn, normalize
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("status", ["completed", "failed", "stopped"])
def test_terminal_learning_capture_covers_failures_and_is_revision_idempotent(
    factory, settings, status
):
    import json

    from app.learning_analysis import capture_terminal_campaigns
    from app.models import Job, SharedExperience

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(title="Synthetic terminal campaign", niches=["local fixture"]),
            "terminal-capture",
        )
        workflow.status, workflow.error_code = status, "synthetic_controller_failure"
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="market-research", text=json.dumps({})),
            "terminal-source",
            settings,
        )
        job.status, job.error_code = "failed", "synthetic_validation_error"
        job.execution_snapshot = {**job.execution_snapshot, "workflow_id": str(workflow.id)}
        wid, jid = workflow.id, job.id
    capture_terminal_campaigns(factory)
    capture_terminal_campaigns(factory)
    with factory.begin() as s:
        rows = s.scalars(
            select(SharedExperience).where(
                SharedExperience.workflow_id == wid,
                SharedExperience.content["campaign_review"].is_not(None),
            )
        ).all()
        assert len(rows) == 1
        data = rows[0].content["campaign_review"]
        assert data["terminal_status"] == status and data["simulation"]
        assert data["observed_errors"] == [{"code": "synthetic_validation_error", "jobs": 1}]
        assert data["analysis_status"] == "pending_authorized_learning"
        assert data["costs"] == []  # Missing ledger entries are not a zero-cost observation.
        job = s.get(Job, jid)
        job.status, job.error_code = "succeeded", None
        job.result = {"findings": [], "limitations": ["Synthetic fixture"]}
    capture_terminal_campaigns(factory)
    with factory() as s:
        assert (
            s.scalar(
                select(func.count())
                .select_from(SharedExperience)
                .where(
                    SharedExperience.workflow_id == wid,
                    SharedExperience.content["campaign_review"].is_not(None),
                )
            )
            == 2
        )


def test_terminal_learning_capture_isolates_a_bad_report(factory, monkeypatch):
    from app import learning_analysis
    from app.models import SharedExperience

    with factory.begin() as s:
        bad = create_workflow(
            s, WorkflowCreate(title="Bad report fixture", niches=["local"]), "bad-report"
        )
        good = create_workflow(
            s, WorkflowCreate(title="Good report fixture", niches=["local"]), "good-report"
        )
        bad.status = good.status = "failed"
        bad_id, good_id = bad.id, good.id
    original = learning_analysis.campaign_postmortem

    def report(session, workflow):
        if workflow.id == bad_id:
            raise ValueError("Synthetic report fault")
        return original(session, workflow)

    monkeypatch.setattr(learning_analysis, "campaign_postmortem", report)
    learning_analysis.capture_terminal_campaigns(factory)
    with factory() as s:
        assert s.scalar(select(SharedExperience).where(SharedExperience.workflow_id == good_id))
        assert s.get(Workflow, bad_id).status == "failed"


@pytest.mark.parametrize("recommendation,verdict", [("proceed", "approve"), ("reject", "reject")])
def test_learning_reflections_are_reserved_covered_and_independently_reviewed(
    factory, settings, recommendation, verdict
):
    import json

    from app.learning_analysis import capture_terminal_campaigns
    from app.learning_memory import persist_campaign_reviews, record_review
    from app.models import Job, SharedExperience

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(title="Failed synthetic campaign", niches=["local"]),
            "reflection-source",
        )
        workflow.status = "failed"
        workflow.error_code = "synthetic_failure"
    capture_terminal_campaigns(factory)
    with factory.begin() as s:
        first, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="learning", text="{}"), "reflection-first", settings
        )
        first_id = first.id
        context = json.loads(first.payload["text"])
        offered = context["learning_analysis"]["campaign_reviews"]
        assert len(offered) == 1
        report_id = uuid.UUID(offered[0]["report_id"])
        second, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="learning", text="{}"), "reflection-second", settings
        )
        assert json.loads(second.payload["text"])["learning_analysis"]["campaign_reviews"] == []
        with pytest.raises(DomainError, match="campaign_reflection_coverage_required"):
            persist_campaign_reviews(s, first, {"campaign_reviews": []}, context)
    claim = claim_job(factory, "reflection-local", settings=settings, only_job_id=first_id)
    result = execute(claim.snapshot, claim.payload["text"])
    assert finish_job(factory, claim, result)
    with factory.begin() as s:
        report = s.get(SharedExperience, report_id)
        assert report.content["campaign_review"]["analysis_status"] == "awaiting_independent_review"
        reviewer, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="independent-reviewer", text="{}"),
            "reflection-review",
            settings,
        )
        reviewer_id = reviewer.id
    claim = claim_job(
        factory, "reflection-review-local", settings=settings, only_job_id=reviewer_id
    )
    review = execute(claim.snapshot, claim.payload["text"])
    review["result"].update(recommendation=recommendation, blockers=[])
    assert finish_job(factory, claim, review)
    with factory.begin() as s:
        record_review(s, first_id, s.get(Job, reviewer_id))
        report = s.get(SharedExperience, report_id)
        assert report.content["campaign_review"]["analysis_status"] == "reviewed"
        assert report.content["campaign_review"]["review_verdict"] == verdict
        assert "owner_approved" not in report.content


def test_verified_lessons_are_targeted_and_withdrawal_removes_them(factory):
    from app.models import SharedExperience
    from app.team_memory import experiences, remember

    with factory.begin() as s:
        for key, approved, target in [
            ("approved", True, "quality"),
            ("not-approved", False, "quality"),
            ("other-agent", True, "marketing"),
        ]:
            remember(
                s,
                key,
                "lesson",
                {
                    "summary": "Synthetic accepted lesson fixture",
                    "record_state": "hypothesis",
                    "review_verdict": "approve",
                    "owner_approved": approved,
                    "target_agents": [target],
                },
            )
        rows = experiences(s, agent_id="quality")
        assert len(rows) == 1 and rows[0]["record_state"] == "hypothesis"
        item = s.get(SharedExperience, uuid.UUID(rows[0]["id"]))
        item.content = {**item.content, "withdrawn": True}
        s.flush()
        assert experiences(s, agent_id="quality") == []


def test_verified_lesson_context_survives_optional_context_reduction():
    from app.context_fitting import optional_context_variants

    lesson = {"id": "fixture", "kind": "lesson", "owner_approved": True}
    variants = list(
        optional_context_variants({"shared_experience": [lesson], "agent_memory": [{}]})
    )
    assert variants and all(lesson in context["shared_experience"] for context, _ in variants)


def test_learning_covers_research_stopped_before_any_model_task(factory):
    from app.learning_analysis import capture_terminal_campaigns
    from app.models import SharedExperience
    from app.research_contracts import PortfolioCreate
    from app.research_engine import create_portfolio

    with factory.begin() as s:
        root = create_portfolio(
            s,
            PortfolioCreate(
                title="Local evidence gap fixture",
                objective="Find unmet workshop organization needs",
                adapters=["owner_import"],
            ),
            "closed-before-agents",
        )
        root.status = "insufficient_evidence"
        root.state = {**root.state, "integration_test": True}
        root_id = str(root.id)
    capture_terminal_campaigns(factory)
    capture_terminal_campaigns(factory)
    with factory() as s:
        rows = s.scalars(
            select(SharedExperience).where(
                SharedExperience.content["campaign_review"]["research_portfolio_id"].astext
                == root_id
            )
        ).all()
        assert len(rows) == 1 and rows[0].simulation
        data = rows[0].content["campaign_review"]
        assert data["source_jobs"] == [] and data["candidate_count"] == 0
        assert data["unexploited_opportunities"]


def test_learning_reports_skip_locked_and_recover_a_failed_analysis_reservation(factory, settings):
    from app.learning_analysis import capture_terminal_campaigns, pending_campaign_reviews
    from app.models import Job

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(title="Learning recovery fixture", niches=["local"]),
            "learning-report-recovery",
        )
        workflow.status = "failed"
    capture_terminal_campaigns(factory)
    with factory.begin() as first:
        assert len(pending_campaign_reviews(first, simulation=True)) == 1
        with factory.begin() as second:
            assert pending_campaign_reviews(second, simulation=True) == []
    with factory.begin() as s:
        job, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="learning", text="{}"), "failed-report-analysis", settings
        )
        job_id = job.id
    with factory.begin() as s:
        assert pending_campaign_reviews(s, simulation=True) == []
        job = s.get(Job, job_id)
        job.status, job.error_code = "failed", "synthetic_learning_failure"
    with factory.begin() as s:
        assert len(pending_campaign_reviews(s, simulation=True)) == 1


def test_explicit_campaign_review_selection_preserves_the_source_cohort(factory):
    from app.learning_analysis import capture_terminal_campaigns, pending_campaign_reviews
    from app.models import SharedExperience

    with factory.begin() as s:
        w = create_workflow(
            s,
            WorkflowCreate(title="Previous integration campaign", niches=["synthetic scope"]),
            "explicit-learning-cohort",
        )
        w.status = "completed"
    capture_terminal_campaigns(factory)
    with factory.begin() as s:
        report = s.scalar(
            select(SharedExperience).where(
                SharedExperience.content["campaign_review"]["workflow_id"].astext == str(w.id)
            )
        )
        assert pending_campaign_reviews(s, simulation=False) == []
        selected = pending_campaign_reviews(s, simulation=False, report_ids=[str(report.id)])
        assert len(selected) == 1 and selected[0]["simulation"] is True


def test_a_lesson_may_only_address_agents_known_to_the_host():
    from app.learning_memory import validate_lessons

    source = str(uuid.uuid4())
    lesson = {
        "conclusion": "A synthetic lesson requiring independent checks",
        "recommendation": "Verify stored artifacts before approving a product",
        "source_job_ids": [source],
        "target_agents": ["quality"],
    }
    analysis = {"source_jobs": [{"id": source}], "lesson_recipients": ["quality"]}
    validate_lessons({"lessons": [lesson]}, {"learning_analysis": analysis})
    with pytest.raises(DomainError, match="lesson_recipient_not_in_host_context"):
        validate_lessons(
            {"lessons": [{**lesson, "target_agents": ["unknown-agent"]}]},
            {"learning_analysis": analysis},
        )


def test_an_owner_approved_lesson_reaches_the_agents_and_can_be_withdrawn(factory):
    from app.learning_memory import request_lesson_activation, withdraw_lesson
    from app.models import SharedExperience
    from app.team_memory import experiences, remember

    with factory.begin() as s:
        remember(
            s,
            "reviewed-lesson",
            "lesson",
            {
                "summary": "Check the clearance before the first version",
                "lesson_index": 0,
                "review_verdict": "approve",
                "reviewer_job_id": str(uuid.uuid4()),
                "owner_approved": False,
                "target_agents": ["product-creator"],
            },
        )
        lesson = s.scalar(select(SharedExperience).where(SharedExperience.kind == "lesson"))
        assert experiences(s, agent_id="product-creator") == []
        approval = request_lesson_activation(s, lesson.id, 3600)
        s.flush()
        assert experiences(s, agent_id="product-creator") == []  # A request is not a consent.
        decide(s, approval.id, Decision(decision="approve", reason="Synthetic owner consent"))
        assert len(experiences(s, agent_id="product-creator")) == 1
        withdraw_lesson(s, lesson.id, "Synthetic withdrawal")
        s.flush()
        assert experiences(s, agent_id="product-creator") == []


def test_evidence_research_objective_and_metrics_do_not_invent_niches_or_prices(factory):
    from app.models import SourceObservation
    from app.research_contracts import PortfolioCreate
    from app.research_engine import create_portfolio

    with factory.begin() as s:
        root = create_portfolio(
            s,
            PortfolioCreate(
                title="Objective-driven evidence research",
                objective="Find unmet workflow needs for independent craftspeople",
                categories=["utility_3d"],
                adapters=["owner_import"],
                max_requests=5,
            ),
            "research-objective",
        )
        assert root.state["candidates"] == []
        assert root.state["frontier"][0]["query"].startswith("find unmet")
        assert s.scalar(select(func.count()).select_from(SourceObservation)) == 0


def test_source_cache_and_dedup_never_label_discussion_as_sales(factory):
    calls = []

    def fetch(url):
        calls.append(url)
        return {
            "hits": [
                {"objectID": "1234", "title": "Actual discussion title", "created_at": "2026-12-20"}
            ]
            * 2
        }

    with factory.begin() as s:
        rows = collect_hn(s, "  Photo WORKFLOW ", fetch=fetch)
        assert len(rows) == 1 and rows[0].evidence_type == "public_discussion"
        assert rows[0].reliability == "low"
    with factory.begin() as s:
        assert len(collect_hn(s, "photo workflow", fetch=fetch)) == 1
    assert len(calls) == 1
    assert normalize("  Ｐｈｏｔｏ WORKFLOW ") == "photo workflow"


def test_pausing_workflow_blocks_claims(factory, settings):
    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s, WorkflowCreate(title="Pause test", niches=["templates"]), "pause-workflow"
        )
        workflow_id = workflow.id
    advance_workflows(factory, settings)
    with factory.begin() as s:
        s.get(Workflow, workflow_id).status = "paused"
    assert claim_job(factory, "worker", settings=settings) is None
    with factory.begin() as s:
        s.get(Workflow, workflow_id).status = "running"
    assert claim_job(factory, "worker", settings=settings) is not None


@pytest.mark.parametrize("purpose,expected_stages", [("research", 4), ("strategy", 3)])
def test_scheduled_purposes_never_create_unapproved_products(
    factory, settings, purpose, expected_stages
):
    from app.models import Artifact, WorkflowStage

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Scheduled test",
                niches=["templates"],
                purpose=purpose,
                orchestration="legacy",
            ),
            "purpose-" + purpose,
        )
        workflow_id = workflow.id
    for _ in range(15):
        advance_workflows(factory, settings)
        while claim := claim_job(factory, "worker", settings=settings):
            finish_job(factory, claim, execute(claim.snapshot, claim.payload["text"]))
    with factory() as s:
        assert s.get(Workflow, workflow_id).status == "completed"
        assert s.scalar(select(func.count()).select_from(WorkflowStage)) == expected_stages
        assert s.scalar(select(func.count()).select_from(Artifact)) == 0


def test_an_unusable_measurement_does_not_hold_back_the_provider(factory):
    from app.public_research import PublicResearch
    from app.research_sources import collect_sources

    calls = []

    def fetch(url):
        calls.append(url)
        if "numericFilters" in url:
            return {"nbHits": 7, "exhaustiveNbHits": False}
        return {"hits": []}

    client = PublicResearch(fetch=fetch)
    with factory.begin() as s:
        first = collect_sources(s, "hn.trend.current", "drawer divider", client=client)
        assert first["status"] == "incomplete_measurement"
        # Seconds, not a quarter of an hour, and the same measurement is not requested again.
        wait = datetime.fromisoformat(first["resume_at"]) - datetime.now(UTC)
        assert wait < timedelta(seconds=5)
        again = collect_sources(s, "hn.trend.current", "drawer divider", client=client)
        assert again["status"] == "cached" and len(calls) == 1


def test_niche_search_asks_short_questions_and_skips_blocked_sources(factory, monkeypatch):
    from types import SimpleNamespace

    from app import niche_search

    calls = []

    def collect(session, adapter, query):
        calls.append((adapter, query))
        late = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        if adapter == "stackexchange.superuser":
            return {"status": "backoff", "sources": [], "network_request": False, "resume_at": late}
        network = adapter != "owner_import"
        return {"status": "ok", "sources": [], "network_request": network}

    monkeypatch.setattr(niche_search, "collect_sources", collect)
    with factory.begin() as s:
        candidates = niche_search.candidates_from(
            [
                {"niche": "Invoice tracking sheet for tiny teams", "category": "template"},
                {"niche": "invoice  tracking sheet for tiny teams"},
            ]
        )
        assert len(candidates) == 1
        flow = SimpleNamespace(
            id=uuid.uuid4(),
            brief={"candidates": candidates, "search": niche_search.schedule(s, candidates)},
        )
        ticks = 0
        while niche_search.step(s, flow):
            ticks += 1
            assert ticks < niche_search.MAX_QUERIES
    asked = [query for adapter, query in calls if adapter == "hn"]
    assert asked == ["invoice tracking sheet tiny", "invoice tracking"]
    assert not any(adapter == "stackexchange.3dprinting" for adapter, _ in calls)
    skipped = [row for row in flow.brief["search"]["log"] if row["status"] == "backoff"]
    assert [row["adapter"] for row in skipped] == ["stackexchange.superuser"]
