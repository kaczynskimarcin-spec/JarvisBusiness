"""Execution facts only: a heartbeat and transactional workflow handoffs."""

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.models import WorkerHeartbeat
from app.registry import audit

# These are actual input dependencies. A sequencing gate is explicitly marked as control.
DEPENDENCIES = {
    "research": [("research_extract", "result")],
    "finance": [("research", "result")],
    "manager": [("research", "result"), ("finance", "result")],
    "reviewer": [("research", "result"), ("finance", "result")],
    "product": [("research", "result"), ("manager", "result"), ("reviewer", "result")],
    "quality": [("product", "result")],
    "product_review": [("product", "result"), ("quality", "result")],
    "marketing": [("product", "result"), ("quality", "result")],
    "performance": [("marketing", "control")],
    "learning": [("performance", "result")],
    "learning_review": [("learning", "result"), ("performance", "result")],
}


def worker_heartbeat(factory, worker_id, mode, job_id=None, *, stopped=False):
    with factory.begin() as s:
        values = {
            "worker_id": worker_id,
            "mode": mode,
            "job_id": job_id,
            "state": "stopped" if stopped else "running" if job_id else "idle",
            "seen_at": func.now(),
        }
        s.execute(
            insert(WorkerHeartbeat)
            .values(**values)
            .on_conflict_do_update(index_elements=[WorkerHeartbeat.worker_id], set_=values)
        )


def stage_handoffs(session, workflow, stage, job, jobs):
    audit(
        session,
        "workflow.stage_queued",
        workflow.id,
        actor="worker",
        job_id=job.id,
        details={
            "workflow_id": str(workflow.id),
            "stage": stage,
            "agent_id": job.agent_id,
            "simulation": workflow.provider == "mock",
        },
    )
    for predecessor, kind in DEPENDENCIES.get(stage, []):
        source = jobs.get(predecessor)
        if source is None or source.status != "succeeded":
            continue
        audit(
            session,
            "agent.handoff",
            workflow.id,
            actor="worker",
            job_id=job.id,
            details={
                "workflow_id": str(workflow.id),
                "source_agent": source.agent_id,
                "target_agent": job.agent_id,
                "source_job_id": str(source.id),
                "target_job_id": str(job.id),
                "source_stage": predecessor,
                "target_stage": stage,
                "kind": kind,
                "simulation": workflow.provider == "mock",
            },
        )


def campaign_handoffs(session, campaign_id, target, source_ids):
    """Explicit host-owned data dependencies, never inferred from execution order."""
    from app.models import Job

    for source_id in dict.fromkeys(source_ids):
        source = session.get(Job, source_id)
        if source is None or source.status != "succeeded":
            continue
        audit(
            session,
            "agent.handoff",
            campaign_id,
            actor="worker",
            job_id=target.id,
            details={
                "campaign_id": campaign_id,
                "source_agent": source.agent_id,
                "target_agent": target.agent_id,
                "source_job_id": str(source.id),
                "target_job_id": str(target.id),
                "kind": "result",
                "source_stage": (source.execution_snapshot or {}).get("stage"),
                "target_stage": target.execution_snapshot.get("stage"),
                "simulation": target.execution_snapshot["route"]["provider"] == "mock",
            },
        )
