import uuid

import pytest
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide
from app.bootstrap import seed
from app.errors import DomainError
from app.evaluations import EvaluationGrade, EvaluationGrades, EvaluationStart, grade, start
from app.execution import enqueue_agent
from app.mock_agents import execute
from app.models import LearningProposal, Workflow
from app.queue import claim_job, finish_job
from app.registry import request_activation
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
        for key, state, target in [
            ("verified", "confirmed", "quality"),
            ("hypothesis", "hypothesis", "quality"),
            ("other-agent", "confirmed", "marketing"),
        ]:
            remember(
                s,
                key,
                "lesson",
                {
                    "summary": "Synthetic accepted lesson fixture",
                    "record_state": state,
                    "review_verdict": "approve",
                    "owner_approved": True,
                    "target_agents": [target],
                },
            )
        rows = experiences(s, agent_id="quality")
        assert len(rows) == 1 and rows[0]["record_state"] == "confirmed"
        item = s.get(SharedExperience, uuid.UUID(rows[0]["id"]))
        item.content = {**item.content, "withdrawn": True}
        s.flush()
        assert experiences(s, agent_id="quality") == []


def test_verified_lesson_context_survives_optional_context_reduction():
    from app.collaboration import optional_context_variants

    lesson = {"id": "fixture", "kind": "lesson", "record_state": "confirmed"}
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


def test_learning_history_exposes_measured_baseline_without_claiming_causality(factory, settings):
    from app.learning_analysis import improvement_history
    from app.learning_memory import validate_lessons

    with factory.begin() as s:
        seed(s)
        source, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="learning", text="{}"), "history-source", settings
        )
        from app.agent_schemas import PromptCreate
        from app.registry import create_prompt

        prompt = create_prompt(
            s,
            "quality",
            PromptCreate(
                content="Synthetic quality instructions with bounded evidence requirements",
                change_note="Local fixture, never activate",
            ),
        )
        proposal = LearningProposal(
            id=uuid.uuid4(),
            source_job_id=source.id,
            agent_id="quality",
            prompt_id=prompt.id,
            hypothesis="Compare measured verification quality",
            evaluation={
                "passed": False,
                "simulation": True,
                "quality_gain": 0.1,
                "baseline_prompt_id": "fixture-baseline",
                "criteria_results": {"cost": True},
                "measurements": [
                    {
                        "baseline_cost_usd": 0.04,
                        "candidate_cost_usd": 0.02,
                        "baseline_seconds": 4,
                        "candidate_seconds": 3,
                    }
                ],
            },
        )
        s.add(proposal)
        s.flush()
        history = improvement_history(s, simulation=True)
        assert history[0]["measured_comparison"]["baseline_cost_usd"] == "0.04"
        assert history[0]["evaluation"]["passed"] is False
        assert history[0]["evaluation"]["baseline_prompt_id"] == "fixture-baseline"
        with pytest.raises(DomainError, match="lesson_recipient_not_in_host_context"):
            validate_lessons(
                {
                    "proposals": [],
                    "lessons": [
                        {
                            "conclusion": "A synthetic lesson requiring independent checks",
                            "recommendation": "Verify stored artifacts before approving a product",
                            "source_job_ids": [str(source.id)],
                            "target_agents": ["unknown-agent"],
                        }
                    ],
                },
                {"learning_analysis": {"source_jobs": [{"id": str(source.id)}]}},
            )


def test_evidence_research_objective_and_metrics_do_not_invent_niches_or_prices(factory):
    from app.models import SourceObservation
    from app.research_contracts import PortfolioCreate
    from app.research_engine import create_portfolio, ranking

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
        assert ranking(s, root) == []
        assert s.scalar(select(func.count()).select_from(SourceObservation)) == 0


