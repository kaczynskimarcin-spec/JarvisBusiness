"""One private pilot, using existing portfolios, workflows, approvals and queue.

Preparation never grants spending authority or enqueues a model request.
"""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.campaign import digest, load_campaign, quote_campaign
from app.capabilities import load_config
from app.errors import DomainError
from app.models import Agent, Approval, Artifact, ModelRoute, SourceObservation, Workflow
from app.registry import audit

PROFILE = "api-e2e-v1"
KEY = "private-api-e2e-001"


def definition():
    from app.campaign import ROOT

    campaign, candidates = load_campaign(ROOT / "config/campaigns/api-e2e-v1.json")
    return campaign, candidates


def pins(session):
    campaign, _ = definition()
    roles = {step["agent_id"] for step in campaign["model_steps"]}
    return {
        "config": digest(
            {
                name: load_config(name)
                for name in (
                    "models.json",
                    "routing_policy.json",
                    "capabilities.json",
                    "research_engine.json",
                    "commerce_platforms.json",
                    "business_strategy.json",
                )
            }
        ),
        "agents": {
            agent.id: {
                "prompt": str(agent.active_prompt_id),
                "permissions": agent.permissions,
                "tools": agent.allowed_tools,
                "providers": agent.allowed_providers,
                "enabled": agent.enabled,
                "max_output_tokens": agent.max_output_tokens,
            }
            for agent in session.scalars(select(Agent).where(Agent.id.in_(roles)))
        },
        "definition": digest(campaign),
    }


def check_plan(session, workflow):
    plan = workflow.brief["pilot_plan"]
    now = session.scalar(select(func.now()))
    if datetime.fromisoformat(plan["quote"]["quote_expires_at"]) <= now:
        raise DomainError("pilot_quote_expired", 409)
    if plan["pins"] != pins(session) or digest(plan) != workflow.brief["pilot_plan_hash"]:
        raise DomainError("pilot_plan_changed", 409)
    ids = [uuid.UUID(row["id"]) for row in plan["sources"]]
    current = session.scalars(select(SourceObservation).where(SourceObservation.id.in_(ids))).all()
    if len(current) != len(ids) or any(row.expires_at <= now for row in current):
        raise DomainError("pilot_evidence_expired", 409)
    # Bind source content as well as IDs. Editing an observation requires a new plan.
    by_id = {str(row.id): row for row in current}
    if any(source_snapshot(by_id[row["id"]]) != row for row in plan["sources"]):
        raise DomainError("pilot_evidence_changed", 409)
    return plan


def source_snapshot(row):
    from app.research import source_view

    source = source_view(row)
    return {
        key: str(source[key])
        for key in ("id", "niche", "url", "title", "evidence_type", "retrieved_at")
    } | {"excerpt": source["excerpt"][:300], "reliability": str(source["reliability"])}


def validate_request(session, root, request):
    if request.workflow_id != root.state["private_pilot_workflow_id"]:
        raise DomainError("pilot_workflow_scope_required", 403)
    workflow = session.get(Workflow, uuid.UUID(request.workflow_id))
    plan = check_plan(session, workflow)
    step = next((s for s in plan["quote"]["steps"] if s["phase"] == request.stage), None)
    if (
        not workflow.brief.get("pilot_started_at")
        or not step
        or any(
            (
                request.agent_id != step["agent_id"],
                request.provider != "openai",
                request.complexity != step["complexity"],
                request.max_attempts != 1,
                request.max_input_tokens != step["max_input_tokens"],
                request.max_output_tokens != step["max_output_tokens"],
                request.max_cost_usd != Decimal(step["upper_per_job_usd"]),
                request.timeout_seconds > 240,
            )
        )
    ):
        raise DomainError("pilot_job_outside_approved_plan", 403)


