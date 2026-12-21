import uuid

from pydantic import Field
from sqlalchemy import select

from app.agent_schemas import AgentJobCreate, Money, StrictModel
from app.errors import DomainError
from app.execution import enqueue_agent
from app.models import Agent, CostEntry, Job, LearningProposal, Run
from app.registry import audit


class EvaluationStart(StrictModel):
    provider: str = "mock"
    max_cost_per_case_usd: Money = 0
    max_cost_ratio: float = Field(default=1.1, ge=1, le=2)
    max_latency_ratio: float = Field(default=2, ge=1, le=5)


class EvaluationGrade(StrictModel):
    baseline_job_id: uuid.UUID
    candidate_job_id: uuid.UUID
    baseline_score: float = Field(ge=0, le=5, allow_inf_nan=False)
    candidate_score: float = Field(ge=0, le=5, allow_inf_nan=False)
    critical_regression: bool
    evidence_note: str = Field(min_length=10, max_length=1000)


class EvaluationGrades(StrictModel):
    grades: list[EvaluationGrade] = Field(min_length=20, max_length=30)


def start(session, proposal_id, request, settings):
    proposal = session.scalar(
        select(LearningProposal).where(LearningProposal.id == proposal_id).with_for_update()
    )
    if not proposal:
        raise DomainError("proposal_not_found", 404)
    if proposal.evaluation.get("pairs"):
        raise DomainError("evaluation_already_started")
    cases = proposal.evaluation.get("cases", [])
    if len(cases) < 20:
        raise DomainError("twenty_evaluation_cases_required")
    baseline = session.get(Agent, proposal.agent_id).active_prompt_id
    pairs = []
    for index, case in enumerate(cases):
        pair = {}
        for label, prompt_id in (("baseline", baseline), ("candidate", proposal.prompt_id)):
            job, _ = enqueue_agent(
                session,
                AgentJobCreate(
                    agent_id=proposal.agent_id,
                    text=case,
                    provider=request.provider,
                    max_cost_usd=request.max_cost_per_case_usd,
                    max_attempts=1,
                    max_output_tokens=4096,
                    timeout_seconds=120,
                ),
                f"evaluation:{proposal.id}:{index}:{label}",
                settings,
                evaluation_prompt=prompt_id,
            )
            pair[label] = str(job.id)
        pairs.append(pair)
    proposal.evaluation = {
        **proposal.evaluation,
        "pairs": pairs,
        "baseline_prompt_id": str(baseline),
        "status": "running",
        "passed": False,
        "provider": request.provider,
        "max_cost_ratio": request.max_cost_ratio,
        "max_latency_ratio": request.max_latency_ratio,
    }
    audit(session, "learning.evaluation_started", proposal.id)
    return proposal


def grade(session, proposal_id, request):
    proposal = session.scalar(
        select(LearningProposal).where(LearningProposal.id == proposal_id).with_for_update()
    )
    if not proposal or not proposal.evaluation.get("pairs"):
        raise DomainError("evaluation_not_started")
    expected = {(pair["baseline"], pair["candidate"]) for pair in proposal.evaluation["pairs"]}
    supplied = {(str(row.baseline_job_id), str(row.candidate_job_id)) for row in request.grades}
    if supplied != expected or len(request.grades) != len(expected):
        raise DomainError("evaluation_pairs_mismatch")
    measured = []
    for row in request.grades:
        pair = []
        for job_id in (row.baseline_job_id, row.candidate_job_id):
            job = session.get(Job, job_id)
            if not job or job.status != "succeeded" or not job.execution_snapshot.get("evaluation"):
                raise DomainError("evaluation_runs_incomplete")
            run = session.scalar(select(Run).where(Run.job_id == job.id))
            cost = session.scalar(select(CostEntry).where(CostEntry.run_id == run.id))
            if not cost or cost.amount is None:
                raise DomainError("evaluation_cost_uncertain")
            pair.append(
                {
                    "job": job,
                    "cost": float(cost.amount),
                    "duration": (run.finished_at - run.started_at).total_seconds(),
                }
            )
        if pair[0]["job"].payload != pair[1]["job"].payload:
            raise DomainError("evaluation_inputs_differ")
        measured.append(
            {
                "baseline_seconds": pair[0]["duration"],
                "candidate_seconds": pair[1]["duration"],
                "baseline_cost_usd": pair[0]["cost"],
                "candidate_cost_usd": pair[1]["cost"],
            }
        )
    simulation = proposal.evaluation["provider"] == "mock"
    improved = sum(row.candidate_score for row in request.grades) > sum(
        row.baseline_score for row in request.grades
    )
    cost_ok = (
        sum(r["candidate_cost_usd"] for r in measured)
        <= sum(r["baseline_cost_usd"] for r in measured) * proposal.evaluation["max_cost_ratio"]
    )
    latency_ok = (
        sum(r["candidate_seconds"] for r in measured)
        <= sum(r["baseline_seconds"] for r in measured) * proposal.evaluation["max_latency_ratio"]
    )
    passed = (
        improved
        and cost_ok
        and latency_ok
        and not any(row.critical_regression for row in request.grades)
        and not simulation
    )
    proposal.evaluation = {
        **proposal.evaluation,
        "passed": passed,
        "simulation": simulation,
        "status": "reviewed",
        "grades": [r.model_dump(mode="json") for r in request.grades],
        "measurements": measured,
        "grading": "owner-scored observed outputs; no LLM self-grading",
    }
    audit(
        session,
        "learning.evaluation_graded",
        proposal.id,
        details={"passed": passed, "simulation": simulation},
    )
    return proposal
