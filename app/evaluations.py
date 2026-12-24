import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Money, StrictModel
from app.errors import DomainError
from app.execution import enqueue_agent
from app.learning_contracts import ResultCheck
from app.learning_outcomes import business_comparison
from app.models import Agent, CostEntry, Job, LearningProposal, Run
from app.registry import audit


class EvaluationStart(StrictModel):
    provider: Literal["mock", "openai"] = "mock"
    max_cost_per_case_usd: Money = 0
    max_cost_ratio: float = Field(default=1.1, ge=1, le=2, allow_inf_nan=False)
    max_latency_ratio: float = Field(default=2, ge=1, le=5, allow_inf_nan=False)
    min_quality_gain: float = Field(default=0.1, gt=0, le=5, allow_inf_nan=False)
    case_checks: list[list[ResultCheck]] = Field(default_factory=list, max_length=30)
    business_metric: Literal["not_required", "conversion", "profit_per_sale"] = "not_required"
    min_business_gain: float = Field(default=0, ge=0, allow_inf_nan=False)
    min_business_sales: int = Field(default=1, ge=1, le=1_000_000)
    business_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    max_total_cost_usd: Money = 0
    deadline_seconds: int = Field(default=3600, ge=60, le=86400)
    min_case_score: float = Field(default=4, ge=0, le=5, allow_inf_nan=False)
    business_deadline_days: int = Field(default=30, ge=1, le=90)

    @model_validator(mode="after")
    def bounded_checks(self):
        if any(not checks or len(checks) > 12 for checks in self.case_checks):
            raise ValueError("Each case needs one to twelve owner-defined checks")
        if self.business_metric == "profit_per_sale" and not self.business_currency:
            raise ValueError("Profit criteria require a currency")
        return self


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
    if request.case_checks and len(request.case_checks) != len(cases):
        raise DomainError("evaluation_checks_mismatch", 422)
    if request.max_cost_per_case_usd * (2 * len(cases) + 1) > request.max_total_cost_usd:
        raise DomainError("evaluation_total_budget_exceeded", 422)
    baseline = session.get(Agent, proposal.agent_id).active_prompt_id
    if baseline is None or baseline == proposal.prompt_id:
        raise DomainError("distinct_active_baseline_required", 409)
    pairs = []
    source = session.get(Job, proposal.source_job_id)
    campaign_id = (
        (source.execution_snapshot or {}).get("campaign", {}).get("id") if source else None
    )
    deadline = session.scalar(select(func.now())) + timedelta(seconds=request.deadline_seconds)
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
                evaluation_deadline=deadline,
                campaign_id=campaign_id,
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
        "policy_version": "learning-evaluation-v2",
        "min_quality_gain": request.min_quality_gain,
        "case_checks": [
            [check.model_dump(mode="json") for check in checks] for checks in request.case_checks
        ],
        "automatic": bool(request.case_checks),
        "business_metric": request.business_metric,
        "min_business_gain": request.min_business_gain,
        "min_business_sales": request.min_business_sales,
        "business_currency": request.business_currency,
        "max_total_cost_usd": str(request.max_total_cost_usd),
        "review_cost_cap": str(request.max_cost_per_case_usd),
        "deadline": deadline.isoformat(),
        "min_case_score": request.min_case_score,
        "business_deadline": (
            session.scalar(select(func.now())) + timedelta(days=request.business_deadline_days)
        ).isoformat(),
    }
    audit(session, "learning.evaluation_started", proposal.id)
    return proposal


