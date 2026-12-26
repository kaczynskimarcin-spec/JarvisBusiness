import hashlib
import json
import uuid
from datetime import timedelta

from sqlalchemy import String, and_, cast, func, or_, select

from app.errors import DomainError
from app.models import Approval, Artifact, Job, Schedule, SourceObservation, Workflow, WorkflowStage
from app.quality_gate import quality_passed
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
    if not request.start_paused:
        excluded.add("start_paused")
    if not request.objective:
        excluded.add("objective")
    if not request.autonomous:
        excluded.add("autonomous")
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
    brief = request.model_dump(
        mode="json",
        exclude=({"start_paused"} if not request.start_paused else set())
        | ({"autonomous"} if not request.autonomous else set()),
    )
    # Legacy is an input compatibility alias, not a second scheduler for new work.
    brief["orchestration"] = "adaptive"
    if request.orchestration == "legacy":
        # Research/commerce callers consume the existing named handoff contracts.
        brief["stage_policy"] = "legacy_compatibility"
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
        status="paused" if request.start_paused or request.autonomous else "running",
        brief=brief,
        max_steps=request.max_steps,
        max_cost_usd=request.max_cost_usd,
        deadline=session.scalar(select(func.now())) + timedelta(hours=request.deadline_hours),
    )
    session.add(workflow)
    if request.autonomous:
        session.flush()
        prepare_autonomy(session, workflow)
    audit(session, "workflow.created", workflow.id, actor="caller")
    return workflow


def prepare_autonomy(session, workflow):
    """One owner scope over the existing portfolio, queue and campaign budget."""
    from app.campaign_policy import CampaignExecution, policy, portfolio, request_activation
    from app.capabilities import fingerprint
    from app.research_contracts import PortfolioCreate
    from app.research_engine import create_portfolio
    from app.workflow_controls import jobs_for, settled_costs

    jobs = jobs_for(session, workflow)
    if workflow.brief.get("pilot_profile"):
        raise DomainError("legacy_campaign_requires_new_workflow", 409)
    if any(job.status not in {"succeeded", "failed"} for job in jobs):
        raise DomainError("workflow_has_active_jobs", 409)
    settled_costs(session, jobs, workflow.provider)
    if workflow.deadline <= session.scalar(select(func.now())):
        raise DomainError("workflow_deadline", 403)
    root_id = workflow.brief.get("research_portfolio_id")
    if root_id:
        root = portfolio(session, root_id, lock=True)
        if root.state.get("private_pilot_workflow_id"):
            raise DomainError("legacy_campaign_requires_new_workflow", 409)
        for link in root.state.get("analysis_workflows", []):
            other = session.get(Workflow, uuid.UUID(link["workflow_id"]))
            if (
                other
                and other.id != workflow.id
                and other.status in {"running", "waiting_approval"}
            ):
                raise DomainError("workflow_has_active_jobs", 409)
        config = policy(root).model_copy(update={"autonomous": True, "max_recovery_attempts": 1})
    else:
        config = CampaignExecution(
            provider=workflow.provider,
            max_cost_usd=workflow.max_cost_usd,
            max_job_cost_usd=workflow.max_cost_usd,
            max_jobs=workflow.max_steps,
            autonomous=True,
            max_recovery_attempts=1,
        )
        objective = workflow.brief.get("objective") or (
            workflow.brief["title"] + ": " + ", ".join(workflow.brief.get("niches", []))
        )
        root = create_portfolio(
            session,
            PortfolioCreate(
                title=workflow.brief["title"],
                objective=objective,
                execution=config,
                deadline_hours=workflow.brief.get("deadline_hours", 24),
            ),
            "workflow:" + str(workflow.id),
        )
        root.status = "analyzing"
        root.deadline = min(root.deadline, workflow.deadline)
        root.state = {
            **root.state,
            "analysis_workflows": [{"workflow_id": str(workflow.id), "candidate_id": None}],
        }
    campaign_jobs = session.scalars(
        select(Job).where(Job.execution_snapshot["campaign"]["id"].astext == str(root.id))
    ).all()
    if any(job.status not in {"succeeded", "failed"} for job in campaign_jobs):
        raise DomainError("workflow_has_active_jobs", 409)
    settled_costs(session, campaign_jobs, workflow.provider)
    state = {**root.state, "execution": config.model_dump(mode="json")}
    if state.get("experiment_plan"):
        plan = {
            **state["experiment_plan"],
            "execution": config.model_dump(mode="json"),
            "constraints": [
                "Autonomiczne zadania, prywatna produkcja i poprawki w dotychczasowych limitach.",
                "Najwyżej jedna naprawcza próba zadania po znanym błędzie odpowiedzi "
                "i rozliczeniu kosztu.",
                "Bez publikacji, zakupów, reklam i aktywacji zmian systemu.",
                "Niepewny koszt, brak uprawnień lub wyczerpanie limitu zatrzymuje wykonanie.",
            ],
        }
        state.update(experiment_plan=plan, experiment_plan_hash=fingerprint(plan))
        workflow.brief = {
            **workflow.brief,
            "experiment_plan": plan,
            "experiment_plan_hash": fingerprint(plan),
        }
    root.state = state
    workflow.brief = {
        **workflow.brief,
        "research_portfolio_id": str(root.id),
        "autonomous": True,
        "max_products": workflow.brief.get("max_products", root.state["targets"]["products"]),
    }
    previous_error = workflow.error_code
    workflow.status, workflow.error_code = "paused", None
    from app.models import TeamTask

    for task in session.scalars(
        select(TeamTask).where(TeamTask.workflow_id == workflow.id, TeamTask.status == "failed")
    ):
        task.processed = False
    if workflow.provider == "openai":
        request_activation(session, root)
    audit(
        session,
        "workflow.autonomy_prepared",
        workflow.id,
        actor="owner",
        details={"previous_error": previous_error},
    )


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
            .where(
                or_(
                    Workflow.status == "running",
                    and_(
                        Workflow.status == "paused", Workflow.error_code == "new_evidence_required"
                    ),
                )
            )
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
                    from app.research_engine import advance_agent_research

                    if advance_agent_research(session, workflow) or workflow.status != "running":
                        continue
                    advance_one(session, workflow, settings)
                    session.flush()
            except Exception as exc:
                from app.controller_runtime import failure_code

                code = failure_code(exc)
                workflow.status, workflow.error_code = "failed", code
                if getattr(exc, "routing_diagnostics", None):
                    workflow.brief = {
                        **workflow.brief,
                        "execution_blocker": exc.routing_diagnostics,
                    }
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
                    details={
                        "code": code,
                        "error_type": type(exc).__name__,
                        **(
                            {"input_validation": exc.input_validation}
                            if getattr(exc, "input_validation", None)
                            else {}
                        ),
                    },
                )


