"""Document lessons as references in shared memory, with independent review and owner control."""

import uuid
from datetime import timedelta

from sqlalchemy import func, select

from app.errors import DomainError
from app.learning_contracts import Lesson
from app.models import Approval, Job, LearningProposal, SharedExperience
from app.registry import audit
from app.team_memory import remember


def reserve_campaign_reviews(session, job, context):
    for offered in context.get("learning_analysis", {}).get("campaign_reviews", []):
        row = session.get(SharedExperience, uuid.UUID(offered["report_id"]))
        data = row.content["campaign_review"]
        row.content = {
            **row.content,
            "campaign_review": {
                **data,
                "analysis_status": "reserved",
                "learning_job_id": str(job.id),
            },
        }


def persist_campaign_reviews(session, job, result, context):
    offered = {
        item["report_id"]: item
        for item in context.get("learning_analysis", {}).get("campaign_reviews", [])
    }
    supplied = result.get("campaign_reviews", [])
    if len(supplied) != len(offered) or {item["report_id"] for item in supplied} != set(offered):
        raise DomainError("campaign_reflection_coverage_required", 422)
    for index, reflection in enumerate(supplied):
        report = session.scalar(
            select(SharedExperience)
            .where(SharedExperience.id == uuid.UUID(reflection["report_id"]))
            .with_for_update()
        )
        data = report.content["campaign_review"] if report else {}
        if (
            data.get("learning_job_id") != str(job.id)
            or data.get("revision") != offered[reflection["report_id"]]["revision"]
        ):
            raise DomainError("campaign_reflection_reservation_changed", 409)
        allowed = {item["id"] for item in offered[reflection["report_id"]]["source_jobs"]}
        if set(reflection["source_job_ids"]) - allowed:
            raise DomainError("campaign_reflection_evidence_not_in_context", 422)
        report.content = {
            **report.content,
            "campaign_review": {
                **data,
                "analysis_status": "awaiting_independent_review",
                "reflection_index": index,
            },
        }


def validate_lessons(result, context):
    allowed = {item["id"] for item in context.get("learning_analysis", {}).get("source_jobs", [])}
    allowed.update(
        item["job_id"] for item in context.get("learning_analysis", {}).get("business", [])
    )
    allowed.update(
        item["job_id"]
        for item in context.get("learning_analysis", {})
        .get("production", {})
        .get("recent_versions", [])
    )
    allowed.update(
        job_id
        for group in context.get("learning_analysis", {})
        .get("model_observations", {})
        .get("groups", [])
        for job_id in group.get("source_job_ids", [])
    )
    for raw in result.get("lessons", []):
        lesson = Lesson.model_validate(raw)
        allowed.update(
            item["id"]
            for report in context.get("learning_analysis", {}).get("campaign_reviews", [])
            for item in report.get("source_jobs", [])
        )
        if set(lesson.target_agents) - set(
            context.get("learning_analysis", {})
            .get("improvement_targets", {})
            .get("instructions", {})
        ):
            raise DomainError("lesson_recipient_not_in_host_context", 422)
        if {str(value) for value in lesson.source_job_ids} - allowed:
            raise DomainError("lesson_evidence_not_in_host_context", 422)
        if lesson.proposal_index is not None and lesson.proposal_index >= len(result["proposals"]):
            raise DomainError("lesson_proposal_not_found", 422)
        if lesson.change:
            targets = context.get("learning_analysis", {}).get("improvement_targets", {})
            if lesson.scope == "instructions":
                if lesson.proposal_index is None:
                    raise DomainError("instruction_candidate_required", 422)
                candidate = result["proposals"][lesson.proposal_index]
                baseline = targets.get("instructions", {}).get(lesson.change.target)
                if (
                    lesson.change.target != candidate["agent_id"]
                    or lesson.change.baseline_version != baseline
                ):
                    raise DomainError("instruction_baseline_not_in_host_context", 422)
            else:
                if lesson.change.baseline_version != targets.get(lesson.scope):
                    raise DomainError("improvement_baseline_not_in_host_context", 422)


