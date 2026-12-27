import hashlib
import json
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.agent_schemas import structured_schema
from app.budget import money
from app.capabilities import fingerprint, load_config, validate_competencies
from app.errors import DomainError
from app.models import Job, ModelRoute


def policy_fingerprint(session=None):
    if session is not None:
        from app.learning_changes import scope_hash

        return scope_hash(session, "routing")
    return fingerprint(
        {
            "policy": load_config("routing_policy.json"),
            "models": load_config("models.json"),
            "capabilities": load_config("capabilities.json"),
        }
    )


def measured_quality(session, agent, provider, prompt_id, complexity, since, **cohort):
    from app.model_measurements import quality_by_model

    return quality_by_model(session, agent, provider, prompt_id, complexity, since, **cohort)


def choose_route(session, agent, request, prompt, output_schema, *, visual=None, task_phase=None):
    from app.routing_baseline import routing_policy

    policy = routing_policy()
    from app.learning_changes import bundle

    changes = bundle(session, agent.id, request.change_version_id, request.change_variant)
    if changes.get("routing"):
        policy["weights"] = changes["routing"]["patch"].get("weights", policy["weights"])
    catalog = load_config("models.json")
    validate_competencies(agent, request.required_competencies)
    complexity = max(request.complexity, policy["role_min_complexity"].get(agent.role, 1))
    from app.routing_baseline import profile_order

    phase = task_phase or "standalone"  # Host-owned TeamTask, never model/source text.
    profiles, preferred = profile_order(
        policy, agent.role, complexity, phase, changes.get("routing", {}).get("patch", {})
    )
    required = set(request.required_competencies) | set(
        load_config("capabilities.json")["roles"].get(agent.role, [])[:1]
    )
    model_capabilities = {"structured_outputs", *request.required_model_capabilities}
    if visual and visual["images"]:
        model_capabilities.add("vision")
    profile_hash = policy_fingerprint(session)
    routes = session.scalars(
        select(ModelRoute).where(
            ModelRoute.enabled.is_(True),
            ModelRoute.role.in_([agent.role, "*"]),
            ModelRoute.provider == request.provider,
            ModelRoute.complexity >= complexity,
        )
    ).all()
    now = session.scalar(select(func.now()))
    observed_quality = measured_quality(
        session,
        agent,
        request.provider,
        prompt.id,
        complexity,
        now - timedelta(days=policy["history_days"]),
        phase=phase,
        instruction_hash=hashlib.sha256(prompt.content.encode()).hexdigest(),
        schema_hash=fingerprint(structured_schema(output_schema)),
    )
    # One finalized observation per job; retries cannot inflate reliability or quality.
    history = session.scalars(
        select(Job)
        .where(
            Job.agent_id == agent.id,
            Job.status.in_(["succeeded", "failed"]),
            Job.created_at >= now - timedelta(days=policy["history_days"]),
            Job.execution_snapshot["route"]["provider"].astext == request.provider,
            Job.execution_snapshot["evaluation"].as_boolean().is_(False),
        )
        .order_by(Job.created_at.desc())
        .limit(policy["history_window"])
    ).all()
    candidates = []
    rejections = Counter()
    if not routes:
        rejections["no_enabled_route"] = 1
    vision_quote_missing = False
    for route in routes:
        vision = None
        if visual and visual["images"] and route.provider != "mock":
            from app.visual_quality import vision_quote

            vision = vision_quote(route.model, now)
            if vision is None:
                vision_quote_missing = True
                rejections["vision_quote"] += 1
                continue
        if request.provider != "mock" and route.price_valid_until <= now:
            rejections["price_expired"] += 1
            continue
        alias, metadata = next(
            ((key, item) for key, item in catalog["models"].items() if item["id"] == route.model),
            (None, {}),
        )
        profile = policy["model_profiles"].get(alias, {})
        if route.provider != "mock" and profiles and alias not in profiles:
            rejections["profile"] += 1
            continue
        if route.provider != "mock" and (
            required - set(profile.get("competencies", []))
            or model_capabilities - set(metadata.get("capabilities", []))
            or profile.get("max_complexity", 0) < complexity
        ):
            rejections["capabilities"] += 1
            continue
        prior = Decimal(str(profile.get("quality_prior", policy["quality_prior"])))
        observed = observed_quality.get(route.model, {})
        measured = observed if observed.get("samples", 0) >= policy["minimum_history"] else {}
        quality = measured.get("score", prior)
        if quality < Decimal(str(request.minimum_quality)):
            rejections["quality"] += 1
            continue
        samples = [
            job
            for job in history
            if job.execution_snapshot["route"]["model"] == route.model
            and job.execution_snapshot.get("prompt_id") == str(prompt.id)
            and job.execution_snapshot["route"].get("decision", {}).get("effective_complexity", 1)
            == complexity
            and job.execution_snapshot["route"]
            .get("decision", {})
            .get("task_phase", job.execution_snapshot.get("team_phase", "standalone"))
            == phase
            and job.execution_snapshot.get("instruction_hash")
            == hashlib.sha256(prompt.content.encode()).hexdigest()
            and job.execution_snapshot.get("output_schema_hash")
            == fingerprint(structured_schema(output_schema))
            # Owner cancellation and pre-dispatch policy failures are not model failures.
            and (
                job.status == "succeeded"
                or job.error_code
                in {"invalid_structured_output", "openai_refusal", "openai_incomplete"}
            )
        ]
        reliability = (
            Decimal(sum(job.status == "succeeded" for job in samples)) / len(samples)
            if len(samples) >= policy["minimum_history"]
            else Decimal("0.5")
        )
        output_limit = min(
            request.max_output_tokens, agent.max_output_tokens, route.max_output_tokens
        )
        # Conservative UTF-8 byte upper bound plus protocol/schema overhead, no truncation.
        size = (
            len(
                json.dumps(
                    {
                        "instructions": prompt.content,
                        "input": request.text,
                        # Mock performs local validation and sends no schema to a model.
                        "schema": structured_schema(output_schema)
                        if route.provider != "mock"
                        else {},
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode()
            )
            + 2048
        )
        image_tokens = len(visual["images"]) * vision["image_tokens_upper_bound"] if vision else 0
        if route.provider == "mock":
            # The deterministic Mock consumes the JSON input only, not instructions/schema
            # or a remote protocol envelope. Retain the same limit on its actual payload.
            size = len(request.text.encode())
        input_limit = min(
            route.max_input_tokens, request.max_input_tokens or route.max_input_tokens
        )
        # The byte count stays the money reservation. As a token count it is about four times
        # too high for JSON and English text, so half of it is still a safe capacity check.
        tokens = size if route.provider == "mock" else size // 2
        if tokens + image_tokens > input_limit:
            rejections["input_limit"] += 1
            continue
        input_upper_bound = size + image_tokens
        upper = money(
            (
                input_upper_bound * route.input_per_million * Decimal("1.25")
                + output_limit * route.output_per_million
            )
            / Decimal(1000000)
        )
        if upper > min(agent.task_limit_usd, request.max_cost_usd):
            rejections["cost_limit"] += 1
            continue
        cost_fraction = (
            upper / min(agent.task_limit_usd, request.max_cost_usd) if upper else Decimal(0)
        )
        weights = policy["weights"]
        score = (
            Decimal(weights["quality"]) * quality
            + Decimal(weights["reliability"]) * reliability
            - Decimal(weights["cost"]) * cost_fraction
        )
        decision = {
            "routing_profile": policy.get("active_profile", "balanced"),
            "integration_test_only": policy.get("active_profile") == "test",
            "policy_version": policy["version"],
            "baseline_version": policy.get("baseline", {}).get("version"),
            "measurement_version": policy.get("measurement_version"),
            "task_phase": phase,
            "preferred_profile": preferred,
            "selected_profile": alias,
            "profile_fallback": route.provider != "mock" and alias != preferred,
            "policy_hash": profile_hash,
            "requested_complexity": request.complexity,
            "effective_complexity": complexity,
            "required_competencies": sorted(required),
            "required_model_capabilities": sorted(model_capabilities),
            "quality": str(quality),
            "quality_basis": "owner_checks_on_reviewed_cases" if measured else "configured_prior",
            "quality_samples": measured.get("samples", 0),
            "observed_quality_samples": observed.get("samples", 0),
            "reliability": str(reliability),
            "history_samples": len(samples),
            "score": str(score),
            "simulation": route.provider == "mock",
        }
        candidates.append(
            (
                profiles.index(alias) if route.provider != "mock" and alias in profiles else 0,
                -score,
                route.role != agent.role,
                upper,
                route.priority,
                route.id,
                route,
                output_limit,
                metadata,
                decision,
                vision,
                input_upper_bound,
                input_limit,
            )
        )
    if not candidates:
        if vision_quote_missing:
            raise DomainError("owner_verified_vision_quote_required", 403)
        error = DomainError("no_affordable_route")
        error.routing_diagnostics = {
            "eligible_routes": len(routes),
            "rejections": dict(rejections),
            "provider": request.provider,
        }
        raise error
    selected = min(candidates, key=lambda row: row[:6])
    (
        _,
        _,
        _,
        estimate,
        _,
        _,
        route,
        output_limit,
        metadata,
        decision,
        vision,
        input_upper_bound,
        input_limit,
    ) = selected
    return {
        "id": route.id,
        "provider": route.provider,
        "model": route.model,
        "complexity": route.complexity,
        "decision": decision,
        "input_per_million": str(route.input_per_million),
        "cached_input_per_million": str(route.cached_input_per_million),
        "output_per_million": str(route.output_per_million),
        "cache_write_30m_per_million": str(route.input_per_million * Decimal("1.25")),
        "cache_write_12h_per_million": str(route.input_per_million * Decimal("2.5")),
        "prompt_cache_options": metadata.get("prompt_cache_options"),
        "max_input_tokens": input_limit,
        "input_upper_bound": input_upper_bound,
        "reservation_basis": "actual_utf8_upper_bound_plus_protocol_and_images_v1",
        "max_output_tokens": output_limit,
        "price_valid_until": route.price_valid_until.isoformat(),
        "reservation_usd": str(estimate),
        "reasoning_effort": policy.get("baseline", {})
        .get("reasoning_effort", {})
        .get(decision["selected_profile"], metadata.get("reasoning_effort")),
        "vision": vision,
        "vision_quote_verified": vision is not None,
    }
