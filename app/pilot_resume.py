"""Owner-gated continuation of the private pilot before any production call."""

import uuid
from decimal import Decimal

from sqlalchemy import func, select

from app.campaign import digest
from app.campaign_policy import check_scope, policy, portfolio, scope
from app.capabilities import load_config
from app.errors import DomainError
from app.models import Approval, BudgetAccount, CostEntry, Job, Run, Workflow, WorkflowStage
from app.registry import audit

PRESERVED = {"research_extract", "research", "finance", "manager", "reviewer"}


def checkpoint(session, workflow):
    from app.pilot_campaign import check_plan

    if load_config("routing_policy.json").get("active_profile") != "test":
        raise DomainError("integration_test_requires_test_routing", 403)
    plan = check_plan(session, workflow)
    if not plan.get("integration_test") or not workflow.brief.get("pilot_started_at"):
        raise DomainError("pilot_not_resumable", 409)
    root = portfolio(session, workflow.brief["research_portfolio_id"])
    retry = workflow.brief.get("pilot_product_retry")
    quality_retry = workflow.brief.get("pilot_quality_retry")
    marketing_resume = workflow.brief.get("pilot_marketing_resume")
    preserved = (
        (PRESERVED | {"product", "quality", "product_review"})
        if marketing_resume
        else (PRESERVED | {"product"} if quality_retry else PRESERVED)
    )
    expected_stages = (
        preserved
        if marketing_resume
        else preserved | {"quality"}
        if quality_retry
        else (PRESERVED | {"product"} if retry else PRESERVED)
    )
    check_scope(session, root, approval_required=not bool(retry or quality_retry))
    rows = session.execute(
        select(WorkflowStage, Job)
        .join(Job, WorkflowStage.job_id == Job.id)
        .where(WorkflowStage.workflow_id == workflow.id)
        .order_by(WorkflowStage.stage)
    ).all()
    jobs = session.scalars(
        select(Job).where(Job.execution_snapshot["workflow_id"].astext == str(workflow.id))
    ).all()
    historical = (
        {uuid.UUID(retry["failed_job_id"])}
        if (quality_retry or marketing_resume) and retry
        else set()
    )
    if marketing_resume and quality_retry:
        historical.add(uuid.UUID(quality_retry["previous_job_id"]))
    if (
        {stage.stage for stage, _ in rows} != expected_stages
        or len(rows) != len(expected_stages)
        or {job.id for job in jobs} != ({job.id for _, job in rows} | historical)
        or any(
            job.attempts != 1
            or (
                job.status != "failed" or job.error_code != "product_design_scope_changed"
                if retry and str(job.id) == retry["failed_job_id"]
                else job.status != "succeeded"
            )
            for job in jobs
        )
    ):
        raise DomainError("pilot_resume_checkpoint_incomplete", 409)
    if (
        retry
        and not quality_retry
        and not marketing_resume
        and not any(
            stage.stage == "product" and str(job.id) == retry["failed_job_id"]
            for stage, job in rows
        )
    ):
        raise DomainError("pilot_retry_job_changed", 409)
    quality_binding = None
    if quality_retry and not marketing_resume:
        from pathlib import Path

        from app.products import quality_context
        from app.quality_gate import quality_passed

        failed_quality = next(job for stage, job in rows if stage.stage == "quality")
        product_job = next(job for stage, job in rows if stage.stage == "product")
        if (
            str(failed_quality.id) != quality_retry["previous_job_id"]
            or quality_passed(failed_quality.result)
            or not product_job.result.get("artifact_id")
        ):
            raise DomainError("pilot_quality_not_retryable", 409)
        product, dossier = quality_context(session, uuid.UUID(product_job.result["artifact_id"]))
        if not dossier["passed"]:
            raise DomainError("pilot_artifact_requires_repair", 409)
        quality_binding = digest(
            {
                "product": product,
                "dossier": dossier,
                "policy": {
                    name: (Path(__file__).parent / name).read_text(encoding="utf-8")
                    for name in ("execution.py", "quality_gate.py", "visual_quality.py")
                },
            }
        )
    if marketing_resume:
        from app.products import quality_context
        from app.quality_gate import quality_passed

        completed = {stage.stage: job for stage, job in rows}
        if (
            not quality_passed(completed["quality"].result)
            or completed["product_review"].result.get("recommendation") != "proceed"
            or completed["product_review"].result.get("blockers")
        ):
            raise DomainError("pilot_resume_decision_veto", 403)
        product, dossier = quality_context(
            session, uuid.UUID(completed["product"].result["artifact_id"])
        )
        if not dossier["passed"]:
            raise DomainError("pilot_artifact_requires_repair", 409)
        from pathlib import Path

        quality_binding = digest(
            {
                "product": product,
                "dossier": dossier,
                "controller": (Path(__file__).parent / "pilot_campaign.py").read_text(
                    encoding="utf-8"
                ),
                "execution": (Path(__file__).parent / "execution.py").read_text(encoding="utf-8"),
            }
        )
    decisions = {
        stage.stage: job.result for stage, job in rows if stage.stage in {"manager", "reviewer"}
    }
    if any(
        value.get("recommendation") != "proceed" or value.get("blockers")
        for value in decisions.values()
    ):
        raise DomainError("pilot_resume_decision_veto", 403)
    gate = session.get(Approval, workflow.gate_approval_id) if workflow.gate_approval_id else None
    now = session.scalar(select(func.now()))
    if (
        not gate
        or gate.kind != "workflow_product"
        or gate.status != "approved"
        or gate.expires_at <= now
        or gate.payload.get("workflow_id") != str(workflow.id)
    ):
        raise DomainError("product_approval_required", 403)
    entries = session.execute(
        select(Run, CostEntry)
        .join(CostEntry, CostEntry.run_id == Run.id)
        .where(Run.job_id.in_([job.id for job in jobs]))
        .order_by(Run.job_id)
    ).all()
    if len(entries) != len(jobs) or any(
        run.status
        != ("failed" if retry and str(run.job_id) == retry["failed_job_id"] else "succeeded")
        or run.model != "gpt-6-luna"
        or cost.state != "known"
        or cost.amount is None
        or cost.currency != "USD"
        for run, cost in entries
    ):
        raise DomainError("pilot_resume_cost_requires_reconciliation", 409)
    account = session.get(BudgetAccount, "campaign:" + str(root.id))
    spent = sum((cost.amount for _, cost in entries), Decimal(0))
    if (
        not account
        or account.blocked
        or account.held_usd
        or account.spent_usd != spent
        or account.limit_usd != policy(root).max_cost_usd
    ):
        raise DomainError("pilot_resume_budget_requires_reconciliation", 409)
    remaining = account.limit_usd - account.spent_usd
    steps = [step for step in plan["quote"]["steps"] if step["phase"] not in preserved]
    expected_steps = (
        ["marketing"]
        if marketing_resume
        else ["quality", "product_review", "marketing"]
        if quality_retry
        else ["product", "quality", "product_review", "marketing"]
    )
    if [step["phase"] for step in steps] != expected_steps:
        raise DomainError("pilot_resume_scope_changed", 409)
    upper = sum((Decimal(step["upper_per_job_usd"]) for step in steps), Decimal(0))
    if remaining < upper:
        raise DomainError("remaining_test_budget_insufficient", 409)
    quote = plan["quote"]
    multiplier = (
        Decimal(quote["fx_rate"])
        * (1 + Decimal(quote["fx_buffer"]))
        * (1 + Decimal(quote["billing_buffer"]))
    )
    production_binding = None
    if retry:
        from app.product_engine import engine_fingerprint
        from app.product_response import POLICY, response_contract

        failed_product = next(job for job in jobs if str(job.id) == retry["failed_job_id"])
        production_binding = digest(
            {
                "schema": response_contract(
                    "product_creator", failed_product.payload["text"]
                ).model_json_schema(),
                "policy": POLICY,
                "engine": engine_fingerprint(),
            }
        )
    return {
        "hash": digest(
            {
                "plan": workflow.brief["pilot_plan_hash"],
                "scope": scope(root),
                "jobs": [
                    {
                        "stage": stage.stage,
                        "id": str(job.id),
                        "result": job.result,
                        "snapshot": job.execution_snapshot,
                    }
                    for stage, job in rows
                ],
                "costs": [
                    {"run": str(run.id), "amount": str(cost.amount)} for run, cost in entries
                ],
                "gate": str(gate.id),
                "gate_expires_at": gate.expires_at.isoformat(),
                "limit": str(account.limit_usd),
                "spent": str(spent),
                "production_binding": production_binding,
                "quality_binding": quality_binding,
                "historical_jobs": [
                    {"id": str(job.id), "result": job.result, "snapshot": job.execution_snapshot}
                    for job in jobs
                    if job.id in historical
                ],
            }
        ),
        "spent_usd": str(spent),
        "remaining_budget_usd": str(remaining),
        "quote": {
            **quote,
            "steps": steps,
            "maximum_model_requests": len(steps),
            "reserved_upper_usd": str(upper),
            "buffered_upper_pln": str(upper * multiplier),
        },
    }


