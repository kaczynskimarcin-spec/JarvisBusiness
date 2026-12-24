import json
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.agent_schemas import structured_schema
from app.budget import money
from app.capabilities import fingerprint, load_config, validate_competencies
from app.errors import DomainError
from app.models import Job, LearningProposal, ModelRoute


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


def measured_quality(session, agent, provider, prompt_id, complexity, since):
    """Use existing independently reviewed evaluations, scoped to this prompt and difficulty."""
    if provider == "mock":
        return {}
    reports = session.scalars(
        select(LearningProposal)
        .where(
            LearningProposal.agent_id == agent.id,
            LearningProposal.created_at >= since,
            LearningProposal.review_verdict == "approve",
            LearningProposal.evaluation["automatic"].as_boolean().is_(True),
            LearningProposal.evaluation["simulation"].as_boolean().is_(False),
            LearningProposal.evaluation["status"].astext == "reviewed",
        )
        .order_by(LearningProposal.created_at.desc())
        .limit(5)
    ).all()
    scores = {}
    for report in reports:
        if report.evaluation.get("rolled_back"):
            continue
        grades = report.evaluation.get("grades", [])
        job_ids = {
            uuid.UUID(grade[f"{label}_job_id"])
            for grade in grades
            for label in ("baseline", "candidate")
        }
        jobs = {str(job.id): job for job in session.scalars(select(Job).where(Job.id.in_(job_ids)))}
        for grade in grades:
            for label in ("baseline", "candidate"):
                job = jobs.get(grade[f"{label}_job_id"])
                if not job or job.status != "succeeded":
                    continue
                snapshot = job.execution_snapshot
                route = snapshot["route"]
                if (
                    snapshot.get("prompt_id") != str(prompt_id)
                    or route["provider"] != provider
                    or route.get("decision", {}).get("effective_complexity", 1) < complexity
                ):
                    continue
                scores.setdefault(route["model"], {})[str(job.id)] = (
                    Decimal(str(grade[f"{label}_score"])) / 5
                )
    return {
        model: {"score": sum(values.values()) / len(values), "samples": len(values)}
        for model, values in scores.items()
    }


def choose_route(session, agent, request, prompt, output_schema, *, visual=None):
    policy = load_config("routing_policy.json")
    from app.learning_changes import bundle

    changes = bundle(session, agent.id, request.change_version_id, request.change_variant)
    if changes.get("routing"):
        policy["weights"] = changes["routing"]["patch"]["weights"]
    catalog = load_config("models.json")
    validate_competencies(agent, request.required_competencies)
    complexity = max(request.complexity, policy["role_min_complexity"].get(agent.role, 1))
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
    vision_quote_missing = False
    for route in routes:
        vision = None
        if visual and visual["images"] and route.provider != "mock":
            from app.visual_quality import vision_quote

            vision = vision_quote(route.model, now)
            if vision is None:
                vision_quote_missing = True
                continue
        if request.provider != "mock" and route.price_valid_until <= now:
            continue
        alias, metadata = next(
            ((key, item) for key, item in catalog["models"].items() if item["id"] == route.model),
            (None, {}),
        )
        profile = policy["model_profiles"].get(alias, {})
        if route.provider != "mock" and (
            required - set(profile.get("competencies", []))
            or model_capabilities - set(metadata.get("capabilities", []))
            or profile.get("max_complexity", 0) < complexity
        ):
            continue
        prior = Decimal(str(profile.get("quality_prior", policy["quality_prior"])))
        measured = observed_quality.get(route.model, {})
        quality = measured.get("score", prior)
        if quality < Decimal(str(request.minimum_quality)):
            continue
        samples = [
            job
            for job in history
            if job.execution_snapshot["route"]["model"] == route.model
            and job.execution_snapshot.get("prompt_id") == str(prompt.id)
            and job.execution_snapshot["route"].get("decision", {}).get("effective_complexity", 1)
            >= complexity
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
        if size + image_tokens > route.max_input_tokens:
            continue
        upper = money(
            (
                route.max_input_tokens * route.input_per_million * Decimal("1.25")
                + output_limit * route.output_per_million
            )
            / Decimal(1000000)
        )
        if upper > min(agent.task_limit_usd, request.max_cost_usd):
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
            "policy_version": policy["version"],
            "policy_hash": profile_hash,
            "requested_complexity": request.complexity,
            "effective_complexity": complexity,
            "required_competencies": sorted(required),
            "required_model_capabilities": sorted(model_capabilities),
            "quality": str(quality),
            "quality_basis": "owner_checks_on_reviewed_cases" if measured else "configured_prior",
            "quality_samples": measured.get("samples", 0),
            "reliability": str(reliability),
            "history_samples": len(samples),
            "score": str(score),
            "simulation": route.provider == "mock",
        }
        candidates.append(
            (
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
            )
        )
    if not candidates:
        if vision_quote_missing:
            raise DomainError("owner_verified_vision_quote_required", 403)
        raise DomainError("no_affordable_route")
    selected = min(candidates, key=lambda row: row[:5])
    _, _, estimate, _, _, route, output_limit, metadata, decision, vision = selected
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
        "max_input_tokens": route.max_input_tokens,
        "max_output_tokens": output_limit,
        "price_valid_until": route.price_valid_until.isoformat(),
        "reservation_usd": str(estimate),
        "reasoning_effort": metadata.get("reasoning_effort"),
        "vision": vision,
        "vision_quote_verified": vision is not None,
    }