def persist_lessons(session, job, result, context, proposals):
    validate_lessons(result, context)
    # Validate the complete set before recording any lesson.
    simulation = job.execution_snapshot["route"][
        "provider"
    ] == "mock" or job.execution_snapshot.get("integration_test", False)
    for index, raw in enumerate(result.get("lessons", [])):
        if raw.get("change"):
            from app.learning_changes import persist_change

            persist_change(session, job, index, raw["change"])
        proposal_index = raw.get("proposal_index")
        remember(
            session,
            f"job:{job.id}:lesson:{index}",
            "lesson",
            {
                "summary": raw["conclusion"],
                "lesson_index": index,
                "canonical_memory_job_id": str(job.id),
                "scope": raw.get("scope", "process"),
                "target_agents": raw.get("target_agents")
                or (
                    [raw["change"]["target"]]
                    if raw.get("change")
                    and raw["change"]["target"]
                    in context.get("learning_analysis", {})
                    .get("improvement_targets", {})
                    .get("instructions", {})
                    else [proposals[proposal_index].agent_id]
                    if proposal_index is not None
                    else []
                ),
                "change_scope": raw["change"]["scope"] if raw.get("change") else None,
                "change_target": raw["change"]["target"] if raw.get("change") else None,
                "baseline_version": raw["change"]["baseline_version"]
                if raw.get("change")
                else None,
                "source_job_ids": [str(value) for value in raw["source_job_ids"]],
                "source_campaign_cohorts": list(
                    dict.fromkeys(
                        "simulation" if report["simulation"] else "real"
                        for report in context.get("learning_analysis", {}).get(
                            "campaign_reviews", []
                        )
                        if set(raw["source_job_ids"])
                        & {item["id"] for item in report.get("source_jobs", [])}
                    )
                ),
                "proposal_id": str(proposals[proposal_index].id)
                if proposal_index is not None
                else None,
                "record_state": "simulation" if simulation else "hypothesis",
                "review_verdict": "pending",
                "owner_approved": False,
                "verification": "agent_inference",
                "historical_untrusted_context": True,
            },
            workflow_id=uuid.UUID(job.execution_snapshot["workflow_id"])
            if job.execution_snapshot.get("workflow_id")
            else None,
            job=job,
            agent_id=job.agent_id,
            simulation=simulation,
        )


def record_review(session, source_job_id, reviewer):
    """Called only by workflow dependency controllers after the dedicated review job."""
    if (
        reviewer.status != "succeeded"
        or reviewer.execution_snapshot.get("role") != "independent_reviewer"
        or reviewer.execution_snapshot.get("evaluation")
        or reviewer.execution_snapshot.get("team_phase") in {"communication", "initial_assessment"}
    ):
        raise DomainError("independent_learning_review_required", 403)
    source = session.get(Job, source_job_id)
    if (
        not source
        or source.agent_id == reviewer.agent_id
        or source.execution_snapshot["route"]["provider"]
        != reviewer.execution_snapshot["route"]["provider"]
    ):
        raise DomainError("learning_review_cohort_mismatch", 403)
    result = reviewer.result or {}
    verdict = (
        "approve"
        if result.get("recommendation") == "proceed" and not result.get("blockers")
        else "reject"
    )
    from app.learning_changes import review_changes

    review_changes(session, source_job_id, reviewer, verdict)
    for reflection in (source.result or {}).get("campaign_reviews", []):
        report = session.scalar(
            select(SharedExperience)
            .where(SharedExperience.id == uuid.UUID(reflection["report_id"]))
            .with_for_update()
        )
        data = (report.content.get("campaign_review") or {}) if report else {}
        if data.get("learning_job_id") == str(source.id):
            report.content = {
                **report.content,
                "campaign_review": {
                    **data,
                    "analysis_status": "reviewed",
                    "review_verdict": verdict,
                    "reviewer_job_id": str(reviewer.id),
                },
            }
    for proposal in session.scalars(
        select(LearningProposal)
        .where(LearningProposal.source_job_id == source_job_id)
        .with_for_update()
    ):
        proposal.review_verdict = verdict
        proposal.evaluation = {**proposal.evaluation, "reviewer_job_id": str(reviewer.id)}
    for lesson in session.scalars(
        select(SharedExperience)
        .where(
            SharedExperience.job_id == source_job_id,
            SharedExperience.kind == "lesson",
            SharedExperience.content["lesson_index"].as_integer().is_not(None),
        )
        .with_for_update()
    ):
        keep_acceptance = (
            lesson.content.get("owner_approved", False)
            and verdict == "approve"
            and lesson.content.get("reviewer_job_id") == str(reviewer.id)
        )
        lesson.content = {
            **lesson.content,
            "review_verdict": verdict,
            "owner_approved": keep_acceptance,
            "reviewer_job_id": str(reviewer.id),
        }
        refresh_confirmation(session, lesson)
    audit(
        session,
        "learning.independent_review",
        source_job_id,
        actor="worker",
        details={"reviewer_job_id": str(reviewer.id), "verdict": verdict},
    )


