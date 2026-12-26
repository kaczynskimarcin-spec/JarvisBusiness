import hashlib
import io
import json
import uuid
import zipfile
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy import func, inspect, select

from app.agent_schemas import (
    ActivationRequest,
    AgentCreate,
    AgentJobCreate,
    AgentPolicy,
    BudgetLimit,
    Decision,
    PromptCreate,
    Reconciliation,
    RouteCreate,
)
from app.approvals import decide
from app.budget import ensure_account, settle
from app.errors import DomainError
from app.evaluations import EvaluationGrades, EvaluationStart
from app.execution import enqueue_agent
from app.models import (
    Agent,
    AgentMemory,
    Approval,
    Artifact,
    AuditEvent,
    BudgetAccount,
    BudgetReservation,
    CostEntry,
    Job,
    LearningProposal,
    ModelRoute,
    PromptVersion,
    Run,
    Schedule,
    SourceObservation,
    Workflow,
    WorkflowStage,
)
from app.registry import audit, create_agent, create_prompt, get_agent, request_activation
from app.research import collect_hn, normalize, source_view
from app.schemas import JobView
from app.workflow_schemas import Control, EvidenceImport, ResearchRequest, WorkflowCreate
from app.workflows import create_workflow


def view(row):
    return {col.key: getattr(row, col.key) for col in inspect(type(row)).columns}


