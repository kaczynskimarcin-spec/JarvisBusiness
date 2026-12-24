"""Independent review binds to immutable measured evidence, after grading, before activation."""

import json
import uuid
from decimal import Decimal

from sqlalchemy import select

from app.agent_schemas import AgentJobCreate
from app.capabilities import fingerprint
from app.errors import DomainError
from app.models import Job, LearningProposal, SharedExperience
from app.registry import audit


def evidence_hash(evaluation):
    return fingerprint({key: value for key, value in evaluation.items() if key != "final_review"})


def require_review(session, evaluation):
    review = evaluation.get("final_review", {})
    job = session.get(Job, uuid.UUID(review["job_id"])) if review.get("job_id") else None
    if (
        not job
        or job.status != "succeeded"
        or job.agent_id != "independent-reviewer"
        or job.execution_snapshot["route"]["provider"] == "mock"
        or review.get("evidence_hash") != evidence_hash(evaluation)
        or review.get("verdict") != "approve"
        or job.result.get("recommendation") != "proceed"
        or job.result.get("blockers")
    ):
        raise DomainError("current_independent_post_evaluation_review_required", 403)


def advance_one(session, subject, settings):
    is_prompt = isinstance(subject, LearningProposal)
    evaluation = subject.evaluation if is_prompt else subject.content["evaluation"]
    if not evaluation.get("passed") or evaluation.get("simulation", True):
        return
    source_id = subject.source_job_id if is_prompt else subject.job_id
    source = session.get(Job, source_id)
    if not source or source.execution_snapshot["route"]["provider"] == "mock":
        return
    review = evaluation.get("final_review", {})
    digest = evidence_hash(evaluation)
    if review.get("evidence_hash") and review["evidence_hash"] != digest:
        raise DomainError("evaluation_changed_new_version_required")
    if review.get("job_id"):
        job = session.get(Job, uuid.UUID(review["job_id"]))
        verdict = (
            "pending"
            if job and job.status not in {"succeeded", "failed"}
            else "approve"
            if job
            and job.status == "succeeded"
            and job.result.get("recommendation") == "proceed"
            and not job.result.get("blockers")
            else "reject"
        )
        final = {**review, "verdict": verdict}
    else:
        from app.execution import enqueue_agent

        cap = Decimal(evaluation.get("review_cost_cap", "0"))
        if not cap:
            # Historical comparisons need a fresh version with an explicit review budget.
            return
        measured = evaluation.get("measurements", [])
        examples = []
        for pair in evaluation.get("pairs", [])[:4]:
            for label in ("baseline", "candidate"):
                observed = session.get(Job, uuid.UUID(pair[label]))
                if observed:
                    examples.append(
                        {
                            "job_id": str(observed.id),
                            "variant": label,
                            "prompt_id": observed.execution_snapshot.get("prompt_id"),
                            "model": observed.execution_snapshot.get("route", {}).get("model"),
                            "output_excerpt": json.dumps(observed.result or {})[:1600],
                        }
                    )
        context = {
            "scope": (
                "Independent post-evaluation review: challenge evidence, attribution, "
                "regressions and proposed activation. Never activate or publish."
            ),
            "learning": {
                "subject_id": str(subject.id),
                "evidence_hash": digest,
                "hypothesis": subject.hypothesis if is_prompt else subject.content["plan"],
                "criteria": evaluation.get("criteria", evaluation.get("criteria_results", {})),
                "quality_gain": evaluation.get("quality_gain"),
                "measurements": measured,
                "business": evaluation.get("business", {}),
                "pair_references": evaluation.get("pairs", []),
                "observed_output_sample": examples,
                "limitations": (
                    "All host measurements, bounded output sample; observed comparison, "
                    "not causal sales uplift; no activation without owner approval"
                ),
            },
        }
        job, _ = enqueue_agent(
            session,
            AgentJobCreate(
                agent_id="independent-reviewer",
                text=json.dumps(context),
                provider=evaluation["provider"],
                max_cost_usd=cap,
                max_attempts=1,
                complexity=3,
                max_output_tokens=4096,
                stage=f"learning-final-review:{subject.id}",
            ),
            f"learning-final-review:{subject.id}:{digest}",
            settings,
            campaign_id=source.execution_snapshot.get("campaign", {}).get("id"),
        )
        final = {"job_id": str(job.id), "evidence_hash": digest, "verdict": "pending"}
    updated = {**evaluation, "final_review": final}
    if is_prompt:
        subject.evaluation = updated
        from app.learning_memory import refresh_proposal_lessons

        refresh_proposal_lessons(session, subject)
    else:
        subject.content = {**subject.content, "evaluation": updated}
    if final.get("verdict") in {"approve", "reject"} and review.get("verdict") != final["verdict"]:
        audit(
            session,
            "learning.final_review_completed",
            subject.id,
            actor="worker",
            details={"verdict": final["verdict"], "reviewer_job_id": final["job_id"]},
        )


def advance_reviews(factory, settings):
    with factory.begin() as session:
        proposals = session.scalars(
            select(LearningProposal)
            .where(
                LearningProposal.evaluation["passed"].as_boolean().is_(True),
                LearningProposal.evaluation["final_review"]["verdict"].astext.is_distinct_from(
                    "approve"
                ),
                LearningProposal.evaluation["final_review"]["verdict"].astext.is_distinct_from(
                    "reject"
                ),
                LearningProposal.evaluation["final_review"]["verdict"].astext.is_distinct_from(
                    "blocked"
                ),
                LearningProposal.evaluation["simulation"].as_boolean().is_(False),
                LearningProposal.evaluation["review_cost_cap"].astext.is_not(None),
            )
            .order_by(LearningProposal.created_at)
            .with_for_update(skip_locked=True)
            .limit(10)
        ).all()
        changes = session.scalars(
            select(SharedExperience)
            .where(
                SharedExperience.kind == "improvement",
                SharedExperience.content["evaluation"]["passed"].as_boolean().is_(True),
                SharedExperience.content["evaluation"]["final_review"][
                    "verdict"
                ].astext.is_distinct_from("approve"),
                SharedExperience.content["evaluation"]["final_review"][
                    "verdict"
                ].astext.is_distinct_from("reject"),
                SharedExperience.content["evaluation"]["final_review"][
                    "verdict"
                ].astext.is_distinct_from("blocked"),
                SharedExperience.simulation.is_(False),
            )
            .order_by(SharedExperience.created_at)
            .with_for_update(skip_locked=True)
            .limit(10)
        ).all()
        for subject in list(proposals) + list(changes):
            try:
                with session.begin_nested():
                    advance_one(session, subject, settings)
                    session.flush()
            except Exception as exc:
                from app.controller_runtime import failure_code

                # Preserve measurements and isolate the failure; never mark it reviewed.
                evaluation = (
                    subject.evaluation
                    if isinstance(subject, LearningProposal)
                    else subject.content["evaluation"]
                )
                updated = {
                    **evaluation,
                    "final_review": {"verdict": "blocked", "reason": failure_code(exc)},
                }
                if isinstance(subject, LearningProposal):
                    subject.evaluation = updated
                else:
                    subject.content = {**subject.content, "evaluation": updated}
                audit(
                    session,
                    "learning.final_review_blocked",
                    subject.id,
                    actor="worker",
                    details={"code": failure_code(exc), "error_type": type(exc).__name__},
                )