def authorize_job(session, workflow, job, step):
    from app.agent_schemas import Decision
    from app.approvals import decide
    from app.campaign_policy import check_scope, portfolio

    check_scope(session, portfolio(session, workflow.brief["research_portfolio_id"]))
    route = job.execution_snapshot["route"]
    expected = load_config("models.json")["models"][step["profile"]]
    if (
        route["provider"] != "openai"
        or route["model"] != step["model"]
        or any(
            Decimal(str(route[field])) != Decimal(expected[key])
            for field, key in (
                ("input_per_million", "input"),
                ("output_per_million", "output"),
                ("cached_input_per_million", "cached"),
            )
        )
    ):
        raise DomainError("pilot_quoted_model_required", 403)
    if job.status == "waiting_approval":
        approval = session.get(Approval, job.approval_id)
        approval.expires_at = min(approval.expires_at, workflow.deadline)
        decide(
            session,
            approval.id,
            Decision(
                decision="approve",
                reason=(
                    "Within owner-approved one-time campaign plan "
                    + workflow.brief["pilot_plan_hash"]
                ),
            ),
        )


def preview(session, settings):
    campaign, candidates = definition()
    quote = quote_campaign(campaign, load_config("models.json"))
    existing = session.scalar(select(Workflow).where(Workflow.idempotency_key == KEY))
    approval = None
    blockers = []
    if existing:
        plan = existing.brief["pilot_plan"]
        quote = plan["quote"]
        root_id = existing.brief["research_portfolio_id"]
        approval = session.scalar(
            select(Approval)
            .where(
                Approval.kind == "campaign_execution",
                Approval.payload["id"].astext == root_id,
            )
            .order_by(Approval.created_at.desc())
            .limit(1)
        )
        try:
            check_plan(session, existing)
        except DomainError as exc:
            blockers.append(exc.code)
    if not approval or approval.status != "approved":
        blockers.append("owner_budget_approval_required")
    if settings.mode != "LIVE" or not settings.paid_calls_enabled:
        blockers.append("paid_runtime_disabled")
    if not settings.openai_api_key:
        blockers.append("openai_key_not_loaded")
    if settings.api_budget < Decimal(quote["runtime_cap_usd"]):
        blockers.append("runtime_budget_not_authorized")
    if settings.usd_pln_rate != Decimal(quote["fx_rate"]) or not settings.fx_valid_until:
        blockers.append("runtime_fx_not_configured")
    elif datetime.fromisoformat(settings.fx_valid_until) <= session.scalar(select(func.now())):
        blockers.append("runtime_fx_expired")
    from app.product_engine import capabilities

    if not capabilities()["blender"]["available"]:
        blockers.append("blender_not_available")
    from app.models import WorkerHeartbeat

    live_worker = session.scalar(
        select(WorkerHeartbeat.worker_id)
        .where(
            WorkerHeartbeat.mode == "LIVE",
            WorkerHeartbeat.state != "stopped",
            WorkerHeartbeat.seen_at > session.scalar(select(func.now())) - timedelta(seconds=30),
        )
        .limit(1)
    )
    if not live_worker:
        blockers.append("live_worker_not_ready")
    if existing and not existing.brief["pilot_plan"]["sources"]:
        blockers.append("pilot_no_evidence")
    from app.models import BudgetAccount

    for step in quote["steps"]:
        agent = session.get(Agent, step["agent_id"])
        route = session.get(ModelRoute, f"{step['agent_id']}.openai.{step['complexity']}")
        if not route or not route.enabled:
            blockers.append("model_routes_disabled")
        expected = load_config("models.json")["models"][step["profile"]]
        if route and (
            route.model != step["model"]
            or route.max_input_tokens < step["max_input_tokens"]
            or route.max_output_tokens < step["max_output_tokens"]
            or route.price_valid_until <= session.scalar(select(func.now()))
            or any(
                getattr(route, field) != Decimal(expected[key])
                for field, key in (
                    ("input_per_million", "input"),
                    ("output_per_million", "output"),
                    ("cached_input_per_million", "cached"),
                )
            )
        ):
            blockers.append("model_configuration_requires_review")
        upper = Decimal(step["upper_per_job_usd"])
        if not agent or agent.task_limit_usd < upper:
            blockers.append("agent_limits_not_authorized")
    for key in ["system"] + sorted({"agent:" + s["agent_id"] for s in quote["steps"]}):
        account = session.get(BudgetAccount, key)
        if not account or account.blocked or account.limit_usd < Decimal(quote["runtime_cap_usd"]):
            blockers.append("shared_budget_not_authorized")
    return {
        "profile": PROFILE,
        "title": "Pilot API E2E 001",
        "quote": quote,
        "targets": campaign["targets"],
        "candidates": candidates,
        "publication": "forbidden",
        "constraints": campaign["constraints"],
        "workflow_id": str(existing.id) if existing else None,
        "workflow_status": existing.status if existing else "not_prepared",
        "plan_hash": existing.brief["pilot_plan_hash"] if existing else None,
        "approval_id": str(approval.id) if approval else None,
        "approval_status": approval.status if approval else "not_requested",
        "source_count": len(existing.brief["pilot_plan"]["sources"]) if existing else None,
        "sources": existing.brief["pilot_plan"]["sources"] if existing else [],
        "blockers": sorted(set(blockers)),
        "can_start": bool(existing and existing.status == "paused" and not blockers),
    }