def router(factory, settings, authorize, owner):
    api = APIRouter(prefix="/v1", dependencies=[Depends(authorize)])
    from app.command_center import router as command_router

    api.include_router(command_router(factory, settings))
    from app.products import router as products_router

    api.include_router(products_router(factory, settings, owner))
    from app.team_api import router as team_router

    api.include_router(team_router(factory, owner))
    from app.learning_api import router as learning_router

    api.include_router(learning_router(factory, owner))
    from app.research_api import router as research_router

    api.include_router(research_router(factory, owner))
    from app.commerce_api import router as commerce_router

    api.include_router(commerce_router(factory, settings, owner))
    from app.pilot_campaign import router as pilot_router

    api.include_router(pilot_router(factory, settings, owner))
    from app.workflow_controls import router as workflow_controls_router

    api.include_router(workflow_controls_router(factory, settings, owner))
    owner_only = [Depends(owner)]

    @api.get("/capabilities")
    def capabilities():
        from app.capabilities import describe_agent, fingerprint, load_config

        catalog = load_config("capabilities.json")
        policy = load_config("routing_policy.json")
        with factory() as s:
            return {
                "version": catalog["version"],
                "registry_hash": fingerprint(catalog),
                "agents": [describe_agent(a) for a in s.scalars(select(Agent).order_by(Agent.id))],
                "integrations": catalog["tools"],
                "routing_policy": policy,
                "authority": "Discovery only; agent permissions, approvals and budgets still apply",
            }

    @api.get("/system")
    def system():
        with factory() as s:
            tokens = {
                name: s.scalar(
                    select(func.coalesce(func.sum(CostEntry.usage[name].as_integer()), 0))
                    .select_from(CostEntry)
                    .join(Run, Run.id == CostEntry.run_id)
                    .where(Run.provider == "openai")
                )
                for name in (
                    "input_tokens",
                    "output_tokens",
                    "reasoning_tokens",
                    "cached_input_tokens",
                    "cache_write_tokens",
                    "cache_write_30m_tokens",
                    "cache_write_12h_tokens",
                )
            }
            uncertain_runs = s.scalar(
                select(func.count()).select_from(CostEntry).where(CostEntry.state == "uncertain")
            )
        return {
            "tokens": tokens,
            "token_usage_scope": "openai_only",
            "token_usage_unknown_runs": uncertain_runs,
            "mode": settings.mode,
            "paid_calls_enabled": settings.paid_calls_enabled,
            "pilot_plan_pln": "500",
            "approved_live_test_pln": "0",
            "owner_auth_configured": bool(settings.owner_token),
            "integrations": {
                "openai": "configured_disabled"
                if settings.openai_api_key
                else "requires_key_and_approval",
                "public_hn": "available_public_discussion_only",
                "public_stackexchange": "available_via_campaign_collector_discussion_only",
                "brave_search": "requires_key_and_budget",
                "images": "adapter_prepared_requires_verified_quote_and_approval",
                "ollama": "optional_not_configured",
                "publication": "not_implemented",
            },
        }

    @api.get("/agents")
    def agents():
        with factory() as s:
            return [view(row) for row in s.scalars(select(Agent).order_by(Agent.id))]

    @api.post("/agents", dependencies=owner_only)
    def new_agent(request: AgentCreate):
        with factory.begin() as s:
            return view(create_agent(s, request))

    @api.get("/agents/{agent_id}/contracts")
    def contracts(agent_id: str):
        from app.role_contracts import output_contract
        from app.role_inputs import INPUT_CONTRACTS

        with factory() as s:
            agent = get_agent(s, agent_id)
            contract = INPUT_CONTRACTS.get(agent.role)
            return {
                "role": agent.role,
                "input": contract.model_json_schema() if contract else {"type": "string"},
                "output": output_contract(agent.role).model_json_schema(),
                "active_prompt_id": agent.active_prompt_id,
            }

    @api.put("/agents/{agent_id}/policy", dependencies=owner_only)
    def policy(agent_id: str, request: AgentPolicy):
        from app.tools import TOOL_NAMES

        if set(request.allowed_tools) - TOOL_NAMES or (
            request.allowed_tools and "tools:invoke" not in request.permissions
        ):
            raise DomainError("invalid_tool_policy", 422)
        with factory.begin() as s:
            agent = get_agent(s, agent_id, lock=True)
            if agent.policy_revision != request.expected_revision:
                raise DomainError("stale_agent_policy")
            for key, value in request.model_dump(exclude={"expected_revision"}).items():
                setattr(agent, key, value)
            agent.policy_revision += 1
            audit(s, "agent.policy_updated", agent.id, details={"revision": agent.policy_revision})
            return view(agent)

    @api.get("/agents/{agent_id}/memory")
    def memory(agent_id: str):
        with factory() as s:
            get_agent(s, agent_id)
            return [
                view(row)
                for row in s.scalars(
                    select(AgentMemory)
                    .where(AgentMemory.agent_id == agent_id)
                    .order_by(AgentMemory.created_at.desc())
                    .limit(50)
                )
            ]

    @api.get("/agents/{agent_id}/prompts")
    def prompts(agent_id: str):
        with factory() as s:
            get_agent(s, agent_id)
            return [
                view(row)
                for row in s.scalars(
                    select(PromptVersion)
                    .where(PromptVersion.agent_id == agent_id)
                    .order_by(PromptVersion.version.desc())
                )
            ]

    @api.post("/agents/{agent_id}/prompts", dependencies=owner_only)
    def new_prompt(agent_id: str, request: PromptCreate):
        with factory.begin() as s:
            return view(create_prompt(s, agent_id, request))

    @api.post("/agents/{agent_id}/prompts/{prompt_id}/activation")
    def activate(agent_id: str, prompt_id: uuid.UUID, request: ActivationRequest):
        with factory.begin() as s:
            approval = request_activation(s, agent_id, prompt_id, request.expires_in_seconds)
            s.flush()
            return view(approval)

    @api.get("/routes")
    def routes():
        with factory() as s:
            return [
                view(row)
                for row in s.scalars(
                    select(ModelRoute).order_by(ModelRoute.role, ModelRoute.complexity)
                )
            ]

    @api.put("/routes/{route_id}", dependencies=owner_only)
    def put_route(route_id: str, request: RouteCreate):
        if request.id != route_id:
            raise DomainError("route_id_mismatch", 422)
        with factory.begin() as s:
            row = s.get(ModelRoute, route_id)
            if row is None:
                row = ModelRoute(**request.model_dump())
                s.add(row)
            else:
                for key, value in request.model_dump().items():
                    setattr(row, key, value)
            audit(s, "route.updated", route_id)
            s.flush()
            return view(row)

    @api.post("/agent-jobs", response_model=JobView)
    def new_job(
        request: AgentJobCreate,
        response: Response,
        idempotency_key: str = Header(min_length=8, max_length=128),
    ):
        with factory.begin() as s:
            job, created = enqueue_agent(s, request, idempotency_key, settings)
            response.status_code = 201 if created else 200
            return JobView.model_validate(job)

    @api.get("/jobs")
    def jobs():
        with factory() as s:
            return [
                {
                    **JobView.model_validate(row).model_dump(),
                    "agent_id": row.agent_id,
                    "approval_id": row.approval_id,
                }
                for row in s.scalars(select(Job).order_by(Job.created_at.desc()).limit(100))
            ]

    @api.get("/jobs/{job_id}/input", dependencies=owner_only)
    def job_input(job_id: uuid.UUID):
        with factory() as s:
            row = s.get(Job, job_id)
            if row is None:
                raise DomainError("job_not_found", 404)
            return {
                "payload": row.payload,
                "snapshot": row.execution_snapshot,
                "request_hash": row.request_hash,
            }

    @api.post("/jobs/{job_id}/control", dependencies=owner_only)
    def job_control(job_id: uuid.UUID, request: Control):
        with factory.begin() as s:
            job = s.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if job is None:
                raise DomainError("job_not_found", 404)
            if request.action == "stop" and job.status not in {"succeeded", "failed"}:
                job.cancel_requested = True
                if job.status != "running":
                    job.status, job.error_code = "failed", "owner_stopped"
            elif request.action == "pause" and job.status in {"queued", "retrying"}:
                job.status = "paused"
            elif request.action == "resume" and job.status == "paused":
                job.status = "queued"
            else:
                raise DomainError("job_control_invalid_for_status")
            audit(s, f"job.control_{request.action}", job.id, job_id=job.id)
            return JobView.model_validate(job)

    @api.get("/approvals")
    def approvals():
        with factory() as s:
            return [
                view(row)
                for row in s.scalars(
                    select(Approval).order_by(Approval.created_at.desc()).limit(100)
                )
            ]

    @api.post("/approvals/{approval_id}/decision", dependencies=owner_only)
    def decision(approval_id: uuid.UUID, request: Decision):
        with factory.begin() as s:
            return view(decide(s, approval_id, request))

    @api.get("/budgets")
    def budgets():
        with factory() as s:
            return [
                view(row) for row in s.scalars(select(BudgetAccount).order_by(BudgetAccount.key))
            ]

    @api.put("/budgets/{account_key}", dependencies=owner_only)
    def limit(account_key: str, request: BudgetLimit):
        if account_key != "system" and not account_key.startswith("agent:"):
            raise DomainError("budget_scope_forbidden", 403)
        with factory.begin() as s:
            ensure_account(s, account_key)
            account = s.scalar(
                select(BudgetAccount).where(BudgetAccount.key == account_key).with_for_update()
            )
            if request.limit_usd < account.spent_usd + account.held_usd:
                raise DomainError("budget_below_committed")
            account.limit_usd = request.limit_usd
            audit(
                s,
                "budget.limit_updated",
                account_key,
                details={"limit_usd": str(request.limit_usd)},
            )
            return view(account)

    @api.get("/budget-reservations")
    def reservations():
        with factory() as s:
            return [
                view(row)
                for row in s.scalars(
                    select(BudgetReservation)
                    .order_by(BudgetReservation.created_at.desc())
                    .limit(100)
                )
            ]

    @api.post("/budget-reservations/{run_id}/reconcile", dependencies=owner_only)
    def reconcile(run_id: uuid.UUID, request: Reconciliation):
        with factory.begin() as s:
            reservation = s.scalar(
                select(BudgetReservation)
                .where(BudgetReservation.run_id == run_id)
                .with_for_update()
            )
            if reservation is None or reservation.status != "uncertain":
                raise DomainError("uncertain_reservation_required")
            settle(s, reservation, request.actual_usd)
            cost = s.scalar(select(CostEntry).where(CostEntry.run_id == run_id))
            cost.amount, cost.state = request.actual_usd, "reconciled"
            audit(
                s,
                "budget.reconciled",
                run_id,
                job_id=reservation.job_id,
                details={
                    "actual_usd": str(request.actual_usd),
                    "evidence_ref": request.evidence_ref,
                },
            )
            return view(reservation)

    @api.get("/audit")
    def events():
        with factory() as s:
            return [
                view(row)
                for row in s.scalars(
                    select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(200)
                )
            ]

    @api.get("/research")
    def research(
        niche: str | None = None,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=500),
    ):
        with factory() as s:
            query = select(SourceObservation)
            if niche:
                query = query.where(SourceObservation.niche == normalize(niche))
            return [
                source_view(row)
                for row in s.scalars(
                    query.order_by(SourceObservation.retrieved_at.desc(), SourceObservation.id)
                    .offset(offset)
                    .limit(limit)
                )
            ]

    @api.get("/research/campaign")
    def research_campaign():
        from app.campaign import load_campaign

        campaign, candidates = load_campaign()
        with factory() as s:
            query = select(Job).where(
                Job.execution_snapshot["stage"].as_string().startswith(campaign["id"] + ":"),
                Job.execution_snapshot["route"]["provider"].as_string() == "openai",
                Job.idempotency_key.startswith("campaign:"),
            )
            latest = s.scalar(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(1))
            jobs = []
            if latest:
                prefix = latest.idempotency_key.rsplit(":", 2)[0]
                jobs = s.scalars(
                    query.where(Job.idempotency_key.startswith(prefix + ":"))
                    .order_by(Job.created_at, Job.id)
                    .limit(23)
                ).all()
            decisions = {
                role: next(
                    (
                        j
                        for j in jobs
                        if j.execution_snapshot["stage"] == f"{campaign['id']}:{role}:0"
                    ),
                    None,
                )
                for role in ("manager", "reviewer")
            }
            return {
                "id": campaign["id"],
                "scope": campaign["scope"],
                "hypotheses": len(candidates),
                "jobs": [
                    {
                        "id": j.id,
                        "stage": j.execution_snapshot["stage"],
                        "agent_id": j.agent_id,
                        "status": j.status,
                        "result": j.result,
                        "error_code": j.error_code,
                    }
                    for j in jobs
                ],
                "independent_first_inputs_equal": (
                    decisions["manager"].payload == decisions["reviewer"].payload
                    if all(decisions.values())
                    else None
                ),
                **{role: job.result if job else None for role, job in decisions.items()},
            }

    @api.post("/research/collect", dependencies=owner_only)
    def collect(request: ResearchRequest):
        with factory.begin() as s:
            result = [source_view(row) for niche in request.niches for row in collect_hn(s, niche)]
            audit(
                s,
                "research.public_search",
                "public_hn",
                details={"queries": len(request.niches), "results": len(result)},
            )
            return result

    @api.post("/research/import", dependencies=owner_only)
    def import_evidence(request: EvidenceImport):
        from app.research_sources import canonical_url

        if not request.url.startswith(("https://", "owner://")):
            raise DomainError("unsupported_evidence_url", 422)
        try:
            canonical_url(request.url)
        except ValueError:
            raise DomainError("unsupported_evidence_url", 422) from None
        from sqlalchemy.dialects.postgresql import insert

        with factory.begin() as s:
            fingerprint = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
            source_id = s.execute(
                insert(SourceObservation)
                .values(
                    id=uuid.uuid4(),
                    fingerprint=fingerprint,
                    niche=normalize(request.niche),
                    url=request.url,
                    title=request.title,
                    excerpt=request.excerpt,
                    evidence_type=request.evidence_type,
                    reliability="medium"
                    if request.evidence_type.startswith("owner_")
                    else "unverified",
                    provenance={
                        "owner_import": True,
                        "note": request.provenance_note,
                        "verification": "owner_declared",
                        "market_signals": [
                            signal.model_dump(mode="json") for signal in request.market_signals
                        ],
                    },
                    expires_at=s.scalar(select(func.now())) + timedelta(days=30),
                )
                .on_conflict_do_update(
                    index_elements=[SourceObservation.fingerprint],
                    set_={"fingerprint": fingerprint},
                )
                .returning(SourceObservation.id)
            ).scalar_one()
            s.flush()
            return source_view(s.get(SourceObservation, source_id))

    @api.post("/workflows")
    def new_workflow(
        request: WorkflowCreate,
        idempotency_key: str = Header(min_length=8, max_length=128),
        x_owner_token: str | None = Header(default=None),
    ):
        if request.autonomous or request.performance or request.research_mode == "public_hn":
            owner(x_owner_token)
        with factory.begin() as s:
            if request.provider != "mock" and settings.mode == "MOCK":
                raise DomainError("paid_execution_disabled", 403)
            workflow = create_workflow(s, request, idempotency_key)
            if request.research_mode == "public_hn":
                for niche in request.niches:
                    collect_hn(s, niche)
            s.flush()
            return view(workflow)

    @api.get("/workflows")
    def workflows(deleted: bool = False):
        with factory() as s:
            return [
                view(row)
                for row in s.scalars(
                    select(Workflow)
                    .where(
                        Workflow.brief["dashboard_deleted_at"].astext.is_not(None)
                        if deleted
                        else Workflow.brief["dashboard_deleted_at"].astext.is_(None)
                    )
                    .order_by(Workflow.created_at.desc())
                    .limit(100)
                )
            ]

    @api.get("/research/opportunities")
    def opportunities():
        with factory() as s:
            rows = s.scalars(
                select(AgentMemory)
                .join(Agent)
                .where(Agent.role == "market_research")
                .order_by(AgentMemory.created_at.desc())
                .limit(50)
            ).all()
            findings = [
                {
                    **finding,
                    "job_id": str(row.job_id),
                    "simulation": row.content["result"].get("simulation", True),
                }
                for row in rows
                for finding in row.content["result"].get("findings", [])
            ]
            return sorted(findings, key=lambda row: (row["score"] is None, -(row["score"] or 0)))

    @api.get("/workflows/{workflow_id}")
    def workflow(workflow_id: uuid.UUID):
        with factory() as s:
            row = s.get(Workflow, workflow_id)
            if row is None:
                raise DomainError("workflow_not_found", 404)
            stages = s.execute(
                select(WorkflowStage, Job)
                .join(Job, WorkflowStage.job_id == Job.id)
                .where(WorkflowStage.workflow_id == workflow_id)
                .order_by(Job.created_at)
            ).all()
            return {
                **view(row),
                "stages": [
                    {"stage": stage.stage, "job": JobView.model_validate(job).model_dump()}
                    for stage, job in stages
                ],
            }

    @api.post("/workflows/{workflow_id}/control", dependencies=owner_only)
    def control(workflow_id: uuid.UUID, request: Control):
        with factory.begin() as s:
            row = s.scalar(select(Workflow).where(Workflow.id == workflow_id).with_for_update())
            if row is None:
                raise DomainError("workflow_not_found", 404)
            if row.brief.get("dashboard_deleted_at"):
                raise DomainError("campaign_deleted_restore_first", 409)
            if row.status in {"completed", "stopped", "failed"}:
                raise DomainError("terminal_workflow")
            if request.action == "resume" and row.status != "paused":
                raise DomainError("workflow_not_paused")
            if request.action == "resume":
                from app.workflow_controls import resume_guard

                resume_guard(s, row)
            if request.action == "resume" and row.brief.get("pilot_profile"):
                from app.pilot_campaign import check_plan

                check_plan(s, row)
                resume = row.brief.get("pilot_resume") or {}
                if not row.brief.get("pilot_started_at") or (
                    resume and not resume.get("resumed_at") and not row.brief.get("recovery")
                ):
                    raise DomainError("use_pilot_start_after_budget_approval", 403)
            if request.action == "pause" and row.status != "running":
                raise DomainError("workflow_not_running")
            row.status = {"pause": "paused", "resume": "running", "stop": "stopped"}[request.action]
            if request.action == "resume":
                row.error_code = None
            if request.action == "stop":
                row.brief = {
                    **row.brief,
                    "owner_stopped_at": s.scalar(select(func.now())).isoformat(),
                }
                gate = s.get(Approval, row.gate_approval_id) if row.gate_approval_id else None
                if gate and gate.status == "pending":
                    gate.status, gate.reason, gate.decided_at = (
                        "rejected",
                        "Workflow stopped by owner",
                        s.scalar(select(func.now())),
                    )
                jobs = s.scalars(
                    select(Job)
                    .join(WorkflowStage, WorkflowStage.job_id == Job.id)
                    .where(
                        WorkflowStage.workflow_id == workflow_id,
                        Job.status.notin_(["succeeded", "failed"]),
                    )
                ).all()
                for job in jobs:
                    job.cancel_requested = True
                    if job.status != "running":
                        job.status, job.error_code = "failed", "workflow_stopped"
            # Running bounded calls may finish; no subsequent stages dispatch while paused/stopped.
            audit(s, f"workflow.{row.status}", row.id)
            return view(row)

    @api.get("/artifacts")
    def artifacts():
        with factory() as s:
            return [
                {key: value for key, value in view(row).items() if key != "content"}
                for row in s.scalars(
                    select(Artifact).order_by(Artifact.created_at.desc()).limit(100)
                )
            ]

    @api.get("/artifacts/{artifact_id}/download")
    def download(artifact_id: uuid.UUID):
        with factory() as s:
            row = s.get(Artifact, artifact_id)
            if row is None:
                raise DomainError("artifact_not_found", 404)
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                from app.products import stored_files

                files = stored_files(s, row.id)
                if files:
                    for file in files:
                        if hashlib.sha256(file.content).hexdigest() != file.sha256:
                            raise DomainError("product_integrity_failed", 409)
                        archive.writestr(file.name, file.content)
                else:
                    archive.writestr(row.name, row.content)
                archive.writestr(
                    "manifest.json", json.dumps(row.manifest, ensure_ascii=False, indent=2)
                )
                archive.writestr("qa.json", json.dumps(row.qa, indent=2))
            return Response(
                buffer.getvalue(),
                media_type="application/zip",
                headers={
                    "Content-Disposition": 'attachment; filename="jarvis-product.zip"',
                    "Content-Security-Policy": "default-src 'none'; sandbox",
                },
            )

    @api.get("/learning")
    def learning():
        with factory() as s:
            return [
                view(row)
                for row in s.scalars(
                    select(LearningProposal).order_by(LearningProposal.created_at.desc()).limit(100)
                )
            ]

    @api.post("/learning/{proposal_id}/evaluate", dependencies=owner_only)
    def evaluate_proposal(proposal_id: uuid.UUID, request: EvaluationStart):
        from app.evaluations import start

        with factory.begin() as s:
            return view(start(s, proposal_id, request, settings))

    @api.post("/learning/{proposal_id}/grades", dependencies=owner_only)
    def grade_proposal(proposal_id: uuid.UUID, request: EvaluationGrades):
        from app.evaluations import grade

        with factory.begin() as s:
            return view(grade(s, proposal_id, request))

    @api.get("/schedules")
    def schedules():
        with factory() as s:
            return [view(row) for row in s.scalars(select(Schedule).order_by(Schedule.id))]

    @api.post("/schedules/{schedule_id}/activation")
    def activate_schedule(schedule_id: str, request: ActivationRequest):
        with factory.begin() as s:
            if s.get(Schedule, schedule_id) is None:
                raise DomainError("schedule_not_found", 404)
            approval = Approval(
                id=uuid.uuid4(),
                kind="schedule_activation",
                payload={"schedule_id": schedule_id},
                expires_at=s.scalar(select(func.now()))
                + timedelta(seconds=request.expires_in_seconds),
            )
            s.add(approval)
            s.flush()
            return view(approval)

    @api.post("/schedules/{schedule_id}/tick")
    def tick(schedule_id: str):
        with factory.begin() as s:
            schedule = s.scalar(
                select(Schedule).where(Schedule.id == schedule_id).with_for_update()
            )
            now = s.scalar(select(func.now()))
            approval = (
                s.get(Approval, schedule.approval_id) if schedule and schedule.approval_id else None
            )
            if (
                not schedule
                or not schedule.enabled
                or not approval
                or approval.status != "approved"
                or approval.kind != "schedule_activation"
                or approval.payload.get("schedule_id") != schedule_id
                or approval.expires_at <= now
            ):
                raise DomainError("schedule_not_authorized", 403)
            if (
                schedule.last_tick
                and (now - schedule.last_tick).total_seconds() < schedule.min_interval_seconds
            ):
                raise DomainError("schedule_interval_not_elapsed")
            if schedule.template.get("kind") == "market_research":
                from app.research_engine import scheduled_tick

                result = scheduled_tick(s, schedule, now)
                schedule.last_tick = now
                return result
            workflow = create_workflow(
                s,
                WorkflowCreate.model_validate(schedule.template),
                f"schedule:{schedule.id}:{now.date()}",
            )
            if schedule.template.get("research_mode") == "public_hn":
                for niche in schedule.template["niches"]:
                    collect_hn(s, niche)
            schedule.last_tick = now
            s.flush()
            return view(workflow)

    return api
