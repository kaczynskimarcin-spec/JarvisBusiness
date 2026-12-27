"""Read-only operational projections. No providers, model calls or secret settings."""

import uuid
from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import func, select

from app.campaign import load_campaign, review_sources
from app.errors import DomainError
from app.models import (
    Agent,
    Approval,
    Artifact,
    AuditEvent,
    BudgetAccount,
    CostEntry,
    Job,
    ModelRoute,
    PromptVersion,
    Run,
    SourceObservation,
    TeamTask,
    WorkerHeartbeat,
    Workflow,
    WorkflowStage,
)
from app.process import PROCESS, expected_steps

ACTIVE = ("running", "queued", "retrying", "waiting_approval", "paused")


def job_view(job):
    snapshot = job.execution_snapshot or {}
    return {
        "id": job.id,
        "agent_id": job.agent_id,
        "status": job.status,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "stage": snapshot.get("stage"),
        "workflow_id": snapshot.get("workflow_id"),
        "model": snapshot.get("route", {}).get("model"),
        "provider": snapshot.get("route", {}).get("provider", "mock"),
        "result": job.result,
        "error_code": job.error_code,
        "cancel_requested": job.cancel_requested,
    }


def usage_by_agent(session):
    rows = session.execute(
        select(
            Run.agent_id,
            Run.provider,
            func.count(CostEntry.run_id),
            func.sum(CostEntry.amount),
            func.sum(CostEntry.usage["input_tokens"].as_integer()),
            func.sum(CostEntry.usage["output_tokens"].as_integer()),
            func.count().filter(CostEntry.state == "uncertain"),
        )
        .join(CostEntry, CostEntry.run_id == Run.id)
        .group_by(Run.agent_id, Run.provider)
    )
    grouped = {}
    for agent_id, provider, count, amount, incoming, outgoing, uncertain in rows:
        grouped.setdefault(agent_id, {})[provider] = {
            "runs": count,
            "cost_usd": str(amount or Decimal(0)),
            "input_tokens": incoming or 0,
            "output_tokens": outgoing or 0,
            "uncertain_runs": uncertain,
        }
    return grouped


def campaign_progress(session):
    campaign, candidates = load_campaign()
    sources = session.scalars(
        select(SourceObservation).where(
            SourceObservation.niche.in_([c["niche"] for c in candidates]),
            SourceObservation.evidence_type == "public_discussion",
        )
    ).all()
    # One observation per niche/URL for coverage, even after repeated imports.
    unique = {
        (s.niche, s.url): {
            "id": str(s.id),
            "niche": s.niche,
            "url": s.url,
            "title": s.title,
            "evidence_type": s.evidence_type,
        }
        for s in sources
    }
    eligible, _ = review_sources(candidates, list(unique.values()))
    jobs = session.scalars(
        select(Job)
        .where(
            Job.execution_snapshot["stage"].as_string().startswith(campaign["id"] + ":"),
            Job.execution_snapshot["route"]["provider"].as_string() == "openai",
            Job.idempotency_key.startswith("campaign:"),
        )
        .order_by(Job.created_at.desc(), Job.id.desc())
    ).all()
    if jobs:
        prefix = jobs[0].idempotency_key.rsplit(":", 2)[0] + ":"
        jobs = [j for j in jobs if j.idempotency_key.startswith(prefix)]
    succeeded = [j for j in jobs if j.status == "succeeded"]
    screened = sum(10 for j in succeeded if ":screen:" in j.execution_snapshot["stage"])
    deep = sum(1 for j in succeeded if ":deep:" in j.execution_snapshot["stage"])
    products = session.scalar(
        select(func.count())
        .select_from(Artifact)
        .join(Job)
        .where(
            Job.execution_snapshot["stage"].as_string().startswith(campaign["id"] + ":"),
            Artifact.manifest["simulation"].as_boolean().is_(False),
            Artifact.qa["passed"].as_boolean().is_(True),
        )
    )
    return {
        "id": campaign["id"],
        "seed_hypotheses": len(candidates),
        "evidence_coverage": len({s["niche"] for s in eligible}),
        "screened": min(screened, 100),
        "analyzed": min(deep, 10),
        "products": products,
        "targets": [100, 10, 3],
        "scope": campaign["scope"],
        "status": "not_started" if not jobs else "started",
        "simulation": False,
    }