def refresh_costs(factory):
    """Show every settled call, also one that failed or finished after the campaign stopped.

    Limits never depend on this column: they use the budget accounts and the cost ledger.
    """
    from app.models import CostEntry, Run

    owner = Job.execution_snapshot["workflow_id"].astext
    with factory.begin() as session:
        ledger = (
            select(owner.label("workflow"), func.sum(CostEntry.amount).label("amount"))
            .join(Run, Run.job_id == Job.id)
            .join(CostEntry, CostEntry.run_id == Run.id)
            .where(owner.is_not(None), CostEntry.amount.is_not(None))
            .group_by(owner)
            .subquery()
        )
        rows = session.execute(
            select(Workflow, ledger.c.amount)
            .join(ledger, ledger.c.workflow == cast(Workflow.id, String))
            .where(
                Workflow.spent_usd != ledger.c.amount,
                Workflow.deadline > func.now() - timedelta(days=2),
            )
            .with_for_update(of=Workflow, skip_locked=True, key_share=True)
        ).all()
        for workflow, amount in rows:
            workflow.spent_usd = amount


def advance_one(session, workflow, settings):
    from app.collaboration import advance_adaptive

    if workflow.brief.get("pilot_profile"):
        # The one-off API pilot is retired: its history stays readable, nothing executes.
        workflow.status, workflow.error_code = "stopped", "pilot_retired"
        return
    if workflow.brief.get("orchestration") != "adaptive":
        workflow.brief = {
            **workflow.brief,
            "orchestration": "adaptive",
            "stage_policy": "legacy_compatibility",
        }
    advance_adaptive(session, workflow, settings)


def advance_legacy(session, workflow, settings, *, propose):
    """Historical template inputs, without queue admission or retries."""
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
        propose(stage, context)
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
    elif done["reviewer"].get("recommendation") == "reject":
        workflow.status, workflow.error_code = "stopped", "pilot_reviewer_veto"
    elif done["manager"].get("recommendation") == "reject":
        workflow.status, workflow.error_code = "stopped", "pilot_more_research_required"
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
    elif not quality_passed(done["quality"]):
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
