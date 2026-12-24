"""Bounded dependent feedback using the existing shared memory, jobs and approvals."""

import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate
from app.capabilities import fingerprint
from app.errors import DomainError
from app.models import Artifact, CostEntry, Job, Run, SharedExperience, Workflow
from app.registry import audit
from app.team_memory import remember


def attribution(session, offer):
    artifact = session.get(Artifact, offer.artifact_id)
    workflow = (
        session.get(Workflow, artifact.workflow_id) if artifact and artifact.workflow_id else None
    )
    criteria = (
        [Job.execution_snapshot["workflow_id"].astext == str(workflow.id)]
        if workflow
        else [Job.id == artifact.job_id]
        if artifact
        else []
    )
    jobs = (
        session.scalars(
            select(Job).where(*criteria).order_by(Job.created_at, Job.id).limit(81)
        ).all()
        if criteria
        else []
    )
    commerce_ids = [uuid.UUID(value) for value in offer.coordination.get("jobs", {}).values()]
    truncated = len(jobs) > 80
    commerce_jobs = list(session.scalars(select(Job).where(Job.id.in_(commerce_ids))))
    jobs = list({job.id: job for job in jobs[:80] + commerce_jobs}.values())
    trace = [
        {
            "job_id": str(job.id),
            "agent_id": job.agent_id,
            "status": job.status,
            "prompt_id": job.execution_snapshot.get("prompt_id"),
            "instruction_hash": job.execution_snapshot.get("instruction_hash"),
            "model": job.execution_snapshot.get("route", {}).get("model"),
            "provider": job.execution_snapshot.get("route", {}).get("provider"),
            "routing": job.execution_snapshot.get("route", {}).get("decision"),
            "tools": job.execution_snapshot.get("capabilities", {}).get("selected_tools", []),
            "change_versions": job.execution_snapshot.get("change_versions", {}),
            "recommendation": (job.result or {}).get("recommendation"),
            "quality_verdict": (job.result or {}).get("verdict"),
        }
        for job in jobs
    ]
    costs = session.execute(
        select(CostEntry.amount, CostEntry.state)
        .join(Run, Run.id == CostEntry.run_id)
        .where(Run.job_id.in_([job.id for job in jobs]))
    ).all()
    from decimal import Decimal

    runs = session.scalars(select(Run).where(Run.job_id.in_([job.id for job in jobs]))).all()

    return {
        "offer_id": str(offer.id),
        "artifact_id": str(offer.artifact_id),
        "workflow_id": str(workflow.id) if workflow else None,
        "campaign_id": workflow.brief.get("research_portfolio_id") if workflow else None,
        "product_lineage": artifact.manifest.get("lineage", {}) if artifact else {},
        "technical_quality": artifact.qa if artifact else {},
        "engine": (artifact.manifest.get("production") or {})
        .get("receipt", {})
        .get("engine_version")
        if artifact
        else None,
        "strategy": workflow.brief.get("research_hypothesis", {}) if workflow else {},
        "strategy_version": workflow.brief.get("strategy_version") if workflow else None,
        "workflow_change_versions": workflow.brief.get("change_versions", {}) if workflow else {},
        "economics": workflow.brief.get("research_economics", {}) if workflow else {},
        "decisions": trace,
        "trace_truncated": truncated,
        "execution_cost_usd": {
            "known": str(
                sum(
                    (
                        amount
                        for amount, state in costs
                        if amount is not None and state in {"known", "reconciled"}
                    ),
                    Decimal(0),
                )
            ),
            "uncertain_entries": sum(
                amount is None or state not in {"known", "reconciled"} for amount, state in costs
            )
            + max(0, len(runs) - len(costs)),
            "unmeasured_jobs": len({job.id for job in jobs} - {run.job_id for run in runs}),
            "scope": (
                "Referenced jobs, not campaign total; separate from "
                "native-currency reported sales costs"
            ),
        },
        "causal_uplift": False,
    }


def start(session, offer, request, settings):
    from app.campaign_policy import for_offer
    from app.commerce_results import sales_metrics

    report = sales_metrics(session, offer_id=offer.id)
    if report["truncated"] or len(report["groups"]) != 1:
        raise DomainError("complete_single_currency_commerce_results_required")
    group = report["groups"][0]
    if len(group["source_ids"]) > 80:
        raise DomainError("commerce_feedback_source_limit")
    payload = {
        "metrics": group["metrics"],
        "commerce_context": {
            "offer_id": str(offer.id),
            "currency": group["currency"],
            "source_ids": group["source_ids"],
            "attribution": attribution(session, offer),
            "limitations": report["limitations"],
            "verification": "owner_attested_not_platform_verified",
        },
    }
    digest = fingerprint({"context": payload, "request": request.model_dump(mode="json")})
    key = f"commerce:feedback:{digest}"
    existing = session.scalar(select(SharedExperience).where(SharedExperience.event_key == key))
    if existing:
        return view(existing)
    now = session.scalar(select(func.now()))
    remember(
        session,
        key,
        "commerce_feedback",
        {
            "summary": "Dependent Commerce → Performance → Learning → independent review",
            "phase": "performance",
            "input": payload,
            "jobs": {},
            "request": request.model_dump(mode="json"),
            "campaign_id": for_offer(session, offer),
            "deadline": (now + timedelta(hours=24)).isoformat(),
            "maximum_jobs": 3,
            "record_state": "simulation" if request.provider == "mock" else "hypothesis",
        },
        simulation=request.provider == "mock",
    )
    row = session.scalar(
        select(SharedExperience).where(SharedExperience.event_key == key).with_for_update()
    )
    job = submit(session, row, "performance", payload, settings)
    row.content = {**row.content, "jobs": {"performance": str(job.id)}}
    return view(row)