def validate_resume(session, workflow, *, approval_required=True):
    marker = workflow.brief.get("pilot_resume") or {}
    if workflow.status != "paused" or not marker or marker.get("resumed_at"):
        raise DomainError("pilot_not_awaiting_resume", 409)
    current = checkpoint(session, workflow)
    if current["hash"] != marker["checkpoint_hash"]:
        raise DomainError("pilot_resume_checkpoint_changed", 409)
    approval = session.get(Approval, uuid.UUID(marker["approval_id"]))
    if (
        not approval
        or approval.kind != "campaign_execution"
        or approval.payload.get("resume", {}).get("checkpoint_hash") != current["hash"]
        or approval.payload.get("resume", {}).get("workflow_id") != str(workflow.id)
        or approval.expires_at <= session.scalar(select(func.now()))
        or (approval_required and approval.status != "approved")
    ):
        raise DomainError("pilot_resume_approval_required", 403)
    return current


def prepare_resume(session):
    from app.pilot_campaign import KEY

    session.execute(select(func.pg_advisory_xact_lock(7349910042)))
    workflow = session.scalar(
        select(Workflow).where(Workflow.idempotency_key == KEY).with_for_update()
    )
    if workflow is None:
        raise DomainError("pilot_not_found", 404)
    if workflow.brief.get("pilot_resume") and not workflow.brief["pilot_resume"].get("resumed_at"):
        validate_resume(session, workflow, approval_required=False)
        return workflow
    product_retry = workflow.status == "failed" and workflow.error_code == "stage_failed"
    quality_retry = workflow.status == "stopped" and workflow.error_code == "pilot_quality_failed"
    marketing_resume = workflow.status == "failed" and workflow.error_code == "no_affordable_route"
    if (
        not quality_retry
        and not marketing_resume
        and (
            workflow.status != "failed"
            or (workflow.error_code != "invalid_role_input" and not product_retry)
        )
    ):
        raise DomainError("pilot_not_resumable", 409)
    root = portfolio(session, workflow.brief["research_portfolio_id"], lock=True)
    if marketing_resume:
        if workflow.brief.get("pilot_marketing_resume"):
            raise DomainError("pilot_marketing_resume_already_used", 403)
        check_scope(session, root)
        workflow.brief = {
            **workflow.brief,
            "pilot_marketing_resume": {"maximum_additional_calls": 0, "remaining_calls": 1},
        }
    if quality_retry:
        from app.quality_gate import quality_passed

        if workflow.brief.get("pilot_quality_retry"):
            raise DomainError("pilot_quality_retry_already_used", 403)
        check_scope(session, root)
        previous = session.scalar(
            select(Job)
            .join(WorkflowStage, WorkflowStage.job_id == Job.id)
            .where(WorkflowStage.workflow_id == workflow.id, WorkflowStage.stage == "quality")
        )
        if not previous or previous.status != "succeeded" or quality_passed(previous.result):
            raise DomainError("pilot_quality_not_retryable", 409)
        execution = policy(root).model_dump(mode="json")
        expected_jobs = len(workflow.brief["pilot_plan"]["quote"]["steps"]) + bool(
            workflow.brief.get("pilot_product_retry")
        )
        if execution["max_jobs"] != expected_jobs:
            raise DomainError("pilot_job_limit_changed", 409)
        execution["max_jobs"] = expected_jobs + 1
        root.state = {**root.state, "execution": execution}
        workflow.brief = {
            **workflow.brief,
            "pilot_quality_retry": {
                "previous_job_id": str(previous.id),
                "maximum_additional_calls": 1,
            },
        }
    if product_retry:
        if workflow.brief.get("pilot_product_retry"):
            raise DomainError("pilot_product_retry_already_used", 403)
        check_scope(session, root)
        failed = session.scalar(
            select(Job)
            .join(WorkflowStage, WorkflowStage.job_id == Job.id)
            .where(WorkflowStage.workflow_id == workflow.id, WorkflowStage.stage == "product")
        )
        if (
            not failed
            or failed.status != "failed"
            or failed.error_code != "product_design_scope_changed"
        ):
            raise DomainError("pilot_product_not_retryable", 409)
        execution = policy(root).model_dump(mode="json")
        original_max_jobs = len(workflow.brief["pilot_plan"]["quote"]["steps"])
        if execution["max_jobs"] != original_max_jobs:
            raise DomainError("pilot_job_limit_changed", 409)
        # A fresh owner approval must explicitly authorize the single additional job.
        # No reset of attempts, ledger entries, spending caps or the original plan.
        execution["max_jobs"] = original_max_jobs + 1
        root.state = {**root.state, "execution": execution}
        workflow.brief = {
            **workflow.brief,
            "pilot_product_retry": {"failed_job_id": str(failed.id), "maximum_additional_calls": 1},
        }
    current = checkpoint(session, workflow)
    resume = {
        "workflow_id": str(workflow.id),
        "checkpoint_hash": current["hash"],
        "preserved_stage_count": 8 if marketing_resume else 6 if quality_retry else 5,
        "production_retry": product_retry,
        "retry_stage": "marketing"
        if marketing_resume
        else "quality"
        if quality_retry
        else "product",
    }
    approval = Approval(
        id=uuid.uuid4(),
        kind="campaign_execution",
        expires_at=workflow.deadline,
        payload={
            **scope(root),
            "execution": policy(root).model_dump(mode="json"),
            "integration_test": True,
            "resume": resume,
            "private_pilot_quote": current["quote"],
            "max_cost_usd": current["quote"]["reserved_upper_usd"],
            "max_cost_pln": current["quote"]["buffered_upper_pln"],
            "remaining_budget_usd": current["remaining_budget_usd"],
            "scope": (
                (
                    "Resume at marketing; preserve eight results and existing artifact; "
                    if marketing_resume
                    else "Resume at quality; preserve six results and existing artifact; "
                    if quality_retry
                    else "Resume at product; preserve five results; "
                )
                + "no retries, publication or budget increase"
            ),
        },
    )
    session.add(approval)
    history = workflow.brief.get("pilot_resume_history", [])
    if workflow.brief.get("pilot_resume"):
        history = [*history, workflow.brief["pilot_resume"]]
    workflow.brief = {
        **workflow.brief,
        "pilot_resume_history": history,
        "pilot_resume": {
            **resume,
            "approval_id": str(approval.id),
            "previous_error": workflow.error_code,
            "prepared_at": session.scalar(select(func.now())).isoformat(),
            "spent_usd": current["spent_usd"],
            "remaining_budget_usd": current["remaining_budget_usd"],
            "quote": current["quote"],
        },
    }
    workflow.status = "paused"
    audit(
        session,
        "campaign.pilot_resume_prepared",
        workflow.id,
        actor="owner",
        details={
            "approval_id": str(approval.id),
            "checkpoint_hash": current["hash"],
            "preserved_stage_count": resume["preserved_stage_count"],
        },
    )
    session.flush()
    return workflow
