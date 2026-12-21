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
            WorkflowCreate(title="Scheduled test", niches=["templates"], purpose=purpose),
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
    with pytest.raises(DomainError, match="learning_evaluation_required"), factory.begin() as s:
        decide(
            s, approval_id, Decision(decision="approve", reason="must still fail for mock evidence")
        )