def prepare(session, settings):
    from app.campaign import review_sources
    from app.campaign_policy import request_activation
    from app.research_contracts import PortfolioCreate
    from app.research_engine import create_portfolio
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import create_workflow

    session.execute(select(func.pg_advisory_xact_lock(7349910042)))
    existing = session.scalar(select(Workflow).where(Workflow.idempotency_key == KEY))
    if existing:
        return preview(session, settings)
    campaign, candidates = definition()
    quote = quote_campaign(campaign, load_config("models.json"))
    sources = []
    for candidate in candidates:
        rows = session.scalars(
            select(SourceObservation)
            .where(
                SourceObservation.niche == candidate["niche"],
                SourceObservation.expires_at > func.now(),
            )
            .order_by(SourceObservation.retrieved_at.desc())
            .limit(40)
        ).all()
        eligible, _ = review_sources(candidates, [source_snapshot(row) for row in rows])
        sources.extend(eligible[:4])
    plan = {"quote": quote, "pins": pins(session), "sources": sources, "candidates": candidates}
    root = create_portfolio(
        session,
        PortfolioCreate.model_validate(
            {
                "title": "Pilot API E2E 001 — private draft",
                "seeds": [{"query": c["query"], "category": "utility_3d"} for c in candidates],
                "adapters": ["owner_import"],
                "max_requests": 1,
                "deadline_hours": 6,
                "targets": campaign["targets"],
                "execution": {
                    "provider": "openai",
                    "max_cost_usd": quote["runtime_cap_usd"],
                    "max_job_cost_usd": str(
                        max(Decimal(s["upper_per_job_usd"]) for s in quote["steps"])
                    ),
                    "max_jobs": quote["maximum_model_requests"],
                },
            }
        ),
        KEY,
    )
    root.deadline = min(root.deadline, datetime.fromisoformat(quote["quote_expires_at"]))
    root.status = "analyzing"
    workflow = create_workflow(
        session,
        WorkflowCreate(
            title="Pilot API E2E 001",
            niches=[c["niche"] for c in candidates],
            provider="openai",
            max_cost_usd=Decimal(quote["runtime_cap_usd"]),
            max_steps=12,
            deadline_hours=6,
            orchestration="legacy",
            max_revision_rounds=0,
        ),
        KEY,
    )
    workflow.status = "paused"
    workflow.deadline = root.deadline
    workflow.brief = {
        **workflow.brief,
        "pilot_profile": PROFILE,
        "pilot_plan": plan,
        "pilot_plan_hash": digest(plan),
        "research_portfolio_id": str(root.id),
    }
    root.state = {
        **root.state,
        "private_pilot_plan_hash": digest(plan),
        "private_pilot_workflow_id": str(workflow.id),
        "private_pilot_quote": quote,
    }
    request_activation(session, root)
    audit(
        session,
        "campaign.pilot_prepared",
        workflow.id,
        actor="owner",
        details={"plan_hash": digest(plan), "publication": False},
    )
    session.flush()
    return preview(session, settings)


