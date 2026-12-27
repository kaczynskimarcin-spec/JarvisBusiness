import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import String, cast, func, select

from app.errors import DomainError
from app.models import Job, Schedule, Workflow
from app.process import PROCESS
from app.registry import audit
from app.research import normalize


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
    # Every campaign follows the one fixed process; the request field is accepted and ignored.
    brief["orchestration"] = PROCESS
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
    if workflow.brief.get("orchestration") != PROCESS:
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
            # The process searches for the niches its researcher names, not for the objective.
            "frontier": [],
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
    if approval.kind == "collaboration_resolution":
        # Left by the former debate engine: such a campaign can only be closed.
        workflow = session.get(Workflow, uuid.UUID(approval.payload["workflow_id"]))
        if workflow and workflow.status == "waiting_approval":
            workflow.status = "stopped"
    elif approval.kind == "workflow_product":
        workflow = session.scalar(
            select(Workflow)
            .where(Workflow.id == uuid.UUID(approval.payload["workflow_id"]))
            .with_for_update(key_share=True)
        )
        if workflow:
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
                if "closing" in workflow.brief:
                    from app.process import finish

                    finish(session, workflow, "failed", code)  # Keeps the decided result.
                    continue
                workflow.status, workflow.error_code = "failed", code
                if getattr(exc, "routing_diagnostics", None):
                    workflow.brief = {
                        **workflow.brief,
                        "execution_blocker": exc.routing_diagnostics,
                    }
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
    from app.process import advance

    if workflow.brief.get("pilot_profile"):
        # The one-off API pilot is retired: its history stays readable, nothing executes.
        workflow.status, workflow.error_code = "stopped", "pilot_retired"
        return
    if workflow.brief.get("orchestration") != PROCESS:
        # Created before the fixed process: the history stays, its steps cannot be continued.
        workflow.status = "stopped"
        workflow.error_code = "legacy_campaign_requires_new_workflow"
        return
    advance(session, workflow, settings)