def grade(session, proposal_id, request=None):
    proposal = session.scalar(
        select(LearningProposal).where(LearningProposal.id == proposal_id).with_for_update()
    )
    if not proposal or not proposal.evaluation.get("pairs"):
        raise DomainError("evaluation_not_started")
    if proposal.evaluation.get("status") in {"reviewed", "failed"}:
        raise DomainError("evaluation_finalized_new_version_required", 409)
    generated = request is None
    if generated:
        if not proposal.evaluation.get("automatic"):
            raise DomainError("owner_grades_required", 422)
        request = automatic_grades(session, proposal)
    expected = {(pair["baseline"], pair["candidate"]) for pair in proposal.evaluation["pairs"]}
    supplied = {(str(row.baseline_job_id), str(row.candidate_job_id)) for row in request.grades}
    if supplied != expected or len(request.grades) != len(expected):
        raise DomainError("evaluation_pairs_mismatch")
    if proposal.evaluation.get("automatic") and not generated:
        # Manual feedback cannot override deterministic checks configured at start.
        request = automatic_grades(session, proposal)
    measured, exact_costs = [], []
    for row in request.grades:
        pair = []
        for job_id in (row.baseline_job_id, row.candidate_job_id):
            job = session.get(Job, job_id)
            if not job or job.status != "succeeded" or not job.execution_snapshot.get("evaluation"):
                raise DomainError("evaluation_runs_incomplete")
            run = session.scalar(select(Run).where(Run.job_id == job.id))
            cost = (
                session.scalar(select(CostEntry).where(CostEntry.run_id == run.id)) if run else None
            )
            if (
                not run
                or run.status != "succeeded"
                or not run.finished_at
                or not cost
                or cost.amount is None
                or cost.state not in {"known", "reconciled"}
            ):
                raise DomainError("evaluation_cost_uncertain")
            label = "baseline" if job_id == row.baseline_job_id else "candidate"
            expected_prompt = (
                proposal.evaluation["baseline_prompt_id"]
                if label == "baseline"
                else str(proposal.prompt_id)
            )
            if (
                job.agent_id != proposal.agent_id
                or job.execution_snapshot.get("prompt_id") != expected_prompt
                or job.execution_snapshot["route"]["provider"] != proposal.evaluation["provider"]
            ):
                raise DomainError("evaluation_snapshot_mismatch", 409)
            exact_costs.append((label, cost.amount))
            if run.finished_at < run.started_at:
                raise DomainError("invalid_evaluation_duration")
            if proposal.evaluation.get("deadline") and run.finished_at > datetime.fromisoformat(
                proposal.evaluation["deadline"]
            ):
                raise DomainError("evaluation_deadline")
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
    quality_gain = sum(row.candidate_score - row.baseline_score for row in request.grades) / len(
        request.grades
    )
    improved = quality_gain >= proposal.evaluation.get("min_quality_gain", 0.1)
    baseline_cost = sum((cost for label, cost in exact_costs if label == "baseline"), Decimal("0"))
    candidate_cost = sum(
        (cost for label, cost in exact_costs if label == "candidate"), Decimal("0")
    )
    cost_ok = candidate_cost <= baseline_cost * Decimal(str(proposal.evaluation["max_cost_ratio"]))
    latency_ok = (
        sum(r["candidate_seconds"] for r in measured)
        <= sum(r["baseline_seconds"] for r in measured) * proposal.evaluation["max_latency_ratio"]
    )
    business = business_comparison(session, proposal, proposal.evaluation)
    business_expired = proposal.evaluation.get("business_deadline") and datetime.fromisoformat(
        proposal.evaluation["business_deadline"]
    ) <= session.scalar(select(func.now()))
    cases_ok = all(
        row.candidate_score >= proposal.evaluation.get("min_case_score", 0)
        for row in request.grades
    )
    total_cost_ok = baseline_cost + candidate_cost + Decimal(
        proposal.evaluation.get("review_cost_cap", "0")
    ) <= Decimal(proposal.evaluation.get("max_total_cost_usd", "1000000"))
    passed = (
        improved
        and cost_ok
        and latency_ok
        and not any(row.critical_regression for row in request.grades)
        and not simulation
        and business["passed"]
        and cases_ok
        and total_cost_ok
    )
    proposal.evaluation = {
        **proposal.evaluation,
        "passed": passed,
        "simulation": simulation,
        "status": "failed"
        if business_expired and not business["passed"]
        else "waiting_business"
        if not business["passed"]
        else "reviewed",
        "grades": [r.model_dump(mode="json") for r in request.grades],
        "measurements": measured,
        "quality_gain": quality_gain,
        "business": business,
        "criteria_results": {
            "quality": improved,
            "cost": cost_ok,
            "latency": latency_ok,
            "case_thresholds": cases_ok,
            "total_cost": total_cost_ok,
            "no_critical_regression": not any(r.critical_regression for r in request.grades),
        },
        "grading": "deterministic_owner_checks"
        if proposal.evaluation.get("automatic")
        else "owner-scored observed outputs; no LLM self-grading",
    }
    audit(
        session,
        "learning.evaluation_graded",
        proposal.id,
        details={"passed": passed, "simulation": simulation},
    )
    from app.learning_memory import refresh_proposal_lessons

    refresh_proposal_lessons(session, proposal)
    return proposal


def check_result(result, check):
    value = result
    try:
        for part in check["field"].split("."):
            value = value[int(part)] if isinstance(value, list) else value[part]
        expected = check.get("value")
        if check["operator"] == "equals":
            numeric = all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in (value, expected)
            )
            return (numeric or type(value) is type(expected)) and value == expected
        if check["operator"] == "contains":
            return isinstance(value, (str, list)) and expected in value
        if check["operator"] == "nonempty":
            return bool(value)
        if isinstance(value, bool) or value is None:
            return False
        left, right = Decimal(str(value)), Decimal(str(expected))
        if not left.is_finite() or not right.is_finite():
            return False
        return left >= right if check["operator"] == "gte" else left <= right
    except (KeyError, IndexError, TypeError, ValueError, InvalidOperation):
        return False