def router(factory, settings, owner):
    api = APIRouter(prefix="/campaign-pilot")

    @api.get("")
    def read():
        with factory() as session:
            return preview(session, settings)

    @api.post("/prepare", dependencies=[Depends(owner)])
    def create():
        with factory.begin() as session:
            return prepare(session, settings)

    @api.post("/start", dependencies=[Depends(owner)])
    def start():
        with factory.begin() as session:
            session.execute(select(func.pg_advisory_xact_lock(7349910042)))
            status = preview(session, settings)
            if not status["can_start"]:
                raise DomainError("pilot_not_ready_or_not_authorized", 403)
            workflow = session.get(Workflow, uuid.UUID(status["workflow_id"]), with_for_update=True)
            if workflow.brief.get("pilot_started_at"):
                raise DomainError("pilot_already_started", 409)
            from app.campaign_policy import check_scope, portfolio

            check_scope(session, portfolio(session, workflow.brief["research_portfolio_id"]))
            workflow.status = "running"
            workflow.brief = {
                **workflow.brief,
                "pilot_started_at": session.scalar(select(func.now())).isoformat(),
            }
            audit(session, "campaign.pilot_started", workflow.id, actor="owner")
            return {"workflow_id": str(workflow.id), "status": workflow.status}

    @api.post("/refresh", dependencies=[Depends(owner)])
    def refresh():
        from app.campaign_policy import portfolio
        from app.models import Job

        with factory.begin() as session:
            session.execute(select(func.pg_advisory_xact_lock(7349910042)))
            workflow = session.scalar(select(Workflow).where(Workflow.idempotency_key == KEY))
            if workflow:
                root = portfolio(session, workflow.brief["research_portfolio_id"], lock=True)
                count = session.scalar(
                    select(func.count())
                    .select_from(Job)
                    .where(Job.execution_snapshot["campaign"]["id"].astext == str(root.id))
                )
                if workflow.brief.get("pilot_started_at") or count:
                    raise DomainError("started_pilot_cannot_be_reprepared", 403)
                for approval in session.scalars(
                    select(Approval).where(
                        Approval.kind == "campaign_execution",
                        Approval.payload["id"].astext == str(root.id),
                        Approval.status == "pending",
                    )
                ):
                    approval.status = "expired"
                root.status, workflow.status = "stopped", "stopped"
                root.idempotency_key = KEY + ":superseded:" + str(root.id)
                workflow.idempotency_key = KEY + ":superseded:" + str(workflow.id)
                audit(session, "campaign.pilot_plan_superseded", workflow.id, actor="owner")
                session.flush()
            return prepare(session, settings)

    return api