def test_research_objective_can_plan_exploration_before_a_niche_is_established(factory, settings):
    import json

    from app.research_contracts import PortfolioCreate
    from app.research_engine import apply_research_plan, create_portfolio, start_analysis

    with factory.begin() as s:
        seed(s)
        root = create_portfolio(
            s,
            PortfolioCreate(
                title="Research without predefined niches",
                objective="Find unmet workflow needs",
                adapters=["owner_import"],
                categories=["utility_3d"],
                max_requests=5,
            ),
            "research-no-seed",
        )
        root.status = "insufficient_evidence"
        start_analysis(s, root)
        flow = s.get(Workflow, uuid.UUID(root.state["analysis_workflows"][0]["workflow_id"]))
        assert flow.brief["scope_kind"] == "research_objective_not_niche"
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="manager", text=json.dumps({})),
            "research-exploratory-plan",
            settings,
        )
        job.status = "succeeded"
        apply_research_plan(
            s,
            flow,
            job,
            {
                "direction": "continue",
                "reason": "Collect observations before stating any market hypothesis",
                "hypotheses": [],
                "questions": [
                    {
                        "category": "utility_3d",
                        "gap": "need",
                        "query": "workshop workflow frustrations",
                        "adapter": "owner_import",
                        "rationale": "Look for actual reported workflow problems",
                        "acceptance_criterion": "Find current attributed problem descriptions",
                    }
                ],
            },
        )
        assert root.state["candidates"] == []
        assert root.state["frontier"][-1]["query"] == "workshop workflow frustrations"


def test_empty_source_research_schema_forbids_ungrounded_hypotheses():
    from app.agent_schemas import evidence_bound_schema
    from app.role_contracts import CONTRACTS

    for contract in CONTRACTS.values():
        schema = evidence_bound_schema(contract.model_json_schema(), "{}")
        plan = schema.get("$defs", {}).get("EvidenceResearchPlan", {})
        assert plan["properties"]["hypotheses"]["maxItems"] == 0
        hypothesis = schema["$defs"]["GroundedHypothesis"]
        refs = hypothesis["properties"]["evidence_ids"]
        assert refs["maxItems"] == 0 and refs.get("minItems", 0) == 0


@pytest.mark.parametrize("invalid", [None, "source", "adapter"])
def test_grounded_research_plans_are_scoped_idempotent_and_collected_without_ai(
    factory, settings, monkeypatch, invalid
):
    import json
    from datetime import UTC, datetime, timedelta

    from app import research_engine
    from app.models import Job, SourceObservation
    from app.research_contracts import PortfolioCreate

    calls = []
    with factory.begin() as s:
        seed(s)
        source = SourceObservation(
            fingerprint="a" * 64,
            niche="workshop workflow",
            url="https://example.org/fixture",
            title="Workshop workflow needs",
            excerpt="I need a better workflow",
            evidence_type="public_discussion",
            reliability="unverified",
            provenance={"owner_import": True, "simulation": True},
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        s.add(source)
        s.flush()
        root = research_engine.create_portfolio(
            s,
            PortfolioCreate(
                title="Bounded autonomous research",
                objective="Find unmet workshop workflow needs",
                categories=["utility_3d"],
                adapters=["owner_import"],
                max_requests=5,
            ),
            "research-grounded-plan",
        )
        flow = create_workflow(
            s,
            WorkflowCreate(
                title="Research only",
                niches=["workshop workflow"],
                purpose="research",
            ),
            "research-plan-workflow",
        )
        flow.brief = {**flow.brief, "research_portfolio_id": str(root.id)}
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(
                agent_id="market-research",
                text=json.dumps({"sources": [{"id": str(source.id)}]}),
            ),
            "research-plan-result",
            settings,
        )
        job.status = "succeeded"
        plan = {
            "direction": "pivot",
            "reason": "Compare alternatives before assuming there is demand",
            "hypotheses": [
                {
                    "key": "workflow",
                    "statement": "Parametric workshop workflow aids",
                    "category": "utility_3d",
                    "customer_segment": "Independent craftspeople",
                    "evidence_ids": [str(uuid.uuid4()) if invalid == "source" else str(source.id)],
                    "alternatives": ["Existing manual workflow"],
                    "falsification_criterion": "Existing free tools already meet the stated need",
                }
            ],
            "questions": [
                {
                    "hypothesis_key": "workflow",
                    "gap": "counterevidence",
                    "query": "workshop workflow alternatives",
                    "adapter": "github.issues" if invalid == "adapter" else "owner_import",
                    "rationale": "Actively search for existing adequate alternatives",
                    "acceptance_criterion": "Record positive and negative attributed statements",
                }
            ],
        }
        if invalid:
            with pytest.raises(
                DomainError,
                match="research_hypothesis_evidence_not_in_input"
                if invalid == "source"
                else "research_source_outside_scope",
            ):
                research_engine.apply_research_plan(s, flow, job, plan)
            assert root.state["candidates"] == []
            return
        research_engine.apply_research_plan(s, flow, job, plan)
        research_engine.apply_research_plan(s, flow, job, plan)
        assert len(root.state["research_plan_jobs"]) == 1
        assert len(root.state["candidates"]) == 1

        def collect(session, adapter, query):
            calls.append((adapter, query))
            return {"status": "cached", "sources": [source], "network_request": False}

        monkeypatch.setattr(research_engine, "collect_sources", collect)
        for _ in range(8):
            if not research_engine.advance_agent_research(s, flow):
                break
        assert len(calls) <= 5
        candidate = research_engine.ranking(s, root)[0]
        assert "pricing" in candidate["research_quality"]["gaps"]
        assert candidate["pricing_research"]["proposed_price"] is None
        assert not candidate["product_eligible"]
        assert s.scalar(select(func.count()).select_from(Job)) == 1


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


