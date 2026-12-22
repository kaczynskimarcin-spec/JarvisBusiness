"""Append-only shared observations, never grants of authority or sales verification."""

import json
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.models import CostEntry, Run, SharedExperience, TeamTask


def remember(
    session,
    event_key,
    kind,
    content,
    *,
    workflow_id=None,
    task=None,
    job=None,
    agent_id=None,
    simulation=False,
):
    session.execute(
        insert(SharedExperience)
        .values(
            id=uuid.uuid4(),
            event_key=event_key,
            kind=kind,
            content=content,
            workflow_id=workflow_id,
            task_id=task.id if task else None,
            job_id=job.id if job else None,
            agent_id=agent_id,
            simulation=simulation,
        )
        .on_conflict_do_nothing(index_elements=[SharedExperience.event_key])
    )


def execution_measurement(session, job):
    run = session.scalar(
        select(Run).where(Run.job_id == job.id).order_by(Run.attempt.desc()).limit(1)
    )
    cost = session.scalar(select(CostEntry).where(CostEntry.run_id == run.id)) if run else None
    return {
        "run_id": str(run.id) if run else None,
        "model": run.model if run else job.execution_snapshot["route"]["model"],
        "usage": run.usage if run else {},
        "cost_usd": str(cost.amount) if cost and cost.amount is not None else None,
        "cost_state": cost.state if cost else "not_recorded",
        "error_code": job.error_code if job.status == "failed" else None,
        "started_at": run.started_at.isoformat() if run else None,
        "elapsed_seconds": float(
            (
                (run.finished_at or session.scalar(select(func.now()))) - run.started_at
            ).total_seconds()
        )
        if run
        else None,
    }


def result_fact(session, job, result):
    snapshot = job.execution_snapshot
    if snapshot.get("evaluation"):
        return
    role = snapshot["role"]
    kind = {
        "manager": "decision",
        "independent_reviewer": "decision",
        "learning": "lesson",
        "performance": "outcome",
    }.get(role, "experience")
    if snapshot.get("team_phase") in {"planning", "supervision"}:
        kind = "plan"
    visible = {key: value for key, value in result.items() if key != "collaboration"}
    measurement = execution_measurement(session, job)
    task = (
        session.get(TeamTask, uuid.UUID(snapshot["team_task_id"]))
        if snapshot.get("team_task_id")
        else None
    )
    remember(
        session,
        f"job:{job.id}:result",
        kind,
        {
            "summary": json.dumps(visible, ensure_ascii=False)[:2400],
            "canonical_memory_job_id": str(job.id),
            "prompt_id": snapshot["prompt_id"],
            "instruction_hash": snapshot["instruction_hash"],
            "role": role,
            "evidence_ids": result.get("evidence_ids", [])[:20],
            "measurement": measurement,
            "historical_untrusted_context": True,
        },
        workflow_id=uuid.UUID(snapshot["workflow_id"]) if snapshot.get("workflow_id") else None,
        task=task,
        job=job,
        agent_id=job.agent_id,
        simulation=snapshot["route"]["provider"] == "mock",
    )


def experiences(session, *, workflow_id=None, query="", include_simulated=False, limit=6):
    criteria = [] if include_simulated else [SharedExperience.simulation.is_(False)]
    # Current campaign plus reusable experiences from other campaigns, with explicit provenance.
    ordering = [SharedExperience.created_at.desc(), SharedExperience.id.desc()]
    if workflow_id is not None:
        ordering.insert(0, (SharedExperience.workflow_id == workflow_id).desc().nulls_last())
    statement = select(SharedExperience).where(*criteria).order_by(*ordering).limit(limit)
    rows = []
    if query.strip():
        search = func.to_tsvector("simple", SharedExperience.content["summary"].astext).op("@@")(
            func.plainto_tsquery("simple", query[:200])
        )
        rows = session.scalars(
            statement.where(
                or_(search, SharedExperience.workflow_id == workflow_id) if workflow_id else search
            )
        ).all()
    if not rows:
        rows = session.scalars(statement).all()
    return [
        {
            "id": str(row.id),
            "workflow_id": str(row.workflow_id) if row.workflow_id else None,
            "job_id": str(row.job_id) if row.job_id else None,
            "kind": row.kind,
            "simulation": row.simulation,
            "summary": row.content.get("summary", "")[:400],
            "measurement": row.content.get("measurement", {}),
            "historical_untrusted_context": True,
        }
        for row in rows
    ]