def advance(session, workflow, jobs, done, submit):
    """Bounded stage policy inside the existing workflow controller, no new queue."""
    from app.campaign import choose_shortlist, deep_context, financial_context, independent_context

    plan = check_plan(session, workflow)
    if not workflow.brief.get("pilot_started_at"):
        raise DomainError("pilot_not_started_by_owner", 403)
    sources = plan["sources"]
    base = {
        "brief": {
            "scope": "private original product; English; no publication",
            "no_forced_winner": True,
        },
        "niches": workflow.brief["niches"],
        "sources": sources,
    }
    if not sources:
        workflow.status, workflow.error_code = "stopped", "pilot_no_evidence"
        return
    if "research_extract" not in done:
        submit("research_extract", base)
        return
    shortlist = choose_shortlist(done["research_extract"].get("findings", []), plan["candidates"])
    valid_ids = {row["id"] for row in sources}
    shortlist = [f for f in shortlist if set(f["evidence_ids"]) <= valid_ids]
    if not shortlist:
        workflow.status, workflow.error_code = "stopped", "pilot_insufficient_evidence"
        return
    # A model score orders only evidence-backed hypotheses, never proves demand.
    shortlist.sort(
        key=lambda finding: (
            finding.get("score") is None,
            -(finding.get("score") or 0),
            -len(set(finding["evidence_ids"])),
            finding["niche"],
        )
    )
    selected = shortlist[0]
    evidence = [row for row in sources if row["niche"] == selected["niche"]]
    if "research" not in done:
        submit("research", {**deep_context(selected, evidence), "sources": evidence})
        return
    findings = done["research"].get("findings", [])[:1]
    if not findings or findings[0]["niche"] != selected["niche"]:
        workflow.status, workflow.error_code = "stopped", "pilot_analysis_not_supported"
        return
    if "finance" not in done:
        submit("finance", financial_context(str(workflow.id), findings, evidence))
        return
    shared = independent_context(str(workflow.id), findings, evidence, done["finance"])
    shared["brief"]["scope"] = "Assess one private original product; do not force a winner"
    if not {"manager", "reviewer"} <= done.keys():
        submit("manager", shared)
        submit("reviewer", shared)
        return
    if any(
        done[role].get("recommendation") != "proceed" or done[role].get("blockers")
        for role in ("manager", "reviewer")
    ) or done["finance"].get("decision") not in {"viable", "conditional"}:
        workflow.status, workflow.error_code = "stopped", "pilot_more_research_required"
        return
    if workflow.gate_approval_id is None:
        approval = Approval(
            id=uuid.uuid4(),
            kind="workflow_product",
            expires_at=workflow.deadline,
            payload={
                "workflow_id": str(workflow.id),
                "manager_job": str(jobs["manager"].id),
                "reviewer_job": str(jobs["reviewer"].id),
                "scope": "one private product; no revisions, spending or publication",
            },
        )
        session.add(approval)
        workflow.gate_approval_id, workflow.status = approval.id, "waiting_approval"
        return
    gate = session.get(Approval, workflow.gate_approval_id)
    if gate.status != "approved" or gate.expires_at <= session.scalar(select(func.now())):
        raise DomainError("product_approval_required", 403)
    if "product" not in done:
        generation = {
            "selection": "auto",
            "requirements": {
                "category": "utility_3d",
                "deliverables": ["stl", "glb", "png"],
                "render": True,
                "preferred_adapters": ["blender"],
                "max_adapters": 1,
            },
            "design_brief": {
                "goal": "Original useful printable product for " + selected["niche"],
                "customer": selected["customer"][:300],
                "constraints": [
                    "No copied designs; simple printable geometry",
                    "No safety-critical, electrical or load-bearing applications",
                ],
                "checks": {"watertight": True, "min_volume_mm3": 1},
                "allowed_adapters": ["blender"],
                "max_revision_rounds": 0,
            },
        }
        submit("product", {**shared, "generation": generation})
        return
    artifact = session.scalar(select(Artifact).where(Artifact.job_id == jobs["product"].id))
    if artifact is None:
        raise DomainError("pilot_artifact_missing")
    product = {
        "product": done["product"],
        "artifact_id": str(artifact.id),
        "artifact_qa": artifact.qa,
    }
    if "quality" not in done:
        submit("quality", {**shared, **product})
    elif (
        not artifact.qa.get("passed")
        or done["quality"].get("verdict") != "pass"
        or any(i["severity"] in {"critical", "major"} for i in done["quality"].get("issues", []))
    ):
        workflow.status, workflow.error_code = "stopped", "pilot_quality_failed"
    elif "product_review" not in done:
        submit(
            "product_review",
            {
                **shared,
                **product,
                "quality": done["quality"],
                "instruction": (
                    "Independent final review of the stored product and QA. "
                    "Reject unsupported claims."
                ),
            },
        )
    elif done["product_review"].get("recommendation") != "proceed" or done["product_review"].get(
        "blockers"
    ):
        workflow.status, workflow.error_code = "stopped", "pilot_reviewer_veto"
    elif "marketing" not in done:
        submit(
            "marketing",
            {
                **shared,
                **product,
                "quality": done["quality"],
                "review": done["product_review"],
                "instruction": (
                    "Prepare a private English sales offer. No publication or claims of proven "
                    "sales. Price USD 9 is an unvalidated hypothesis; fees and rights need review."
                ),
            },
        )
    else:
        from app.commerce_contracts import OfferCreate, PricingInput
        from app.commerce_engine import create_offer

        marketing = done["marketing"]
        offer = create_offer(
            session,
            OfferCreate(
                artifact_id=artifact.id,
                category="utility_3d",
                title=marketing["title"][:140],
                customer=selected["customer"][:200],
                use_case=marketing["description"][:1000],
                license_text=(
                    "Draft personal-use license; owner legal review required before publication."
                ),
                rights_note=(
                    "Original declarative design; third-party rights not independently cleared."
                ),
                ai_disclosure="AI-assisted design and copy; private unvalidated draft.",
                keywords=[value[:20] for value in marketing["keywords"][:13] if value.strip()],
                evidence_ids=[row["id"] for row in evidence],
                pricing=PricingInput(candidate_prices=[Decimal("9.00")]),
            ),
            f"pilot-offer:{workflow.id}",
        )
        workflow.brief = {**workflow.brief, "offer_id": str(offer.id)}
        workflow.status = "completed"
        audit(
            session,
            "workflow.completed",
            workflow.id,
            actor="worker",
            details={"simulation": False, "publication": False},
        )