@pytest.mark.parametrize("purpose,expected_stages", [("research", 5), ("strategy", 3)])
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


def test_twenty_case_learning_comparison_cannot_activate_from_mock(factory, settings):
    with factory.begin() as s:
        seed(s)
        job, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="learning", text="{}"), "learning-fixture", settings
        )
    claim = claim_job(factory, "learning-worker", settings=settings)
    outcome = execute(claim.snapshot, claim.payload["text"])
    outcome["result"]["proposals"] = [
        {
            "agent_id": "manager",
            "hypothesis": "Require explicit missing-evidence statements",
            "proposed_instruction": "Preserve boundaries; identify missing evidence.",
            "evaluation_cases": [f"Missing evidence case {i}" for i in range(20)],
            "expected_benefit": "Fewer unsupported conclusions",
            "risks": ["Extra verbosity"],
        }
    ]
    assert finish_job(factory, claim, outcome)
    with factory.begin() as s:
        proposal = s.scalar(select(LearningProposal))
        proposal_id = proposal.id
        start(s, proposal.id, EvaluationStart(), settings)
    count = 0
    while run := claim_job(factory, "evaluation-worker", settings=settings):
        assert finish_job(factory, run, execute(run.snapshot, run.payload["text"]))
        count += 1
    assert count == 40
    with factory.begin() as s:
        proposal = s.get(LearningProposal, proposal_id)
        grades = EvaluationGrades(
            grades=[
                EvaluationGrade(
                    baseline_job_id=uuid.UUID(p["baseline"]),
                    candidate_job_id=uuid.UUID(p["candidate"]),
                    baseline_score=1,
                    candidate_score=2,
                    critical_regression=False,
                    evidence_note="Synthetic fixture grading; not real quality evidence",
                )
                for p in proposal.evaluation["pairs"]
            ]
        )
        grade(s, proposal_id, grades)
        assert proposal.evaluation["simulation"] and not proposal.evaluation["passed"]
        proposal.review_verdict = "approve"
        approval = request_activation(s, "manager", proposal.prompt_id, 3600)
        approval_id = approval.id
    with (
        pytest.raises(DomainError, match="current_independent_post_evaluation_review_required"),
        factory.begin() as s,
    ):
        decide(
            s, approval_id, Decision(decision="approve", reason="must still fail for mock evidence")
        )