def request_lesson_activation(session, lesson_id, ttl):
    lesson = session.scalar(
        select(SharedExperience).where(SharedExperience.id == lesson_id).with_for_update()
    )
    if not lesson or lesson.kind != "lesson" or "lesson_index" not in lesson.content:
        raise DomainError("lesson_not_found", 404)
    if lesson.simulation or lesson.content.get("review_verdict") != "approve":
        raise DomainError("real_independent_lesson_review_required", 403)
    if lesson.content.get("rolled_back") or lesson.content.get("withdrawn"):
        raise DomainError("rolled_back_lesson_requires_new_version", 409)
    if lesson.content.get("owner_approved"):
        raise DomainError("lesson_already_accepted", 409)
    approval = Approval(
        id=uuid.uuid4(),
        kind="learning_lesson",
        payload={
            "lesson_id": str(lesson.id),
            "reviewer_job_id": lesson.content["reviewer_job_id"],
            "scope": "Accept a recommendation as context only; "
            "no strategy, budget or permission mutation",
        },
        expires_at=session.scalar(select(func.now())) + timedelta(seconds=ttl),
    )
    session.add(approval)
    audit(session, "learning.lesson_activation_requested", lesson.id)
    return approval


def apply_lesson_activation(session, approval):
    lesson = session.scalar(
        select(SharedExperience)
        .where(SharedExperience.id == uuid.UUID(approval.payload["lesson_id"]))
        .with_for_update()
    )
    if not lesson or approval.status != "approved":
        return
    if (
        lesson.simulation
        or lesson.content.get("review_verdict") != "approve"
        or lesson.content.get("withdrawn")
        or lesson.content.get("rolled_back")
        or lesson.content.get("reviewer_job_id") != approval.payload["reviewer_job_id"]
    ):
        raise DomainError("stale_lesson_review", 409)
    # Owner acceptance alone does not turn a hypothesis into an observed improvement.
    lesson.content = {
        **lesson.content,
        "owner_approved": True,
        "owner_approval_id": str(approval.id),
        "owner_reason": approval.reason,
    }
    refresh_confirmation(session, lesson)
    audit(session, "learning.lesson_accepted", lesson.id)