def snapshot(session, settings, workflow_id=None):
    now = session.scalar(select(func.now()))
    usage = usage_by_agent(session)
    counts = {}
    for agent_id, status, count in session.execute(
        select(Job.agent_id, Job.status, func.count()).group_by(Job.agent_id, Job.status)
    ):
        counts.setdefault(agent_id, {})[status] = count
    ranked = (
        select(
            Job.id.label("job_id"),
            func.row_number()
            .over(partition_by=Job.agent_id, order_by=[Job.created_at.desc(), Job.id.desc()])
            .label("position"),
        )
        .where(Job.agent_id.is_not(None))
        .subquery()
    )
    latest = {
        j.agent_id: j
        for j in session.scalars(
            select(Job).join(ranked, ranked.c.job_id == Job.id).where(ranked.c.position == 1)
        )
    }
    active_jobs = session.scalars(
        select(Job)
        .where(Job.agent_id.is_not(None), Job.status.in_(ACTIVE))
        .order_by(Job.created_at.desc())
        .limit(1000)
    ).all()
    workflow_states = {
        str(wid): state for wid, state in session.execute(select(Workflow.id, Workflow.status))
    }
    # Match the queue's workflow eligibility. History stays in latest_job/counts.
    active_jobs = [
        j
        for j in active_jobs
        if not (j.execution_snapshot or {}).get("workflow_id")
        or workflow_states.get(str(j.execution_snapshot["workflow_id"]))
        in {"running", "paused", "waiting_approval"}
    ]
    from app.routing_baseline import enforce_routing_model

    routes = []
    for route in session.scalars(
        select(ModelRoute)
        .where(ModelRoute.enabled.is_(True))
        .order_by(ModelRoute.complexity.desc(), ModelRoute.priority, ModelRoute.id)
    ):
        if route.provider != "mock" and route.price_valid_until <= now:
            continue
        try:
            enforce_routing_model({"provider": route.provider, "model": route.model})
        except DomainError:
            continue
        routes.append(route)
    paused = {
        str(wid) for wid in session.scalars(select(Workflow.id).where(Workflow.status == "paused"))
    }
    agents = []
    for agent in session.scalars(select(Agent).order_by(Agent.id)):
        current = [j for j in active_jobs if j.agent_id == agent.id]
        current.sort(key=lambda j: ACTIVE.index(j.status))
        job = current[0] if current else latest.get(agent.id)
        status = (
            current[0].status
            if current
            else (
                "disabled"
                if not agent.enabled
                else "stopped"
                if job and job.error_code in {"owner_stopped", "workflow_stopped"}
                else "idle"
            )
        )
        if (
            current
            and current[0].status != "running"
            and str((current[0].execution_snapshot or {}).get("workflow_id")) in paused
        ):
            status = "paused"
        if (
            current
            and current[0].status != "running"
            and workflow_states.get(str((current[0].execution_snapshot or {}).get("workflow_id")))
            == "waiting_approval"
        ):
            status = "waiting_approval"
        actual_provider = (
            (job.execution_snapshot or {}).get("route", {}).get("provider") if current else None
        )
        provider = actual_provider or ("openai" if settings.mode == "LIVE" else "mock")
        route = next((r for r in routes if r.role == agent.role and r.provider == provider), None)
        planned = next((r for r in routes if r.role == agent.role and r.provider == "openai"), None)
        prompt = (
            session.get(PromptVersion, agent.active_prompt_id) if agent.active_prompt_id else None
        )
        agents.append(
            {
                "id": agent.id,
                "name": agent.name,
                "role": agent.role,
                "status": status,
                "enabled": agent.enabled,
                "model": (job.execution_snapshot or {}).get("route", {}).get("model")
                if current
                else route.model
                if route
                else None,
                "provider": provider,
                "planned_model": planned.model if planned else None,
                "prompt_version": prompt.version if prompt else None,
                "counts": counts.get(agent.id, {}),
                "usage": usage.get(agent.id, {}),
                "current_job": job_view(current[0]) if current else None,
                "active_jobs": [job_view(j) for j in current[:20]],
                "active_job_count": len(current),
                "latest_job": job_view(latest[agent.id]) if agent.id in latest else None,
            }
        )
    workers = session.scalars(
        select(WorkerHeartbeat).order_by(WorkerHeartbeat.seen_at.desc()).limit(20)
    ).all()
    live_workers = [
        w for w in workers if w.state != "stopped" and w.seen_at > now - timedelta(seconds=30)
    ]
    workflows = session.scalars(
        select(Workflow)
        .where(Workflow.brief["dashboard_deleted_at"].astext.is_(None))
        .order_by(Workflow.created_at.desc())
        .limit(50)
    ).all()
    selected = session.get(Workflow, workflow_id) if workflow_id else next(iter(workflows), None)
    if workflow_id and selected is None:
        raise DomainError("workflow_not_found", 404)
    stages = (
        session.execute(
            select(WorkflowStage, Job).join(Job).where(WorkflowStage.workflow_id == selected.id)
        ).all()
        if selected
        else []
    )
    decisions = {
        name: next((job for stage, job in stages if stage.stage == name), None)
        for name in ("manager", "reviewer")
    }
    team_tasks = []
    if selected and selected.brief.get("orchestration") in {"adaptive", PROCESS}:
        team_tasks = session.scalars(
            select(TeamTask)
            .where(TeamTask.workflow_id == selected.id)
            .order_by(TeamTask.created_at, TeamTask.id)
        ).all()
        for task in team_tasks:
            if task.phase == "initial_assessment" and task.job_id:
                role = session.get(Agent, task.agent_id).role
                if role in {"manager", "independent_reviewer"}:
                    decisions["manager" if role == "manager" else "reviewer"] = session.get(
                        Job, task.job_id
                    )
    events = session.scalars(
        select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(120)
    ).all()
    event_jobs = {
        j.id: j
        for j in session.scalars(
            select(Job).where(Job.id.in_([e.job_id for e in events if e.job_id]))
        )
    }
    account = session.get(BudgetAccount, "system")
    pending = session.scalar(
        select(func.count())
        .select_from(Approval)
        .where(Approval.status == "pending", Approval.expires_at > now)
    )
    durations = session.scalar(
        select(func.avg(func.extract("epoch", Run.finished_at - Run.started_at))).where(
            Run.finished_at.is_not(None)
        )
    )
    return {
        "observed_at": now,
        "mode": settings.mode,
        "paid_calls_enabled": settings.paid_calls_enabled,
        "agents": agents,
        "campaign": campaign_progress(session),
        "infrastructure": {
            "api": "online",
            "database": "online",
            "worker": "online" if live_workers else "offline" if workers else "unknown",
            "worker_count": len(live_workers),
            "last_heartbeat": workers[0].seen_at if workers else None,
            "n8n": "not_monitored",
        },
        "metrics": {
            "jobs": sum(sum(c.values()) for c in counts.values()),
            "running": sum(c.get("running", 0) for c in counts.values()),
            "queued": sum(c.get("queued", 0) + c.get("retrying", 0) for c in counts.values()),
            "succeeded": sum(c.get("succeeded", 0) for c in counts.values()),
            "failed": sum(c.get("failed", 0) for c in counts.values()),
            "pending_approvals": pending,
            "average_duration_seconds": float(durations) if durations is not None else None,
            "spent_usd": str(account.spent_usd) if account else "0",
            "held_usd": str(account.held_usd) if account else "0",
            "limit_usd": str(account.limit_usd) if account else "0",
        },
        "workflows": [
            {"id": w.id, "title": w.brief["title"], "status": w.status, "provider": w.provider}
            for w in workflows
        ],
        "selected_workflow": {
            "id": selected.id,
            "title": selected.brief["title"],
            "status": selected.status,
            "provider": selected.provider,
            "completed_stages": sum(j.status == "succeeded" for _, j in stages),
            "total_stages": expected_steps(selected, team_tasks)
            if selected.brief.get("orchestration") == PROCESS
            else len(team_tasks)
            if selected.brief.get("orchestration") == "adaptive"
            else len(selected.brief["pilot_plan"]["quote"]["steps"])
            if selected.brief.get("pilot_profile")
            else 3
            if selected.brief.get("purpose") == "strategy"
            else 5
            if selected.brief.get("purpose") == "research"
            else 11,
        }
        if selected
        else None,
        "decisions": {name: job_view(job) if job else None for name, job in decisions.items()},
        "independent_first_inputs_equal": decisions["manager"].payload
        == decisions["reviewer"].payload
        if all(decisions.values())
        else None,
        "events": [
            {
                "id": e.id,
                "event": e.event,
                "at": e.created_at,
                "job_id": e.job_id,
                "resource_id": e.resource_id,
                "actor": e.actor,
                "details": e.details,
                "agent_id": event_jobs[e.job_id].agent_id if e.job_id in event_jobs else None,
                "provider": (event_jobs[e.job_id].execution_snapshot or {})
                .get("route", {})
                .get("provider")
                if e.job_id in event_jobs
                else None,
            }
            for e in events
        ],
    }


