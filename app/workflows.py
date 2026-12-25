import hashlib
import json
import uuid
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate
from app.errors import DomainError
from app.execution import enqueue_agent
from app.models import Approval, Artifact, Job, Schedule, SourceObservation, Workflow, WorkflowStage
from app.registry import audit
from app.research import normalize, source_view
from app.tools import calculate_finance, performance_metrics

STAGES = {
    "research_extract": ("market-research", 1),
    "research": ("market-research", 2),
    "finance": ("financial-analyst", 2),
    "manager": ("manager", 3),
    "reviewer": ("independent-reviewer", 3),
    "product": ("product-creator", 2),
    "quality": ("quality", 2),
    "marketing": ("marketing", 1),
    "performance": ("performance", 1),
    "learning": ("learning", 3),
    "learning_review": ("independent-reviewer", 3),
}


def create_workflow(session, request, key):
    excluded = (
        {"change_version_id", "change_variant"} if request.change_version_id is None else set()
    )
    digest = hashlib.sha256(request.model_dump_json(exclude=excluded).encode()).hexdigest()
    session.execute(
        select(
            func.pg_advisory_xact_lock(
                int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], signed=True)
            )
        )
    )
    existing = session.scalar(select(Workflow).where(Workflow.idempotency_key == key))
    if existing:
        if existing.request_hash != digest:
            raise DomainError("idempotency_conflict")
        return existing
    brief = request.model_dump(mode="json")
    from app.capabilities import fingerprint, load_config

    brief["strategy_version"] = fingerprint(load_config("business_strategy.json"))
    from app.learning_changes import bundle

    changes = bundle(session, "manager", request.change_version_id, request.change_variant)
    process = changes.get("process")
    if process:
        for field, value in process["patch"].items():
            brief[field] = min(brief[field], value)
        brief["change_versions"] = {"process": process}
    brief["niches"] = list(dict.fromkeys(normalize(value)[:128] for value in request.niches))
    if not all(brief["niches"]):
        raise DomainError("empty_niche", 422)
    workflow = Workflow(
        id=uuid.uuid4(),
        idempotency_key=key,
        request_hash=digest,
        provider=request.provider,
        brief=brief,
        max_steps=request.max_steps,
        max_cost_usd=request.max_cost_usd,
        deadline=session.scalar(select(func.now())) + timedelta(hours=request.deadline_hours),
    )
    session.add(workflow)
    audit(session, "workflow.created", workflow.id, actor="caller")
    return workflow


def apply_approval(session, approval):
    if approval.kind == "workflow_product":
        workflow = session.scalar(
            select(Workflow)
            .where(Workflow.id == uuid.UUID(approval.payload["workflow_id"]))
            .with_for_update(key_share=True)
        )
        if workflow and workflow.brief.get("orchestration") == "adaptive":
            if workflow.status != "waiting_approval" or workflow.gate_approval_id != approval.id:
                if approval.status == "expired":
                    return
                raise DomainError("stale_product_approval")
            if approval.status == "approved" and workflow.deadline <= session.scalar(
                select(func.now())
            ):
                raise DomainError("workflow_deadline")
        if workflow is None or workflow.status != "waiting_approval":
            raise DomainError("workflow_not_awaiting_approval")
        workflow.status = "running" if approval.status == "approved" else "stopped"
    else:
        schedule = session.get(Schedule, approval.payload["schedule_id"])
        if schedule is None:
            raise DomainError("schedule_not_found", 404)
        if approval.status == "approved":
            from app.models import BudgetAccount

            account = session.get(BudgetAccount, "system")
            if not account or account.blocked or account.limit_usd <= 0:
                raise DomainError("schedule_requires_approved_budget")
        schedule.enabled = approval.status == "approved"
        schedule.approval_id = approval.id


def advance_workflows(factory, settings):
    with factory.begin() as session:
        workflows = session.scalars(
            select(Workflow)
            .where(Workflow.status == "running")
            .order_by(Workflow.created_at)
            .with_for_update(skip_locked=True, key_share=True)
            .limit(10)
        ).all()
        for workflow in workflows:
            try:
                with session.begin_nested():
                    from app.campaign_policy import check_scope, for_workflow, paused, portfolio

                    campaign_id = for_workflow(session, workflow.id)
                    if paused(session, campaign_id):
                        continue
                    if campaign_id:
                        check_scope(session, portfolio(session, campaign_id))
                    advance_one(session, workflow, settings)
                    session.flush()
            except Exception as exc:
                from app.controller_runtime import failure_code

                code = failure_code(exc)
                workflow.status, workflow.error_code = "failed", code
                if workflow.brief.get("orchestration") == "adaptive":
                    from app.team_memory import remember

                    remember(
                        session,
                        f"workflow:{workflow.id}:failed",
                        "failure",
                        {"summary": code},
                        workflow_id=workflow.id,
                        simulation=workflow.provider == "mock",
                    )
                audit(
                    session,
                    "workflow.failed",
                    workflow.id,
                    actor="worker",
                    details={"code": code, "error_type": type(exc).__name__},
                )