def submit(session, row, role, payload, settings):
    from app.execution import enqueue_agent

    request = row.content["request"]
    job, _ = enqueue_agent(
        session,
        AgentJobCreate(
            agent_id=role,
            text=json.dumps(payload),
            provider=request["provider"],
            max_cost_usd=request["max_cost_usd_per_job"],
            max_attempts=1,
            complexity=1 if role == "performance" else 3,
            max_output_tokens=4096,
            stage=f"commerce-feedback:{row.id}:{role}",
        ),
        f"commerce-feedback:{row.id}:{role}",
        settings,
        campaign_id=row.content.get("campaign_id"),
    )
    return job


def learning_sources(session, stage):
    if not stage or not stage.startswith("commerce-feedback:") or not stage.endswith(":learning"):
        return []
    try:
        row = session.get(SharedExperience, uuid.UUID(stage.split(":")[1]))
    except ValueError:
        return []
    if not row or row.kind != "commerce_feedback" or row.content["phase"] != "performance":
        return []
    ids = {
        item["job_id"]
        for item in row.content["input"]["commerce_context"]["attribution"]["decisions"]
    }
    ids.add(row.content["jobs"]["performance"])
    return [
        {
            "id": str(job.id),
            "agent_id": job.agent_id,
            "error_code": job.error_code,
            "result_excerpt": json.dumps(job.result or {})[:160],
        }
        for job in session.scalars(
            select(Job)
            .where(Job.id.in_([uuid.UUID(value) for value in ids]), Job.status == "succeeded")
            .order_by(Job.created_at)
            .limit(80)
        )
    ]


def advance(session, row, settings):
    from app.campaign_policy import paused

    state = row.content
    if paused(session, state.get("campaign_id")):
        return
    if datetime.fromisoformat(state["deadline"]) <= session.scalar(select(func.now())):
        row.content = {**state, "phase": "expired"}
        return
    role = {"performance": "performance", "learning": "learning", "review": "independent-reviewer"}[
        state["phase"]
    ]
    job = session.get(Job, uuid.UUID(state["jobs"][role]))
    if not job or job.status == "failed":
        row.content = {**state, "phase": "blocked", "reason": "feedback_job_failed_or_missing"}
        return
    if job.status != "succeeded":
        return
    if role == "performance":
        context = {**state["input"], "observed_performance": job.result}
        next_role, phase = "learning", "learning"
    elif role == "learning":
        performance = session.get(Job, uuid.UUID(state["jobs"]["performance"]))
        context = {
            "scope": (
                "Independently challenge Learning conclusions and every "
                "proposed change; do not activate anything"
            ),
            "commerce_context": state["input"]["commerce_context"],
            "observed_performance": performance.result,
            "learning": job.result,
        }
        next_role, phase = "independent-reviewer", "review"
    else:
        from app.learning_memory import record_review

        record_review(session, uuid.UUID(state["jobs"]["learning"]), job)
        verdict = (
            "approve"
            if job.result.get("recommendation") == "proceed" and not job.result.get("blockers")
            else "reject"
        )
        row.content = {
            **state,
            "phase": "reviewed",
            "review_verdict": verdict,
            "owner_action_required": True,
            "causal_uplift": False,
        }
        audit(
            session,
            "commerce.feedback_reviewed",
            row.id,
            actor="worker",
            details={"verdict": verdict},
        )
        return
    next_job = submit(session, row, next_role, context, settings)
    row.content = {**state, "phase": phase, "jobs": {**state["jobs"], next_role: str(next_job.id)}}


def view(row):
    return {
        "feedback_id": str(row.id),
        "phase": row.content["phase"],
        "jobs": row.content["jobs"],
        "simulation": row.simulation,
        "review_verdict": row.content.get("review_verdict", "pending"),
        "owner_action_required": True,
    }


def advance_feedback(factory, settings):
    with factory.begin() as session:
        rows = session.scalars(
            select(SharedExperience)
            .where(
                SharedExperience.kind == "commerce_feedback",
                SharedExperience.content["phase"].astext.in_(["performance", "learning", "review"]),
            )
            .order_by(SharedExperience.created_at)
            .with_for_update(skip_locked=True)
            .limit(10)
        ).all()
        for row in rows:
            try:
                with session.begin_nested():
                    advance(session, row, settings)
                    session.flush()
            except Exception as exc:
                from app.controller_runtime import failure_code

                row.content = {**row.content, "phase": "blocked", "reason": failure_code(exc)}
                audit(
                    session,
                    "commerce.feedback_blocked",
                    row.id,
                    actor="worker",
                    details={"code": failure_code(exc), "error_type": type(exc).__name__},
                )
