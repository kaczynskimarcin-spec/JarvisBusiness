"""Read canonical attempts/costs and independently reviewed grades; no second metric store."""

import math
import uuid
from collections import Counter
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from statistics import mean

from sqlalchemy import func, select

from app.capabilities import load_config
from app.errors import DomainError
from app.models import CostEntry, Job, LearningProposal, Run, SharedExperience


def reviewed_scores(session, since):
    """One latest independently reviewed owner-check score per job; no LLM self-grading."""
    from app.learning_review import require_review

    proposals = session.scalars(
        select(LearningProposal)
        .where(
            LearningProposal.created_at >= since,
            LearningProposal.review_verdict == "approve",
            LearningProposal.evaluation["automatic"].as_boolean().is_(True),
            LearningProposal.evaluation["simulation"].as_boolean().is_(False),
        )
        .order_by(LearningProposal.created_at.desc(), LearningProposal.id.desc())
        .limit(100)
    ).all()
    changes = session.scalars(
        select(SharedExperience)
        .where(
            SharedExperience.kind == "improvement",
            SharedExperience.simulation.is_(False),
            SharedExperience.created_at >= since,
            SharedExperience.content["scope"].astext.in_(["routing", "tools"]),
            SharedExperience.content["review_verdict"].astext == "approve",
        )
        .order_by(SharedExperience.created_at.desc(), SharedExperience.id.desc())
        .limit(100)
    ).all()
    observations = []
    for row in proposals:
        observations.append(
            (row.created_at, str(row.id), row.evaluation, row.evaluation.get("rolled_back"))
        )
    for row in changes:
        observations.append(
            (
                row.created_at,
                str(row.id),
                row.content.get("evaluation", {}),
                row.content.get("rolled_back"),
            )
        )
    scores = {}
    for _, reference, evaluation, withdrawn in sorted(observations, reverse=True):
        if withdrawn or evaluation.get("simulation", True):
            continue
        try:
            require_review(session, evaluation)
        except DomainError:
            continue
        grades = [
            (grade.get(f"{label}_job_id"), grade.get(f"{label}_score"))
            for grade in evaluation.get("grades", [])
            for label in ("baseline", "candidate")
        ] + [
            (pair.get(label, {}).get("job_id"), pair.get(label, {}).get("quality_score"))
            for pair in evaluation.get("measurements", [])
            for label in ("baseline", "candidate")
        ]
        for job_id, raw in grades:
            if not job_id or raw is None:
                continue
            try:
                value = Decimal(str(raw)) / 5
                job_id = str(uuid.UUID(job_id))
            except (ValueError, TypeError, InvalidOperation):
                continue
            if value.is_finite() and 0 <= value <= 1:
                scores.setdefault(job_id, {"score": value, "evaluation_id": reference})
    return scores


def quality_by_model(
    session,
    agent,
    provider,
    prompt_id,
    complexity,
    since,
    *,
    phase=None,
    instruction_hash=None,
    schema_hash=None,
):
    if provider == "mock":
        return {}
    scores = reviewed_scores(session, since)
    if not scores:
        return {}
    jobs = session.scalars(
        select(Job).where(
            Job.id.in_([uuid.UUID(key) for key in scores]),
            Job.agent_id == agent.id,
            Job.status == "succeeded",
            Job.execution_snapshot["prompt_id"].astext == str(prompt_id),
            Job.execution_snapshot["route"]["provider"].astext == provider,
        )
    ).all()
    models = {}
    for job in jobs:
        snapshot = job.execution_snapshot
        route = snapshot["route"]
        if route.get("decision", {}).get("effective_complexity", 1) != complexity:
            continue
        measured_phase = route.get("decision", {}).get(
            "task_phase", snapshot.get("team_phase", "standalone")
        )
        if (
            (phase is not None and measured_phase != phase)
            or (
                instruction_hash is not None
                and snapshot.get("instruction_hash") != instruction_hash
            )
            or (schema_hash is not None and snapshot.get("output_schema_hash") != schema_hash)
        ):
            continue
        models.setdefault(route["model"], []).append(scores[str(job.id)]["score"])
    return {
        model: {"score": sum(values) / len(values), "samples": len(values)}
        for model, values in models.items()
    }


def _latency(values):
    ordered = sorted(values)
    return {
        "samples": len(values),
        "mean": round(mean(values), 6) if values else None,
        "p95": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 6) if values else None,
    }


