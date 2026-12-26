"""Execution facts only: a heartbeat and transactional workflow handoffs."""

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.models import WorkerHeartbeat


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
