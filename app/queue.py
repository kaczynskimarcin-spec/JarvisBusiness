import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import String, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.models import AuditEvent, CostEntry, EffectReceipt, Job, ResearchPortfolio, Run, Workflow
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
    kind: str = "mock.echo"
    snapshot: dict | None = None


def claim_job(
    factory,
    worker_id: str,
    grace_seconds: int = 10,
    settings=None,
    only_job_id=None,
    include_paid=True,
) -> Claim | None:
    with factory.begin() as session:
        job = session.scalar(
            select(Job)
            .where(Job.status.in_(["queued", "retrying"]), Job.available_at <= func.now())
            .where(Job.cancel_requested.is_(False))
            .where(
                ~exists(
                    select(ResearchPortfolio.id).where(
                        ResearchPortfolio.id.cast(String)
                        == Job.execution_snapshot["campaign"]["id"].astext,
                        ResearchPortfolio.status == "paused",
                    )
                )
            )
            .where(
                or_(
                    Job.execution_snapshot.is_(None),
                    Job.execution_snapshot["route"]["provider"].astext != "openai",
                )
                if not include_paid
                else True
            )
            .where(Job.id == only_job_id if only_job_id is not None else True)
            .where(
                or_(
                    Job.execution_snapshot.is_(None),
                    Job.execution_snapshot["workflow_id"].astext.is_(None),
                    exists(
                        select(Workflow.id).where(
                            Workflow.id.cast(String)
                            == Job.execution_snapshot["workflow_id"].astext,
                            Workflow.status == "running",
                        )
                    ),
                )
            )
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
        run = Run(id=run_id, job_id=job.id, attempt=job.attempts, worker_id=worker_id)
        session.add(run)
        session.flush()
        if job.kind == "agent.execute":
            from app.config import get_settings
            from app.errors import DomainError
            from app.execution import prepare_run

            try:
                with session.begin_nested():
                    prepare_run(session, job, run, settings or get_settings())
                    session.flush()
            except DomainError as exc:
                _finish_failure(session, job, run, now, exc.code, False)
                return None
            except Exception as exc:
                _finish_failure(session, job, run, now, "claim_preparation_failed", False)
                session.add(
                    AuditEvent(
                        job_id=job.id,
                        run_id=run.id,
                        event="job.claim_preparation_failed",
                        details={"error_type": type(exc).__name__},
                    )
                )
                return None
        session.add(AuditEvent(job_id=job.id, run_id=run_id, event="job.claimed"))
        return Claim(
            job.id,
            run_id,
            job.attempts,
            job.payload,
            float(job.timeout_seconds),
            job.idempotency_key,
            job.kind,
            job.execution_snapshot,
        )


def _finish_failure(session, job, run, now, code, retryable, retry_after=0):
    run.status = "timed_out" if code == "timeout" else "failed"
    run.error_code = code
    run.finished_at = now
    job.error_code = code
    retry = retryable and job.attempts < job.max_attempts
    job.status = "retrying" if retry else "failed"
    job.available_at = now + timedelta(seconds=max(min(2 ** (job.attempts - 1), 30), retry_after))
    job.active_run_id = None
    job.lease_until = None
    job.updated_at = now
    # Agent costs are recorded by settle_run; a denied admission has no reservation/cost.
    if job.kind != "agent.execute":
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
        if job.kind == "agent.execute":
            from app.execution import settle_run

            settle_run(session, job, run, outcome)
            campaign = (job.execution_snapshot or {}).get("campaign")
            if campaign and datetime.fromisoformat(campaign["deadline"]) <= now:
                outcome.update(status="failed", error_code="campaign_deadline", retryable=False)
            if job.cancel_requested:
                outcome.update(status="failed", error_code="owner_stopped", retryable=False)
            if outcome["status"] == "succeeded":
                from app.agent_results import persist_result
                from app.errors import DomainError

                try:
                    # Billing is durable in the outer transaction. Business effects are
                    # all-or-nothing, including flush/constraint errors at savepoint exit.
                    with session.begin_nested():
                        persist_result(session, job, outcome)
                        session.flush()
                    run.result = outcome["result"]
                except DomainError as exc:
                    outcome.update(status="failed", error_code=exc.code, retryable=False)
                    run.result = None
                    evidence = getattr(exc, "evidence_diagnostics", None)
                    if evidence:
                        run.usage = {**run.usage, "evidence_validation": evidence}
                    session.add(
                        AuditEvent(
                            job_id=job.id,
                            run_id=run.id,
                            event="job.effects_rolled_back",
                            details={
                                "code": exc.code,
                                **({"evidence_validation": evidence} if evidence else {}),
                            },
                        )
                    )
                except Exception as exc:
                    outcome.update(
                        status="failed", error_code="result_persistence_failed", retryable=False
                    )
                    run.result = None
                    session.add(
                        AuditEvent(
                            job_id=job.id,
                            run_id=run.id,
                            event="job.effects_rolled_back",
                            details={
                                "code": "result_persistence_failed",
                                "error_type": type(exc).__name__,
                            },
                        )
                    )
        if outcome["status"] != "succeeded":
            _finish_failure(
                session,
                job,
                run,
                now,
                outcome["error_code"],
                outcome.get("retryable", False),
                outcome.get("retry_after_seconds", 0),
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
        if job.kind != "agent.execute":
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
            try:
                with session.begin_nested():
                    run = session.get(Run, job.active_run_id)
                    outcome = {"status": "failed", "error_code": "lease_expired", "retryable": True}
                    if job.kind == "agent.execute":
                        from app.execution import settle_run

                        settle_run(session, job, run, outcome)
                    _finish_failure(
                        session, job, run, now, outcome["error_code"], outcome["retryable"]
                    )
                    session.flush()
            except Exception as exc:
                from app.models import BudgetReservation

                # Quarantine malformed attempts without releasing any uncertain hold.
                run = session.get(Run, job.active_run_id)
                if run:
                    reservation = session.get(BudgetReservation, run.id)
                    if reservation and reservation.status != "settled":
                        reservation.status = "uncertain"
                        if not session.scalar(select(CostEntry).where(CostEntry.run_id == run.id)):
                            session.add(
                                CostEntry(
                                    run_id=run.id,
                                    amount=None,
                                    currency="USD",
                                    usage={},
                                    state="uncertain",
                                )
                            )
                    _finish_failure(session, job, run, now, "recovery_controller_failed", False)
                else:
                    job.status, job.error_code = "failed", "recovery_run_missing"
                    job.active_run_id, job.lease_until = None, None
                    job.updated_at = now
                session.add(
                    AuditEvent(
                        job_id=job.id,
                        event="job.recovery_failed",
                        details={"error_type": type(exc).__name__},
                    )
                )
        return len(jobs)
