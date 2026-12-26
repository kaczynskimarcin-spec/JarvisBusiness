import copy
import hashlib
import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, structured_schema
from app.budget import ensure_account, reserve, settle, usage_cost
from app.capabilities import CORE_TOOLS, execution_profile, fingerprint, load_config
from app.errors import DomainError
from app.model_router import choose_route
from app.models import Agent, Approval, BudgetReservation, CostEntry, Job, PromptVersion
from app.prompt_bundle import RUNTIME_INSTRUCTIONS
from app.registry import audit, get_agent


def enqueue_agent(
    session,
    request: AgentJobCreate,
    key,
    settings,
    *,
    evaluation_prompt=None,
    team_task=None,
    evaluation_deadline=None,
    campaign_id=None,
    authorized_pilot=False,
):
    from app.tools import validate_tools

    # Preserve hashes of pre-extension requests when the new optional requirements are unused.
    omitted_defaults = {
        name
        for name in ("required_competencies", "required_model_capabilities", "minimum_quality")
        if not getattr(request, name)
    }
    if request.change_version_id is None:
        omitted_defaults.update({"change_version_id", "change_variant"})
    if request.max_input_tokens is None:
        omitted_defaults.add("max_input_tokens")
    digest = hashlib.sha256(request.model_dump_json(exclude=omitted_defaults).encode()).hexdigest()
    # Transaction-scoped advisory lock serializes submissions before creating associated rows.
    session.execute(
        select(
            func.pg_advisory_xact_lock(
                int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], signed=True)
            )
        )
    )
    existing = session.scalar(select(Job).where(Job.idempotency_key == key))
    if existing:
        if existing.request_hash != digest:
            raise DomainError("idempotency_conflict")
        from app.campaign_policy import portfolio, resolve

        expected_campaign = resolve(session, request, campaign_id)
        recorded = (existing.execution_snapshot or {}).get("campaign", {}).get("id")
        if expected_campaign and recorded != str(expected_campaign):
            old_root = portfolio(session, expected_campaign)
            legacy_mock = (
                not recorded
                and "execution" not in old_root.state
                and (existing.execution_snapshot or {}).get("route", {}).get("provider") == "mock"
            )
            if not legacy_mock:
                raise DomainError("idempotency_campaign_conflict", 409)
        return existing, False
    agent = get_agent(session, request.agent_id)
    if request.workflow_id and team_task is None:
        from app.models import Workflow

        try:
            workflow = session.get(Workflow, uuid.UUID(request.workflow_id))
        except ValueError:
            raise DomainError("invalid_workflow_id", 422) from None
        if workflow and workflow.brief.get("orchestration") == "adaptive":
            raise DomainError("team_task_admission_required", 403)
    if not agent.enabled or "ai:invoke" not in agent.permissions:
        raise DomainError("agent_disabled_or_forbidden", 403)
    if request.provider not in agent.allowed_providers:
        raise DomainError("provider_forbidden", 403)
    if request.provider != "mock" and settings.mode == "MOCK":
        raise DomainError("paid_execution_disabled", 403)
    validate_tools(agent, request.tools)
    required = CORE_TOOLS.get(agent.role)
    if required and (
        "tools:invoke" not in agent.permissions or required not in agent.allowed_tools
    ):
        raise DomainError("role_tool_permission_denied", 403)
    tool_profile = execution_profile(
        agent,
        team_task.specification.get("tool_choices") if team_task else None,
        task_kind=team_task.kind if team_task else None,
    )
    from app.learning_changes import bundle

    changes = bundle(session, agent.id, request.change_version_id, request.change_variant)
    if changes.get("tools") and not (
        team_task and (team_task.phase == "initial_assessment" or team_task.kind == "communication")
    ):
        from app.capabilities import select_tools

        tool_profile["selected_tools"] = select_tools(
            agent,
            changes["tools"]["patch"]["preferred_tools"],
            task_kind=team_task.kind if team_task else None,
        )
    if team_task and team_task.phase == "initial_assessment":
        tool_profile["selected_tools"] = []
    prompt_id = evaluation_prompt or agent.active_prompt_id
    prompt = session.get(PromptVersion, prompt_id) if prompt_id else None
    if prompt is not None and prompt.agent_id != agent.id:
        raise DomainError("prompt_agent_mismatch", 403)
    if prompt is None:
        raise DomainError("active_prompt_required")
    from pydantic import ValidationError

    from app.models import AgentMemory
    from app.role_inputs import INPUT_CONTRACTS

    input_contract = INPUT_CONTRACTS.get(agent.role)
    production_plan, production_hash, product_parent = None, None, None
    visual_input = None
    if input_contract and evaluation_prompt is None:
        try:
            context = json.loads(request.text)
            input_contract.model_validate(context)
        except ValidationError as exc:
            fields = {
                name for contract in INPUT_CONTRACTS.values() for name in contract.model_fields
            }
            error = DomainError("invalid_role_input", 422)
            error.input_validation = {
                "role": agent.role,
                "errors": [
                    {
                        "type": item["type"],
                        "location": [
                            part if isinstance(part, int) or part in fields else "<field>"
                            for part in item["loc"][:8]
                        ],
                    }
                    for item in exc.errors(
                        include_input=False, include_context=False, include_url=False
                    )[:8]
                ],
            }
            raise error from None
        except ValueError:
            raise DomainError("invalid_role_input", 422) from None
        # Memory is host-owned data. Caller-supplied memory never grants prior evidence.
        context.pop("agent_memory", None)
        context.pop("coordination", None)
        context.pop("shared_experience", None)
        context.pop("learning_analysis", None)
        context.pop("production_options", None)
        context.pop("production_plan", None)
        context.pop("visual_context", None)
        if team_task is not None:
            from app.collaboration import enrich_input
            from app.models import Workflow

            workflow = session.get(Workflow, team_task.workflow_id)
            if (
                not workflow
                or workflow.brief.get("orchestration") != "adaptive"
                or str(workflow.id) != request.workflow_id
                or team_task.agent_id != agent.id
                or team_task.job_id is not None
            ):
                raise DomainError("invalid_team_task_admission", 403)
            context = enrich_input(session, workflow, team_task, context, agent)
        if agent.role == "product_creator" and not (
            team_task and team_task.kind == "communication"
        ):
            from app.product_engine import engine_fingerprint, plan_production, production_options
            from app.product_storage import parent_snapshot

            production_hash = engine_fingerprint()
            context["production_options"] = production_options()
            requested = context.get("generation") or context.get("brief", {}).get("generation")
            if requested:
                from app.product_specs import ProductSpec

                if not ProductSpec.model_validate(requested).design_brief:
                    production_plan = plan_production(requested)
                    context["production_plan"] = {
                        key: production_plan[key] for key in ("id", "resolved", "selection")
                    }
            if context.get("parent_artifact_id"):
                try:
                    product_parent = parent_snapshot(
                        session, context["parent_artifact_id"], request.provider == "mock"
                    )
                    from app.products import quality_context

                    previous, report = quality_context(
                        session, uuid.UUID(context["parent_artifact_id"])
                    )
                    context["feedback"] = {
                        **context.get("feedback", {}),
                        "observed_product": previous,
                        "observed_validation": report,
                    }
                except ValueError:
                    raise DomainError("invalid_parent_artifact_id", 422) from None
        if agent.role == "quality" and context.get("artifact_id"):
            from app.products import quality_context

            try:
                context["product"], context["artifact_qa"] = quality_context(
                    session, uuid.UUID(context["artifact_id"])
                )
                from app.visual_quality import prepare_visual, visual_context

                visual_input = prepare_visual(session, context["artifact_id"])
                context["visual_context"] = visual_context(visual_input)
                if (
                    request.provider != "mock"
                    and visual_input["required"]
                    and (
                        not visual_input["images"]
                        or visual_input.get("missing_visual_targets")
                        or visual_input.get("truncated")
                    )
                ):
                    raise DomainError("visual_artifact_views_unavailable", 422)
            except ValueError:
                raise DomainError("invalid_artifact_id", 422) from None
        # First decisions deliberately have no cross-run memory to prevent anchoring.
        if (
            agent.role not in {"manager", "independent_reviewer"}
            and "tools:invoke" in agent.permissions
            and "memory.read" in agent.allowed_tools
            and "memory.read" in tool_profile["selected_tools"]
        ):
            memory_query = select(AgentMemory).where(
                AgentMemory.agent_id == agent.id,
                AgentMemory.content["evaluation"].as_boolean().is_distinct_from(True),
            )
            if request.provider != "mock":
                memory_query = memory_query.where(
                    AgentMemory.content["result"]["simulation"].as_boolean().is_(False)
                )
            memories = session.scalars(
                memory_query.order_by(AgentMemory.created_at.desc(), AgentMemory.id.desc()).limit(2)
            ).all()
            context["agent_memory"] = [
                {
                    "id": str(row.id),
                    "prompt_id": row.content.get("prompt_id"),
                    "result_excerpt": json.dumps(row.content.get("result"), ensure_ascii=False)[
                        :500
                    ],
                    "historical_untrusted_context": True,
                }
                for row in memories
            ]
            if "shared_experience" not in context:
                from app.team_memory import experiences

                context["shared_experience"] = experiences(
                    session,
                    agent_id=agent.id,
                    workflow_id=uuid.UUID(request.workflow_id) if request.workflow_id else None,
                    simulation_only=request.provider == "mock",
                    include_simulated=request.provider == "mock",
                    include_hypotheses=agent.role == "learning",
                    limit=2,
                )
        if (
            agent.role == "learning"
            and "tools:invoke" in agent.permissions
            and "memory.read" in agent.allowed_tools
            and "memory.read" in tool_profile["selected_tools"]
        ):
            from app.learning_analysis import compact_analysis, team_analysis

            context["learning_analysis"] = compact_analysis(
                team_analysis(
                    session,
                    simulation=request.provider == "mock"
                    or bool(context.get("brief", {}).get("integration_test")),
                    campaign_review_ids=context.get("brief", {}).get("learning_report_ids", [])
                    if context.get("coordination", {}).get("phase") == "initial_learning"
                    else (),
                )
            )
            from app.commerce_feedback import learning_sources

            selected_reports = context.get("brief", {}).get("learning_report_ids", [])
            if context.get("coordination", {}).get("phase") == "initial_learning" and {
                item["report_id"] for item in context["learning_analysis"]["campaign_reviews"]
            } != set(selected_reports):
                raise DomainError("selected_learning_reports_unavailable", 409)

            linked_sources = learning_sources(session, request.stage)
            context["learning_analysis"]["source_jobs"] = list(
                {
                    item["id"]: item
                    for item in context["learning_analysis"]["source_jobs"] + linked_sources
                }.values()
            )
            # Canonical analysis replaces duplicate ad hoc histories; feedback stays separate.
            context["history"] = {}
            context["execution_history"] = []
            context["execution_measurements"] = []
            context["history_limited"] = True
        request = request.model_copy(update={"text": json.dumps(context, ensure_ascii=False)})
    effective_instructions = prompt.content + RUNTIME_INSTRUCTIONS.get(agent.role, "")
    policy_hash = None
    if team_task is not None:
        from app.collaboration_contracts import POLICY, POLICY_VERSION

        effective_instructions += "\n\n" + POLICY
        policy_hash = hashlib.sha256(POLICY.encode()).hexdigest()
    from types import SimpleNamespace

    from app.product_response import POLICY as DESIGN_POLICY
    from app.product_response import DesignProductOutput, response_contract

    response_model = response_contract(agent.role, request.text)
    if response_model is DesignProductOutput:
        effective_instructions += DESIGN_POLICY
    output_schema = response_model.model_json_schema()

    def select_route(candidate):
        from app.agent_schemas import evidence_bound_schema

        return choose_route(
            session,
            agent,
            candidate,
            SimpleNamespace(content=effective_instructions, id=prompt.id),
            evidence_bound_schema(output_schema, candidate.text),
            visual=visual_input,
            task_phase=team_task.phase if team_task else None,
        )

    omitted_context = []
    try:
        route = select_route(request)
    except DomainError as exc:
        if exc.code != "no_affordable_route" or (
            team_task is not None and team_task.phase == "initial_assessment"
        ):
            raise
        from app.collaboration import optional_context_variants

        for candidate, omitted in optional_context_variants(context):
            compact_request = request.model_copy(
                update={
                    "text": json.dumps(candidate, ensure_ascii=False),
                }
            )
            try:
                route = select_route(compact_request)
            except DomainError as compact_error:
                if compact_error.code != "no_affordable_route":
                    raise
            else:
                request, omitted_context = compact_request, omitted
                break
        else:
            raise exc
    from app.campaign_policy import admit, resolve

    campaign_id = resolve(session, request, campaign_id)
    if campaign_id and not authorized_pilot:
        from app.campaign_policy import portfolio

        if portfolio(session, campaign_id).state.get("private_pilot_plan_hash"):
            raise DomainError("pilot_jobs_require_workflow_controller", 403)
    campaign_scope = admit(session, campaign_id, request) if campaign_id else None
    from app.learning_changes import admit_pilot

    admit_pilot(session, request.change_version_id, request, key)
    snapshot = {
        "agent_id": agent.id,
        "role": agent.role,
        "policy_revision": agent.policy_revision,
        "prompt_id": str(prompt.id),
        "instruction_version": str(prompt.version),
        "instruction_hash": hashlib.sha256(effective_instructions.encode()).hexdigest(),
        "output_schema_hash": fingerprint(structured_schema(output_schema)),
        "instructions": effective_instructions,
        "route": route,
        "tools": [tool.model_dump() for tool in request.tools],
        "allowed_tools": agent.allowed_tools,
        "capabilities": tool_profile,
        "production_plan": production_plan,
        "product_engine_hash": production_hash,
        "product_parent": product_parent,
        "permissions": agent.permissions,
        "workflow_id": request.workflow_id,
        "stage": request.stage,
        "evaluation": evaluation_prompt is not None,
        "evaluation_deadline": evaluation_deadline.isoformat() if evaluation_deadline else None,
        "omitted_context": omitted_context,
        "change_versions": changes,
        "change_pilot": {"id": str(request.change_version_id), "variant": request.change_variant}
        if request.change_version_id
        else None,
    }
    if campaign_scope:
        snapshot["campaign"] = campaign_scope
    if request.workflow_id:
        from app.models import Workflow

        workflow_configuration = session.get(Workflow, uuid.UUID(request.workflow_id))
        if workflow_configuration:
            snapshot["integration_test"] = bool(
                workflow_configuration.brief.get("integration_test")
            )
            snapshot["workflow_change_versions"] = workflow_configuration.brief.get(
                "change_versions", {}
            )
            if workflow_configuration.brief.get("change_version_id"):
                snapshot["workflow_change_pilot"] = {
                    "id": workflow_configuration.brief["change_version_id"],
                    "variant": workflow_configuration.brief.get("change_variant", "candidate"),
                }
    if visual_input:
        snapshot["visual_input"] = visual_input
    if team_task is not None:
        snapshot.update(
            team_task_id=str(team_task.id),
            team_phase=team_task.phase,
            base_instruction_hash=prompt.content_hash,
            coordination_policy_version=POLICY_VERSION,
            coordination_policy_hash=policy_hash,
            omitted_context=omitted_context,
        )
    if (
        campaign_scope
        and not snapshot["evaluation"]
        and not snapshot.get("change_pilot")
        and not snapshot.get("workflow_change_pilot")
    ):
        from app.campaign_policy import policy, portfolio

        if policy(portfolio(session, campaign_scope["id"])).autonomous:
            snapshot["campaign_autonomy"] = True
            snapshot["integrity_hash"] = fingerprint({"snapshot": snapshot, "text": request.text})
    job = Job(
        id=uuid.uuid4(),
        kind="agent.execute",
        agent_id=agent.id,
        idempotency_key=key,
        request_hash=digest,
        execution_snapshot=snapshot,
        payload={"text": request.text},
        status="queued",
        max_attempts=request.max_attempts,
        timeout_seconds=request.timeout_seconds,
    )
    session.add(job)
    session.flush()
    if agent.role == "learning" and not snapshot["evaluation"]:
        from app.learning_memory import reserve_campaign_reviews

        reserve_campaign_reviews(session, job, json.loads(request.text))
    ensure_account(session, "system")
    ensure_account(session, f"agent:{agent.id}")
    ensure_account(session, f"job:{job.id}", min(request.max_cost_usd, agent.task_limit_usd))
    if request.provider == "openai" and not snapshot.get("campaign_autonomy"):
        approval = Approval(
            id=uuid.uuid4(),
            kind="job_execution",
            job_id=job.id,
            payload={
                "snapshot_hash": hashlib.sha256(
                    json.dumps(snapshot, sort_keys=True).encode()
                ).hexdigest(),
                "max_cost_usd": str(request.max_cost_usd),
                "request_hash": digest,
                "provider": route["provider"],
                "model": route["model"],
                "agent_id": agent.id,
                "prompt_id": str(prompt.id),
                "instruction_version": prompt.version,
                "max_output_tokens": route["max_output_tokens"],
                "price_valid_until": route["price_valid_until"],
            },
            expires_at=session.scalar(select(func.now()))
            + timedelta(seconds=request.approval_ttl_seconds),
        )
        job.status, job.approval_id = "waiting_approval", approval.id
        session.add(approval)
    audit(
        session,
        "agent_job.created",
        job.id,
        actor="caller",
        job_id=job.id,
        details={
            "agent_id": agent.id,
            "provider": route["provider"],
            "model": route["model"],
            "instruction_version": str(prompt.version),
            "reservation_usd": route["reservation_usd"],
        },
    )
    return job, True