def model_report(session, *, simulation=False, days=30, limit=2000):
    days, limit = max(1, min(days, 90)), max(1, min(limit, 2000))
    since = session.scalar(select(func.now())) - timedelta(days=days)
    observations = session.execute(
        select(Run, Job.execution_snapshot, CostEntry)
        .select_from(Run)
        .join(Job, Job.id == Run.job_id)
        .outerjoin(CostEntry, CostEntry.run_id == Run.id)
        .where(
            Job.kind == "agent.execute",
            Run.started_at >= since,
            Run.finished_at.is_not(None),
            Run.provider == "mock" if simulation else Run.provider != "mock",
        )
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(limit + 1)
    ).all()
    scores = reviewed_scores(session, since) if not simulation else {}
    groups = {}
    for run, snapshot, cost in observations[:limit]:
        route = snapshot.get("route", {})
        decision = route.get("decision", {})
        key = (
            run.agent_id,
            run.provider,
            run.model,
            snapshot.get("prompt_id"),
            snapshot.get("instruction_hash"),
            snapshot.get("output_schema_hash"),
            decision.get("policy_hash"),
            decision.get("effective_complexity"),
            decision.get("task_phase", snapshot.get("team_phase", "legacy")),
            cost.currency if cost else None,
            bool(snapshot.get("evaluation")),
            (snapshot.get("change_pilot") or {}).get("variant"),
            (snapshot.get("change_pilot") or {}).get("id"),
        )
        group = groups.setdefault(
            key,
            {
                "attempts": 0,
                "successes": 0,
                "jobs": set(),
                "errors": Counter(),
                "cost": Decimal(0),
                "unknown_costs": 0,
                "tokens": Counter(),
                "usage_samples": 0,
                "latency": [],
                "adapter": [],
                "quality": {},
                "technical_checks": 0,
                "technical_passes": 0,
                "provider_successes": 0,
                "provider_samples": 0,
                "sources": [],
            },
        )
        group["attempts"] += 1
        group["successes"] += run.status == "succeeded"
        group["jobs"].add(str(run.job_id))
        if len(group["sources"]) < 3 and str(run.job_id) not in group["sources"]:
            group["sources"].append(str(run.job_id))
        if run.error_code:
            group["errors"][run.error_code] += 1
        if not cost or cost.amount is None or cost.state not in {"known", "reconciled"}:
            group["unknown_costs"] += 1
        else:
            group["cost"] += cost.amount
        usage = run.usage or {}
        if "input_tokens" in usage and "output_tokens" in usage:
            group["usage_samples"] += 1
        for field in ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens"):
            value = usage.get(field)
            if type(value) is int and value >= 0:
                group["tokens"][field] += value
        seconds = (run.finished_at - run.started_at).total_seconds()
        if seconds >= 0:
            group["latency"].append(seconds)
        adapter = usage.get("adapter_seconds")
        if type(adapter) in {int, float} and math.isfinite(adapter) and adapter >= 0:
            group["adapter"].append(adapter)
        if usage.get("provider_status") in {"succeeded", "failed"}:
            group["provider_samples"] += 1
            group["provider_successes"] += usage["provider_status"] == "succeeded"
        if run.status == "succeeded":
            if str(run.job_id) in scores:
                group["quality"][str(run.job_id)] = scores[str(run.job_id)]
            check = (run.result or {}).get("file_checks", {}).get("passed")
            if type(check) is bool:
                group["technical_checks"] += 1
                group["technical_passes"] += check
    output = []
    for key, group in groups.items():
        quality = list(group["quality"].values())
        output.append(
            {
                **dict(
                    zip(
                        (
                            "agent",
                            "provider",
                            "model",
                            "prompt_id",
                            "instruction_hash",
                            "schema_hash",
                            "routing_hash",
                            "complexity",
                            "phase",
                            "currency",
                            "prompt_evaluation",
                            "change_variant",
                            "change_id",
                        ),
                        key,
                        strict=True,
                    )
                ),
                "attempts": group["attempts"],
                "distinct_jobs": len(group["jobs"]),
                "successful_attempts": group["successes"],
                "execution_success_rate": group["successes"] / group["attempts"],
                "provider_valid_response_rate": group["provider_successes"]
                / group["provider_samples"]
                if group["provider_samples"]
                else None,
                "provider_samples": group["provider_samples"],
                "known_cost": str(group["cost"]),
                "unknown_costs": group["unknown_costs"],
                "cost_per_success": str(group["cost"] / group["successes"])
                if group["successes"] and not group["unknown_costs"]
                else None,
                "tokens": dict(group["tokens"]),
                "usage_samples": group["usage_samples"],
                "attempt_seconds": _latency(group["latency"]),
                "response_adapter_seconds": _latency(group["adapter"]),
                "quality_score": str(5 * sum(q["score"] for q in quality) / len(quality))
                if quality
                else None,
                "quality_scale": "0_to_5_owner_checks_with_independent_review",
                "quality_samples": len(quality),
                "quality_evaluation_ids": sorted({q["evaluation_id"] for q in quality})[:5],
                "technical_checks": group["technical_checks"],
                "technical_passes": group["technical_passes"],
                "errors": dict(group["errors"]),
                "source_job_ids": group["sources"],
            }
        )
    policy = load_config("routing_policy.json")
    return {
        "version": "model-observations-v1",
        "routing_baseline": policy.get("baseline", {}),
        "model_profiles": {
            name: value["id"] for name, value in load_config("models.json")["models"].items()
        },
        "cohort": "simulation" if simulation else "real",
        "window_days": days,
        "attempt_limit": limit,
        "attempts_included": min(len(observations), limit),
        "truncated": len(observations) > limit,
        "groups": sorted(
            output, key=lambda group: (-group["attempts"], str(group["source_job_ids"]))
        ),
        "limitations": "Latest bounded attempts, not all-time totals. Adapter time includes SDK "
        "validation, not TTFT; missing timeout timings stay unknown. Quality uses at most "
        "100 prompt and 100 configuration evaluations with independent final review; "
        "accepted-review selection bias applies. Technical success is not business effectiveness. "
        "No sales uplift is inferred. Costs include failures/retries; currencies stay separate.",
    }
