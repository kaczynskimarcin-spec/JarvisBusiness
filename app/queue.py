import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.models import AuditEvent, CostEntry, EffectReceipt, Job, Run
from app.schemas import JobCreate


class IdempotencyConflict(Exception):
    pass


def enqueue(session, request: JobCreate, key: str) -> tuple[Job, bool]:
    data = request.model_dump(mode="json")
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    job_id = session.execute(
        insert(Job)
        .values(
            id=uuid.uuid4(),
            idempotency_key=key,
            request_hash=digest,
            kind=request.kind,
            payload=data["payload"],
            max_attempts=request.max_attempts,
            timeout_seconds=request.timeout_seconds,
        )
        .on_conflict_do_nothing(index_elements=[Job.idempotency_key])
        .returning(Job.id)
    ).scalar_one_or_none()
    created = job_id is not None
    job = session.scalar(select(Job).where(Job.idempotency_key == key))
    if job.request_hash != digest:
        raise IdempotencyConflict
    if created:
        session.add(AuditEvent(job_id=job.id, event="job.created", details={"kind": job.kind}))
    return job, created


@dataclass(frozen=True)
class Claim:
    job_id: uuid.UUID
    run_id: uuid.UUID
    attempt: int
    payload: dict
    timeout_seconds: float
    idempotency_key: str


def claim_job(factory, worker_id: str, grace_seconds: int = 10) -> Claim | None:
    with factory.begin() as session:
        job = session.scalar(
            select(Job)
            .where(Job.status.in_(["queued", "retrying"]), Job.available_at <= func.now())
            .order_by(Job.available_at, Job.created_at, Job.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        now = session.scalar(select(func.now()))
        run_id = uuid.uuid4()
        job.status = "running"
        job.attempts += 1
        job.active_run_id = run_id
        job.lease_until = now + timedelta(seconds=float(job.timeout_seconds) + grace_seconds)
        job.updated_at = now
        session.add(Run(id=run_id, job_id=job.id, attempt=job.attempts, worker_id=worker_id))
        session.flush()
        session.add(AuditEvent(job_id=job.id, run_id=run_id, event="job.claimed"))
        return Claim(
            job.id,
            run_id,
            job.attempts,
            job.payload,
            float(job.timeout_seconds),
            job.idempotency_key,
        )


def _finish_failure(session, job, run, now, code, retryable):
    run.status = "timed_out" if code == "timeout" else "failed"
    run.error_code = code
    run.finished_at = now
    job.error_code = code
    retry = retryable and job.attempts < job.max_attempts
    job.status = "retrying" if retry else "failed"
    job.available_at = now + timedelta(seconds=min(2 ** (job.attempts - 1), 30))
    job.active_run_id = None
    job.lease_until = None
    job.updated_at = now
    session.add(CostEntry(run_id=run.id, amount=Decimal("0"), usage={}))
    session.add(
        AuditEvent(
            job_id=job.id,
            run_id=run.id,
            event="job.retry_scheduled" if retry else "job.failed",
            details={"error_code": code},
        )
    )


def finish_job(factory, claim: Claim, outcome: dict) -> bool:
    with factory.begin() as session:
        job = session.scalar(select(Job).where(Job.id == claim.job_id).with_for_update())
        now = session.scalar(select(func.now()))
        if (
            job is None
            or job.status != "running"
            or job.active_run_id != claim.run_id
            or job.lease_until <= now
        ):
            return False  # Fencing: expired/superseded attempts cannot commit effects.
        run = session.get(Run, claim.run_id)
        if outcome["status"] != "succeeded":
            _finish_failure(
                session, job, run, now, outcome["error_code"], outcome.get("retryable", False)
            )
            return True
        receipt = session.get(EffectReceipt, job.id)
        if receipt is None:
            receipt = EffectReceipt(job_id=job.id, run_id=run.id, result=outcome["result"])
            session.add(receipt)
        job.result = receipt.result
        job.status = "succeeded"
        job.error_code = None
        job.active_run_id = None
        job.lease_until = None
        job.updated_at = now
        run.status = "succeeded"
        run.finished_at = now
        session.add(CostEntry(run_id=run.id, amount=Decimal("0"), usage=outcome["usage"]))
        session.add(AuditEvent(job_id=job.id, run_id=run.id, event="job.succeeded"))
        return True


def recover_expired(factory) -> int:
    with factory.begin() as session:
        jobs = session.scalars(
            select(Job)
            .where(Job.status == "running", Job.lease_until < func.now())
            .order_by(Job.lease_until)
            .with_for_update(skip_locked=True)
            .limit(100)
        ).all()
        now = session.scalar(select(func.now()))
        for job in jobs:
            run = session.get(Run, job.active_run_id)
            _finish_failure(session, job, run, now, "lease_expired", True)
        return len(jobs)