def validate_execution(session, job, settings, *, paid_dispatch=False):
    from app.agent_schemas import ToolInvocation
    from app.tools import validate_tools

    snapshot = job.execution_snapshot
    from app.campaign_policy import validate_job

    validate_job(session, job)
    from app.visual_quality import validate_visual

    validate_visual(session, snapshot)
    if snapshot.get("evaluation_deadline") and datetime.fromisoformat(
        snapshot["evaluation_deadline"]
    ) <= session.scalar(select(func.now())):
        raise DomainError("evaluation_deadline", 403)
    if snapshot.get("team_task_id"):
        from app.collaboration import validate_task_execution

        validate_task_execution(session, job)
    agent = session.get(Agent, job.agent_id)
    if (
        agent is None
        or not agent.enabled
        or "ai:invoke" not in agent.permissions
        or agent.policy_revision != snapshot["policy_revision"]
    ):
        raise DomainError("agent_policy_changed", 403)
    validate_tools(agent, [ToolInvocation.model_validate(x) for x in snapshot["tools"]])
    if snapshot.get("capabilities"):
        profile = snapshot["capabilities"]
        if profile["registry_hash"] != fingerprint(load_config("capabilities.json")):
            raise DomainError("capability_registry_changed", 403)
        from app.capabilities import select_tools

        select_tools(agent, profile["selected_tools"], task_kind=profile.get("task_kind"))
    route = snapshot["route"]
    from app.routing_baseline import enforce_routing_model

    enforce_routing_model(route)
    from app.product_response import response_contract

    current_schema = fingerprint(
        structured_schema(
            response_contract(snapshot["role"], job.payload["text"]).model_json_schema()
        )
    )
    if snapshot.get("output_schema_hash") != current_schema and (
        route["provider"] != "mock" or snapshot.get("output_schema_hash") is not None
    ):
        raise DomainError("output_contract_changed_new_approval_required", 403)
    if snapshot.get("product_engine_hash"):
        from app.product_engine import engine_fingerprint, validate_plan

        if snapshot["product_engine_hash"] != engine_fingerprint():
            raise DomainError("product_engine_changed", 403)
        if snapshot.get("production_plan"):
            validate_plan(snapshot["production_plan"])
    if route.get("decision"):
        from app.model_router import policy_fingerprint

        if route["decision"]["policy_hash"] != policy_fingerprint(session):
            raise DomainError("routing_policy_changed", 403)
    from app.learning_changes import validate_bundle

    validate_bundle(session, job)
    from app.models import ModelRoute

    current_route = session.get(ModelRoute, route["id"])
    if not current_route or not current_route.enabled or current_route.model != route["model"]:
        raise DomainError("route_disabled_or_changed", 403)
    if route["provider"] not in agent.allowed_providers:
        raise DomainError("provider_forbidden", 403)
    if route["provider"] == "openai":
        now = session.scalar(select(func.now()))
        if not snapshot.get("campaign_autonomy"):
            approval = session.get(Approval, job.approval_id) if job.approval_id else None
            if not approval or approval.status != "approved" or approval.expires_at <= now:
                raise DomainError("paid_approval_required", 403)
            expected = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
            if expected != approval.payload["snapshot_hash"]:
                raise DomainError("approval_snapshot_changed", 403)
            if job.request_hash != approval.payload["request_hash"]:
                raise DomainError("approval_input_changed", 403)
        if datetime.fromisoformat(route["price_valid_until"]) <= now:
            raise DomainError("price_expired")
        if paid_dispatch and not (
            settings.mode == "LIVE" and settings.paid_calls_enabled and settings.openai_api_key
        ):
            raise DomainError("paid_execution_disabled", 403)
        if paid_dispatch:
            if settings.usd_pln_rate <= 0 or not settings.fx_valid_until:
                raise DomainError("verified_fx_required")
            try:
                expiry = datetime.fromisoformat(settings.fx_valid_until)
                valid = expiry.tzinfo is not None and expiry > now
            except ValueError:
                valid = False
            if not valid:
                raise DomainError("fx_expired")
            from app.models import BudgetAccount

            account = session.get(BudgetAccount, "system")
            conservative_cap = Decimal(settings.pilot_limit_pln) / (
                settings.usd_pln_rate * Decimal("1.10")
            )
            if account.spent_usd + account.held_usd > conservative_cap:
                raise DomainError("pilot_pln_limit_exceeded")


