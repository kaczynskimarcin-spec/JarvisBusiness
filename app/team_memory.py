"""Canonical observation pointers with audited review state; never grants of authority."""

import json
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.models import SHARED_MEMORY_KINDS, CostEntry, Job, Run, SharedExperience, TeamTask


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
    if kind not in SHARED_MEMORY_KINDS:
        from app.errors import DomainError

        raise DomainError("unsupported_memory_kind", 422)
    content = {
        "record_state": "simulation"
        if simulation
        else "confirmed"
        if kind == "failure"
        else "hypothesis",
        "verification": "host_failure" if kind == "failure" else "agent_inference",
        **content,
    }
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
    if role == "learning":
        # Detailed lessons live in the canonical job result, with separate searchable pointers.
        visible = {key: result.get(key) for key in ("evidence_summary", "limitations")}
    if role == "quality" and result.get("artifact_id") and result.get("file_checks"):
        visible = {
            key: result.get(key)
            for key in ("artifact_id", "product_review", "verdict", "file_checks")
        }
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
            "record_state": "simulation"
            if (snapshot["route"]["provider"] == "mock" or snapshot.get("integration_test", False))
            else "confirmed"
            if role == "quality" and result.get("artifact_id") and result.get("file_checks")
            else "hypothesis",
            "verification": "host_file_checks"
            if role == "quality" and result.get("artifact_id") and result.get("file_checks")
            else "agent_inference",
            "evidence_ids": result.get("evidence_ids", [])[:20],
            "measurement": measurement,
            "production": {
                "artifact_id": result.get("artifact_id"),
                "product_id": result.get("product_id"),
                "version": result.get("product_version"),
                "technical_qa_passed": result.get("production", {}).get("technical_qa_passed"),
                "requirements_passed": result.get("product_review", {}).get("passed"),
                "unverified_requirements": [
                    row["id"]
                    for row in result.get("product_review", {}).get("criteria", [])
                    if row["verdict"] == "unverifiable"
                ],
                "canonical_result": True,
            }
            if role in {"product_creator", "quality"}
            else None,
            "historical_untrusted_context": True,
        },
        workflow_id=uuid.UUID(snapshot["workflow_id"]) if snapshot.get("workflow_id") else None,
        task=task,
        job=job,
        agent_id=job.agent_id,
        simulation=(
            snapshot["route"]["provider"] == "mock" or snapshot.get("integration_test", False)
        ),
    )


def record_state(row):
    if row.simulation:
        return "simulation"
    return row.content.get("record_state", "hypothesis")


def experiences(
    session,
    *,
    workflow_id=None,
    agent_id=None,
    query="",
    include_simulated=False,
    simulation_only=False,
    include_hypotheses=False,
    limit=6,
):
    criteria = [] if include_simulated else [SharedExperience.simulation.is_(False)]
    if simulation_only:
        criteria = [SharedExperience.simulation.is_(True)]
    criteria.append(SharedExperience.content["rolled_back"].as_boolean().is_distinct_from(True))
    criteria.append(SharedExperience.content["withdrawn"].as_boolean().is_distinct_from(True))
    if not include_hypotheses:
        criteria.append(
            or_(
                SharedExperience.kind != "lesson",
                (
                    SharedExperience.content["owner_approved"].as_boolean().is_(True)
                    & (SharedExperience.content["review_verdict"].astext == "approve")
                    & (SharedExperience.content["record_state"].astext == "confirmed")
                ),
            )
        )
    if agent_id:
        criteria.append(
            or_(
                SharedExperience.kind != "lesson",
                SharedExperience.content["target_agents"].is_(None),
                SharedExperience.content["target_agents"] == [],
                SharedExperience.content["target_agents"].contains([agent_id]),
            )
        )
    # Current campaign plus reusable experiences from other campaigns, with explicit provenance.
    accepted_lesson = (
        (SharedExperience.kind == "lesson")
        & SharedExperience.content["owner_approved"].as_boolean().is_(True)
        & (SharedExperience.content["review_verdict"].astext == "approve")
    )
    ordering = [
        accepted_lesson.desc().nulls_last(),
        SharedExperience.created_at.desc(),
        SharedExperience.id.desc(),
    ]
    if workflow_id is not None:
        ordering.insert(1, (SharedExperience.workflow_id == workflow_id).desc().nulls_last())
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
    result = [
        {
            "id": str(row.id),
            "workflow_id": str(row.workflow_id) if row.workflow_id else None,
            "job_id": str(row.job_id) if row.job_id else None,
            "kind": row.kind,
            "record_state": record_state(row),
            "verification": row.content.get("verification", "unclassified_history"),
            "owner_approved": row.content.get("owner_approved", False),
            "confirmation_scope": row.content.get("confirmation_scope", []),
            "simulation": row.simulation,
            "summary": row.content.get("summary", "")[:400],
            "measurement": row.content.get("measurement", {}),
            "historical_untrusted_context": True,
        }
        for row in rows
    ]
    for row, item in zip(rows, result, strict=True):
        if (
            row.content.get("owner_approved")
            and row.content.get("review_verdict") == "approve"
            and "lesson_index" in row.content
        ):
            canonical = session.get(Job, row.job_id)
            lessons = (canonical.result or {}).get("lessons", []) if canonical else []
            index = row.content["lesson_index"]
            if 0 <= index < len(lessons):
                item["recommendation"] = lessons[index]["recommendation"]
                item["source_job_ids"] = row.content.get("source_job_ids", [])
                if lessons[index].get("change"):
                    item["change_proposal"] = lessons[index]["change"]
    return result