def advance_one(session, workflow, settings):
    if workflow.brief.get("orchestration") == "adaptive":
        from app.collaboration import advance_adaptive

        advance_adaptive(session, workflow, settings)
        return
    if workflow.deadline <= session.scalar(select(func.now())):
        workflow.status, workflow.error_code = "failed", "workflow_deadline"
        return
    rows = session.execute(
        select(WorkflowStage, Job)
        .join(Job, WorkflowStage.job_id == Job.id)
        .where(WorkflowStage.workflow_id == workflow.id)
    ).all()
    jobs = {stage.stage: job for stage, job in rows}
    if any(job.status == "failed" for job in jobs.values()):
        workflow.status, workflow.error_code = "failed", "stage_failed"
        return
    done = {name: job.result for name, job in jobs.items() if job.status == "succeeded"}
    sources = session.scalars(
        select(SourceObservation)
        .where(
            SourceObservation.niche.in_(workflow.brief["niches"]),
            SourceObservation.expires_at > func.now(),
        )
        .order_by(SourceObservation.retrieved_at.desc())
        .limit(80)
    ).all()
    from app.research_engine import research_context

    base = {
        "brief": workflow.brief,
        "niches": workflow.brief["niches"],
        "sources": [{**source_view(s), "excerpt": s.excerpt[:500]} for s in sources[:16]],
        "finance": calculate_finance(workflow.brief["economics"]),
        "market_intelligence": research_context(session, workflow.brief, sources[:16]),
    }

    def submit(stage, context):
        if stage in jobs:
            return
        if len(jobs) >= workflow.max_steps:
            raise DomainError("workflow_step_limit")
        pilot = workflow.brief.get("pilot_profile")
        step = (
            next(
                (
                    s
                    for s in workflow.brief.get("pilot_plan", {}).get("quote", {}).get("steps", [])
                    if s["phase"] == stage
                ),
                None,
            )
            if pilot
            else None
        )
        agent_id, complexity = (step["agent_id"], step["complexity"]) if step else STAGES[stage]
        cap = (workflow.max_cost_usd / workflow.max_steps).quantize(
            Decimal("0.00000001"), rounding=ROUND_DOWN
        )
        request = AgentJobCreate(
            agent_id=agent_id,
            change_version_id=workflow.brief.get("change_version_id")
            if agent_id == "manager"
            else None,
            change_variant=workflow.brief.get("change_variant", "candidate"),
            text=json.dumps(context, ensure_ascii=False),
            complexity=complexity,
            provider=workflow.provider,
            max_cost_usd=Decimal(step["upper_per_job_usd"]) if step else cap,
            max_input_tokens=step["max_input_tokens"] if step else None,
            max_output_tokens=step["max_output_tokens"] if step else 4096,
            max_attempts=1 if pilot else 3,
            workflow_id=str(workflow.id),
            stage=stage,
            timeout_seconds=240 if stage == "product" else 120,
        )
        job, created = enqueue_agent(
            session,
            request,
            f"workflow:{workflow.id}:{stage}",
            settings,
            authorized_pilot=bool(pilot),
        )
        if pilot:
            from app.pilot_campaign import authorize_job

            authorize_job(session, workflow, job, step)
        session.add(WorkflowStage(workflow_id=workflow.id, stage=stage, job_id=job.id))
        if created:
            from app.telemetry import stage_handoffs

            stage_handoffs(session, workflow, stage, job, jobs)
        jobs[stage] = job

    if workflow.brief.get("pilot_profile"):
        from app.pilot_campaign import advance

        advance(session, workflow, jobs, done, submit)
        return

    if workflow.brief.get("purpose") == "strategy":
        if "performance" not in done:
            submit("performance", {"metrics": performance_metrics(workflow.brief["performance"])})
        elif "learning" not in done:
            from app.models import Run

            recent = session.scalars(select(Run).order_by(Run.started_at.desc()).limit(20)).all()
            submit(
                "learning",
                {
                    "observed_performance": done["performance"],
                    "execution_history": [
                        {
                            "agent_id": r.agent_id,
                            "status": r.status,
                            "model": r.model,
                            "usage": r.usage,
                            "error_code": r.error_code,
                        }
                        for r in recent
                    ],
                    "feedback": workflow.brief["feedback"],
                },
            )
        elif "learning_review" not in done:
            submit(
                "learning_review",
                {
                    "learning": done["learning"],
                    "observed_performance": done["performance"],
                    "sources": [],
                },
            )
        else:
            from app.learning_memory import record_review

            record_review(session, jobs["learning"].id, jobs["learning_review"])
            workflow.status = "completed"
            audit(session, "strategy.completed", workflow.id, actor="worker")
        return
    if workflow.brief.get("purpose") == "research" and {"manager", "reviewer"} <= done.keys():
        workflow.status = "completed"
        audit(session, "research_workflow.completed", workflow.id, actor="worker")
        return

    if "research_extract" not in done:
        submit("research_extract", base)
    elif "research" not in done:
        submit("research", {**base, "extraction": done["research_extract"]})
    elif "finance" not in done:
        submit("finance", {**base, "research": done["research"]})
    elif not {"manager", "reviewer"} <= done.keys():
        # Both receive byte-identical evidence packages; neither sees the other's first decision.
        shared = {**base, "research": done["research"], "financial_analysis": done["finance"]}
        submit("manager", shared)
        submit("reviewer", shared)
    elif workflow.gate_approval_id is None:
        approval = Approval(
            id=uuid.uuid4(),
            kind="workflow_product",
            payload={
                "workflow_id": str(workflow.id),
                "manager_job": str(jobs["manager"].id),
                "reviewer_job": str(jobs["reviewer"].id),
                "scope": "offline original prototype only; no publication",
                "disagreement": done["manager"]["recommendation"]
                != done["reviewer"]["recommendation"],
            },
            expires_at=session.scalar(select(func.now())) + timedelta(hours=24),
        )
        workflow.gate_approval_id, workflow.status = approval.id, "waiting_approval"
        session.add(approval)
        audit(session, "workflow.product_approval_requested", workflow.id, actor="worker")
    elif "product" not in done:
        approval = session.get(Approval, workflow.gate_approval_id)
        if approval.status != "approved" or approval.expires_at <= session.scalar(
            select(func.now())
        ):
            raise DomainError("product_approval_expired")
        submit(
            "product",
            {
                **base,
                "research": done["research"],
                "decisions": {"manager": done["manager"], "reviewer": done["reviewer"]},
            },
        )
    elif "quality" not in done:
        artifact = session.scalar(select(Artifact).where(Artifact.job_id == jobs["product"].id))
        submit(
            "quality",
            {
                **base,
                "product": done["product"],
                "artifact_qa": artifact.qa if artifact else {},
                "artifact_id": str(artifact.id) if artifact else None,
            },
        )
    elif done["quality"]["verdict"] != "pass" or any(
        i["severity"] == "critical" for i in done["quality"]["issues"]
    ):
        workflow.status, workflow.error_code = "failed", "quality_gate_failed"
    elif "marketing" not in done:
        submit("marketing", {**base, "product": done["product"], "quality": done["quality"]})
    elif "performance" not in done:
        submit(
            "performance",
            {
                "brief": workflow.brief,
                "metrics": performance_metrics(workflow.brief["performance"]),
            },
        )
    elif "learning" not in done:
        from app.models import CostEntry, Run

        history = session.execute(
            select(Run, CostEntry)
            .outerjoin(CostEntry, CostEntry.run_id == Run.id)
            .order_by(Run.started_at.desc())
            .limit(40)
        ).all()
        measurements = [
            {
                "agent_id": run.agent_id,
                "model": run.model,
                "status": run.status,
                "error_code": run.error_code,
                "instruction_version": run.instruction_version,
                "usage": run.usage,
                "cost": str(cost.amount) if cost and cost.amount is not None else None,
                "currency": cost.currency if cost else None,
                "duration_seconds": (run.finished_at - run.started_at).total_seconds()
                if run.finished_at
                else None,
            }
            for run, cost in history
        ]
        submit(
            "learning",
            {
                "brief": workflow.brief,
                "history": {
                    stage: {
                        "summary_excerpt": json.dumps(result, ensure_ascii=False)[:200],
                        "simulation": result.get("simulation", True),
                    }
                    for stage, result in done.items()
                },
                "history_limited": True,
                "execution_measurements": measurements[:10],
                "feedback": workflow.brief["feedback"],
                "metrics": performance_metrics(workflow.brief["performance"]),
            },
        )
    elif "learning_review" not in done:
        submit(
            "learning_review",
            {
                "learning": done["learning"],
                "observed_performance": done["performance"],
                "sources": base["sources"],
                "scope": "Independent evaluation of proposed instruction changes",
            },
        )
    else:
        from app.learning_memory import record_review

        record_review(session, jobs["learning"].id, jobs["learning_review"])
        workflow.status = "completed"
        audit(
            session,
            "workflow.completed",
            workflow.id,
            actor="worker",
            details={"simulation": workflow.provider == "mock"},
        )