def router(factory, settings):
    api = APIRouter()

    @api.get("/command-center")
    def command_center(workflow_id: uuid.UUID | None = None):
        with factory() as session:
            return snapshot(session, settings, workflow_id)

    @api.get("/command-center/agents/{agent_id}")
    def detail(agent_id: str):
        with factory() as session:
            agent = session.get(Agent, agent_id)
            if agent is None:
                raise DomainError("agent_not_found", 404)
            prompts = session.scalars(
                select(PromptVersion)
                .where(PromptVersion.agent_id == agent_id)
                .order_by(PromptVersion.version.desc())
                .limit(20)
            ).all()
            jobs = session.scalars(
                select(Job)
                .where(Job.agent_id == agent_id)
                .order_by(Job.created_at.desc(), Job.id.desc())
                .limit(30)
            ).all()
            runs = session.execute(
                select(Run, CostEntry)
                .outerjoin(CostEntry)
                .where(Run.agent_id == agent_id)
                .order_by(Run.started_at.desc())
                .limit(30)
            ).all()
            return {
                "id": agent.id,
                "permissions": agent.permissions,
                "tools": agent.allowed_tools,
                "active_prompt_id": agent.active_prompt_id,
                "prompts": [
                    {
                        "id": p.id,
                        "version": p.version,
                        "content": p.content,
                        "change_note": p.change_note,
                        "created_at": p.created_at,
                    }
                    for p in prompts
                ],
                "jobs": [job_view(j) for j in jobs],
                "runs": [
                    {
                        "id": r.id,
                        "job_id": r.job_id,
                        "status": r.status,
                        "model": r.model,
                        "provider": r.provider,
                        "usage": r.usage,
                        "started_at": r.started_at,
                        "finished_at": r.finished_at,
                        "cost_usd": str(c.amount) if c and c.amount is not None else None,
                        "billing_state": c.state if c else "not_recorded",
                    }
                    for r, c in runs
                ],
            }

    return api