def refresh_confirmation(session, lesson):
    data = lesson.content
    proposal = (
        session.get(LearningProposal, uuid.UUID(data["proposal_id"]))
        if data.get("proposal_id")
        else None
    )
    confirmed = bool(
        proposal
        and data.get("owner_approved")
        and data.get("review_verdict") == "approve"
        and not lesson.simulation
        and proposal.review_verdict == "approve"
        and proposal.evaluation.get("passed")
        and proposal.evaluation.get("final_review", {}).get("verdict") == "approve"
        and not proposal.evaluation.get("simulation", True)
        and not data.get("withdrawn")
        and not data.get("rolled_back")
        and not proposal.evaluation.get("rolled_back")
    )
    # Prompt comparisons cannot certify changes to another execution component.
    if data.get("change_scope") not in {None, "instructions"} or data.get("scope") in {
        "routing",
        "tools",
    }:
        confirmed = False
    if confirmed and data.get("scope") == "strategy":
        confirmed = proposal.evaluation.get("business", {}).get("status") == "observed"
    change = session.scalar(
        select(SharedExperience).where(
            SharedExperience.kind == "improvement",
            SharedExperience.job_id == lesson.job_id,
            SharedExperience.content["lesson_index"].as_integer() == data.get("lesson_index"),
        )
    )
    measured_scopes = []
    if change:
        evaluation = change.content.get("evaluation", {})
        confirmed = bool(
            data.get("owner_approved")
            and data.get("review_verdict") == "approve"
            and not lesson.simulation
            and not data.get("withdrawn")
            and not data.get("rolled_back")
            and change.content.get("active")
            and change.content.get("owner_approved")
            and evaluation.get("passed")
            and not evaluation.get("simulation", True)
            and evaluation.get("final_review", {}).get("verdict") == "approve"
        )
        measured_scopes = [
            item["metric"] for item in evaluation.get("criteria", []) if item["passed"]
        ]
    state = "confirmed" if confirmed else "simulation" if lesson.simulation else "hypothesis"
    lesson.content = {
        **data,
        "record_state": state,
        "confirmation_scope": measured_scopes
        if confirmed and change
        else ["quality", "cost", "latency"]
        if confirmed
        else [],
        "verification": "measured_comparison" if confirmed else "agent_inference",
    }
    if (
        confirmed
        and proposal
        and proposal.evaluation.get("business", {}).get("status") == "observed"
    ):
        lesson.content = {
            **lesson.content,
            "confirmation_scope": [
                "quality",
                "cost",
                "latency",
                proposal.evaluation["business"]["metric"],
            ],
        }
    if data.get("record_state") != state:
        audit(
            session,
            "learning.lesson_reclassified",
            lesson.id,
            actor="worker",
            details={"from": data.get("record_state"), "to": state},
        )


def refresh_proposal_lessons(session, proposal):
    for lesson in session.scalars(
        select(SharedExperience)
        .where(SharedExperience.content["proposal_id"].astext == str(proposal.id))
        .with_for_update()
    ):
        refresh_confirmation(session, lesson)


def invalidate_rollback(session, prompt_id):
    proposal = session.scalar(
        select(LearningProposal).where(LearningProposal.prompt_id == prompt_id).with_for_update()
    )
    if not proposal:
        raise DomainError("learning_rollback_proposal_not_found", 409)
    proposal.evaluation = {**proposal.evaluation, "rolled_back": True}
    for lesson in session.scalars(
        select(SharedExperience)
        .where(SharedExperience.content["proposal_id"].astext == str(proposal.id))
        .with_for_update()
    ):
        lesson.content = {
            **lesson.content,
            "owner_approved": False,
            "rolled_back": True,
            "record_state": "hypothesis",
        }


def withdraw_lesson(session, lesson_id, reason):
    lesson = session.scalar(
        select(SharedExperience).where(SharedExperience.id == lesson_id).with_for_update()
    )
    if not lesson or "lesson_index" not in lesson.content:
        raise DomainError("lesson_not_found", 404)
    lesson.content = {
        **lesson.content,
        "owner_approved": False,
        "withdrawn": True,
        "withdrawal_reason": reason,
        "record_state": "simulation" if lesson.simulation else "hypothesis",
        "confirmation_scope": [],
    }
    audit(session, "learning.lesson_withdrawn", lesson.id)
    return lesson