def automatic_grades(session, proposal):
    from app.role_contracts import output_contract

    grades = []
    for pair, checks in zip(
        proposal.evaluation["pairs"], proposal.evaluation["case_checks"], strict=True
    ):
        scores, critical = [], False
        for label in ("baseline", "candidate"):
            job = session.get(Job, uuid.UUID(pair[label]))
            if not job or job.status != "succeeded":
                raise DomainError("evaluation_runs_incomplete")
            result = {k: v for k, v in (job.result or {}).items() if k != "simulation"}
            try:
                output_contract(job.execution_snapshot["role"]).model_validate(result)
                context = json.loads(job.payload["text"])
                if not isinstance(context, dict):
                    raise ValueError("Structured evaluation input required")
                sources = {item["id"] for item in context.get("sources", [])}
                refs = set(result.get("evidence_ids", [])) | {
                    ref
                    for finding in result.get("findings", [])
                    for ref in finding.get("evidence_ids", [])
                }
                valid = not (refs - sources)
            except (ValueError, KeyError, TypeError):
                valid = False
            scores.append(
                5 * sum(check_result(result, c) for c in checks) / len(checks) if valid else 0
            )
            if label == "candidate":
                critical = not valid
        grades.append(
            EvaluationGrade(
                baseline_job_id=pair["baseline"],
                candidate_job_id=pair["candidate"],
                baseline_score=scores[0],
                candidate_score=scores[1],
                critical_regression=critical,
                evidence_note="Host-scored explicit owner checks, schema "
                "and input evidence references.",
            )
        )
    return EvaluationGrades(grades=grades)


def advance_evaluations(factory, settings=None):
    """Score finished pairs in the existing worker; never schedules extra API calls."""
    with factory.begin() as session:
        proposals = session.scalars(
            select(LearningProposal)
            .where(
                LearningProposal.evaluation["status"].astext.in_(["running", "waiting_business"]),
                LearningProposal.evaluation["policy_version"].astext == "learning-evaluation-v2",
            )
            .order_by(
                (LearningProposal.evaluation["status"].astext == "running").desc(),
                LearningProposal.created_at,
            )
            .with_for_update(skip_locked=True)
            .limit(10)
        ).all()
        for proposal in proposals:
            try:
                with session.begin_nested():
                    advance_evaluation(session, proposal)
                    session.flush()
            except Exception as exc:
                from app.controller_runtime import failure_code

                proposal.evaluation = {
                    **proposal.evaluation,
                    "passed": False,
                    "status": "failed",
                    "reason": failure_code(exc),
                }
                audit(
                    session,
                    "learning.evaluation_controller_failed",
                    proposal.id,
                    actor="worker",
                    details={"code": failure_code(exc), "error_type": type(exc).__name__},
                )
    if settings is not None:
        from app.learning_review import advance_reviews

        advance_reviews(factory, settings)


def advance_evaluation(session, proposal):
    now = session.scalar(select(func.now()))
    if proposal.evaluation["status"] == "waiting_business":
        if now >= datetime.fromisoformat(proposal.evaluation["business_deadline"]):
            proposal.evaluation = {
                **proposal.evaluation,
                "status": "failed",
                "passed": False,
                "reason": "business_deadline",
            }
        return
    ids = [uuid.UUID(value) for pair in proposal.evaluation["pairs"] for value in pair.values()]
    statuses = session.scalars(select(Job.status).where(Job.id.in_(ids))).all()
    if (
        any(status not in {"succeeded", "failed"} for status in statuses)
        and datetime.fromisoformat(proposal.evaluation["deadline"]) <= now
    ):
        for job in session.scalars(
            select(Job).where(Job.id.in_(ids)).order_by(Job.id).with_for_update()
        ):
            if job.status not in {"succeeded", "failed"}:
                job.cancel_requested = True
                if job.status != "running":
                    job.status, job.error_code = "failed", "evaluation_deadline"
        proposal.evaluation = {
            **proposal.evaluation,
            "passed": False,
            "status": "failed",
            "reason": "evaluation_deadline",
        }
        return
    if "failed" in statuses:
        proposal.evaluation = {
            **proposal.evaluation,
            "passed": False,
            "status": "failed",
            "reason": "evaluation_job_failed",
        }
        from app.learning_memory import refresh_proposal_lessons

        refresh_proposal_lessons(session, proposal)
        return
    if len(statuses) != len(ids) or any(status != "succeeded" for status in statuses):
        return
    if not proposal.evaluation.get("automatic"):
        return
    grade(session, proposal.id)