def prepare_run(session, job, run, settings):
    validate_execution(session, job, settings)
    snapshot = job.execution_snapshot
    if snapshot.get("campaign"):
        remaining = (
            datetime.fromisoformat(snapshot["campaign"]["deadline"])
            - session.scalar(select(func.now()))
        ).total_seconds()
        job.timeout_seconds = min(float(job.timeout_seconds), max(0.2, remaining))
    if snapshot.get("evaluation_deadline"):
        remaining = (
            datetime.fromisoformat(snapshot["evaluation_deadline"])
            - session.scalar(select(func.now()))
        ).total_seconds()
        job.timeout_seconds = min(float(job.timeout_seconds), max(0.2, remaining))
    run.agent_id, run.prompt_id = job.agent_id, uuid.UUID(snapshot["prompt_id"])
    run.instruction_version, run.instruction_hash = (
        snapshot["instruction_version"],
        snapshot["instruction_hash"],
    )
    run.provider, run.model = snapshot["route"]["provider"], snapshot["route"]["model"]
    session.flush()
    reserve(
        session, job, run.id, Decimal(snapshot["route"]["reservation_usd"]), settings.api_budget
    )


def dispatch(factory, claim, settings):
    if claim.kind != "agent.execute" or claim.snapshot["route"]["provider"] == "mock":
        return
    with factory.begin() as session:
        job = session.scalar(select(Job).where(Job.id == claim.job_id).with_for_update())
        if (
            job.status != "running"
            or job.active_run_id != claim.run_id
            or job.lease_until <= session.scalar(select(func.now()))
        ):
            raise DomainError("stale_attempt")
        validate_execution(session, job, settings, paid_dispatch=True)
        session.get(BudgetReservation, claim.run_id).call_started = True
        audit(session, "provider.dispatch_started", claim.run_id, actor="worker", job_id=job.id)


