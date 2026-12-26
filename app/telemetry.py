"""Execution facts only: a heartbeat and transactional workflow handoffs."""

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.models import WorkerHeartbeat
from app.registry import audit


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
