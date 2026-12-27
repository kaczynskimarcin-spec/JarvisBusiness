import uuid

from sqlalchemy import func, select

from app.errors import DomainError
from app.models import Approval, Job, PromptVersion
from app.registry import audit, get_agent


def decide(session, approval_id, decision):
    approval = session.scalar(select(Approval).where(Approval.id == approval_id).with_for_update())
    if approval is None:
        raise DomainError("approval_not_found", 404)
    if approval.status != "pending":
        raise DomainError("approval_already_decided")
    now = session.scalar(select(func.now()))
    expired = approval.expires_at <= now
    approval.status = (
        "expired" if expired else "approved" if decision.decision == "approve" else "rejected"
    )
    approval.reason = decision.reason
    approval.decided_at = now
    if approval.kind == "prompt_activation" and approval.status == "approved":
        agent = get_agent(session, approval.payload["agent_id"], lock=True)
        if agent.prompt_revision != approval.payload["prompt_revision"]:
            raise DomainError("stale_prompt_activation")
        prompt = session.get(PromptVersion, uuid.UUID(approval.payload["prompt_id"]))
        if prompt is None or prompt.agent_id != agent.id:
            raise DomainError("prompt_not_found", 404)
        agent.active_prompt_id = prompt.id
        agent.prompt_revision += 1
    elif approval.kind == "campaign_execution":
        from app.campaign_policy import apply_activation

        if approval.status == "approved" and approval.payload.get("resume"):
            raise DomainError("pilot_retired", 409)
        apply_activation(session, approval)
    elif approval.kind == "job_execution":
        job = session.scalar(select(Job).where(Job.id == approval.job_id).with_for_update())
        if job is None or job.status != "waiting_approval":
            raise DomainError("job_not_awaiting_approval")
        job.status = "queued" if approval.status == "approved" else "failed"
        job.error_code = None if approval.status == "approved" else f"approval_{approval.status}"
    elif approval.kind == "product_acceptance" and approval.status == "approved":
        from app.products import check_acceptance

        check_acceptance(session, approval)
    elif approval.kind == "commerce_publication":
        from app.commerce_engine import apply_publication_approval

        apply_publication_approval(session, approval)
    elif approval.kind == "learning_lesson":
        from app.learning_memory import apply_lesson_activation

        apply_lesson_activation(session, approval)
    elif approval.kind in {
        "workflow_product",
        "collaboration_resolution",
    }:
        from app.workflows import apply_approval

        apply_approval(session, approval)
    audit(session, f"approval.{approval.status}", approval.id, job_id=approval.job_id)
    return approval


def expire_pending(session):
    approvals = session.scalars(
        select(Approval)
        .where(
            Approval.status == "pending",
            Approval.expires_at <= func.now(),
        )
        .with_for_update(skip_locked=True)
        .limit(100)
    ).all()
    for approval in approvals:
        try:
            with session.begin_nested():
                approval.status = "expired"
                if approval.job_id:
                    job = session.get(Job, approval.job_id)
                    if job and job.status == "waiting_approval":
                        job.status, job.error_code = "failed", "approval_expired"
                elif approval.kind == "commerce_publication":
                    from app.commerce_engine import apply_publication_approval

                    apply_publication_approval(session, approval)
                elif approval.kind == "campaign_execution":
                    from app.campaign_policy import apply_activation

                    apply_activation(session, approval)
                elif approval.kind in {
                    "workflow_product",
                    "collaboration_resolution",
                }:
                    from app.workflows import apply_approval

                    apply_approval(session, approval)
                session.flush()
        except Exception as exc:
            from app.controller_runtime import failure_code

            # Expiry remains effective even if a stale linked controller cannot advance.
            approval.status = "expired"
            if approval.job_id:
                job = session.get(Job, approval.job_id)
                if job and job.status == "waiting_approval":
                    job.status, job.error_code = "failed", "approval_expired"
            audit(
                session,
                "approval.expiry_hook_failed",
                approval.id,
                actor="worker",
                details={"code": failure_code(exc), "error_type": type(exc).__name__},
            )
        audit(session, "approval.expired", approval.id, actor="worker", job_id=approval.job_id)
    return len(approvals)