def settle_run(session, job, run, outcome):
    reservation = session.get(BudgetReservation, run.id)
    if reservation is None:
        return None
    usage = outcome.get("usage", {})
    billing = outcome.get("billing", "unknown" if reservation.call_started else "not_sent")
    actual = None if billing == "unknown" else Decimal("0")
    if billing == "known":
        try:
            actual = usage_cost(job.execution_snapshot, usage)
        except (KeyError, TypeError, ValueError, DomainError):
            actual = None
    breached = settle(session, reservation, actual)
    run.usage = usage
    if outcome.get("adapter_seconds") is not None:
        run.usage = {
            **usage,
            "adapter_seconds": outcome["adapter_seconds"],
            "provider_status": outcome.get("provider_status"),
        }
    if outcome.get("provider_diagnostics"):
        run.usage = {**run.usage, "provider_diagnostics": outcome["provider_diagnostics"]}
        if outcome.get("error_code") == "invalid_structured_output":
            audit(
                session,
                "provider.validation_failed",
                run.id,
                actor="worker",
                job_id=job.id,
                details=outcome["provider_diagnostics"],
            )
    run.provider_response_id = outcome.get("response_id")
    if outcome.get("resolved_model"):
        run.model = outcome["resolved_model"]
    # Keep provider billing evidence independent of in-place host result enrichment.
    run.result = copy.deepcopy(outcome.get("result"))
    session.add(
        CostEntry(
            run_id=run.id,
            amount=actual,
            currency="USD",
            usage=usage,
            state="uncertain" if actual is None else "known",
        )
    )
    if actual is None or breached:
        outcome.update(
            status="failed",
            retryable=False,
            error_code="cost_uncertain" if actual is None else "budget_overrun",
        )
    return reservation
