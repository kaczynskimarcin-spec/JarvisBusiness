"""Versioned, narrow configuration changes in existing shared memory; never permissions."""

import json
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from pydantic import Field
from sqlalchemy import func, select

from app.agent_schemas import Money, StrictModel
from app.capabilities import fingerprint, load_config
from app.errors import DomainError
from app.learning_contracts import ImprovementPlan, ResultCheck
from app.models import Agent, Approval, Job, SharedExperience
from app.registry import audit
from app.team_memory import remember


class ChangePilot(StrictModel):
    min_case_score: float = Field(default=4, ge=1, le=5, allow_inf_nan=False)
    business_currency: Literal["PLN", "USD", "EUR", "GBP"] | None = None
    provider: Literal["mock", "openai"] = "mock"
    max_cost_usd_per_job: Money = 0
    max_total_cost_usd: Money = 0
    checks: list[list[ResultCheck]] = Field(min_length=1, max_length=30)
    expires_in_seconds: int = Field(default=3600, ge=60, le=86400)


class ChangePairs(StrictModel):
    pairs: list[dict[str, uuid.UUID]] = Field(min_length=1, max_length=30)


def get_change(session, change_id, *, lock=False):
    query = select(SharedExperience).where(
        SharedExperience.id == change_id, SharedExperience.kind == "improvement"
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if not row:
        raise DomainError("improvement_version_not_found", 404)
    return row


def active_changes(session, agent_id=None):
    query = select(SharedExperience).where(
        SharedExperience.kind == "improvement",
        SharedExperience.content["active"].as_boolean().is_(True),
        SharedExperience.simulation.is_(False),
    )
    if agent_id:
        query = query.where(SharedExperience.content["target"].astext == agent_id)
    return session.scalars(query.order_by(SharedExperience.id)).all()


def scope_hash(session, scope):
    if scope == "routing":
        base = {
            "policy": load_config("routing_policy.json"),
            "models": load_config("models.json"),
            "capabilities": load_config("capabilities.json"),
        }
    elif scope == "tools":
        base = load_config("capabilities.json")
    else:
        from app.collaboration_contracts import POLICY

        base = {"policy": POLICY}
    rows = [row for row in active_changes(session) if row.content["scope"] == scope]
    return (
        fingerprint({"base": base, "versions": [str(row.id) for row in rows]})
        if rows
        else fingerprint(base)
    )


def compile_patch(plan, agent):
    settings = {item.key: item.value for item in plan.settings}
    if plan.scope == "routing":
        weight_keys = {"quality_weight", "cost_weight", "reliability_weight"}
        if not settings or set(settings) - (weight_keys | {"preferred_model_profile"}):
            raise ValueError("Only existing routing profiles and weights may be proposed")
        patch = {}
        if set(settings) & weight_keys:
            if not weight_keys <= set(settings):
                raise ValueError("All three routing weights are required")
            weights = {key.removesuffix("_weight"): Decimal(settings[key]) for key in weight_keys}
            if (
                any(not value.is_finite() or not 0 <= value <= 1 for value in weights.values())
                or sum(weights.values()) != 1
            ):
                raise ValueError("Invalid routing weights")
            patch["weights"] = {key: str(value) for key, value in weights.items()}
        if "preferred_model_profile" in settings:
            allowed = load_config("routing_policy.json")["baseline"]["roles"].get(agent.role, {})
            profile = settings["preferred_model_profile"]
            if profile not in allowed.get("allowed", []):
                raise ValueError("Model profile outside owner-approved baseline")
            patch["preferred_model_profile"] = profile
        return patch
    if plan.scope == "tools" and set(settings) == {"preferred_tools"}:
        choices = json.loads(settings["preferred_tools"])
        if (
            not isinstance(choices, list)
            or not choices
            or len(choices) > 8
            or any(not isinstance(value, str) for value in choices)
        ):
            raise ValueError("Bounded tool list required")
        from app.capabilities import select_tools

        select_tools(agent, choices)
        return {"preferred_tools": choices}
    if (
        plan.scope == "process"
        and plan.target == "manager"
        and set(settings) <= {"max_revision_rounds", "max_conflict_rounds"}
    ):
        result = {key: int(value) for key, value in settings.items()}
        if any(
            not (0 if key == "max_revision_rounds" else 1) <= value <= 3
            for key, value in result.items()
        ):
            raise ValueError("Bounded loop setting required")
        return result
    raise ValueError("This recommendation requires a reviewed host implementation")


def persist_change(session, job, index, raw):
    plan = ImprovementPlan.model_validate(raw)
    simulation = job.execution_snapshot["route"][
        "provider"
    ] == "mock" or job.execution_snapshot.get("integration_test", False)
    if plan.scope == "instructions":
        return  # Existing PromptVersion/LearningProposal pipeline remains canonical.
    agent = session.get(Agent, plan.target)
    try:
        if not agent or plan.scope not in {"routing", "tools", "process"}:
            raise ValueError("Unimplemented target")
        patch = compile_patch(plan, agent)
        if plan.scope == "routing":
            previous = next(
                (r for r in active_changes(session, agent.id) if r.content["scope"] == "routing"),
                None,
            )
            if previous:
                patch = {**previous.content["patch"], **patch}
        executable = True
    except (ValueError, TypeError, ArithmeticError, DomainError):
        patch, executable = {}, False
    immutable = {
        "plan": plan.model_dump(mode="json"),
        "patch": patch,
        "scope": plan.scope,
        "target": plan.target,
        "source_job_id": str(job.id),
        "lesson_index": index,
    }
    remember(
        session,
        f"learning:change:{job.id}:{index}",
        "improvement",
        {
            "summary": "Versioned improvement candidate; no activation implied",
            **immutable,
            "version_hash": fingerprint(immutable),
            "executable": executable,
            "active": False,
            "review_verdict": "pending",
            "evaluation": {},
            "record_state": "simulation" if simulation else "hypothesis",
        },
        job=job,
        agent_id=job.agent_id,
        simulation=simulation,
    )


def review_changes(session, source_job_id, reviewer, verdict):
    for row in session.scalars(
        select(SharedExperience)
        .where(SharedExperience.kind == "improvement", SharedExperience.job_id == source_job_id)
        .with_for_update()
    ):
        row.content = {
            **row.content,
            "review_verdict": verdict,
            "reviewer_job_id": str(reviewer.id),
        }


def request_pilot(session, row, request):
    if (
        not row.content["executable"]
        or row.content["review_verdict"] != "approve"
        or row.content.get("rolled_back")
    ):
        raise DomainError("reviewed_executable_change_required")
    if row.content.get("pilot_approval_id"):
        raise DomainError("pilot_already_requested_new_version_required")
    if any(not checks or len(checks) > 12 for checks in request.checks):
        raise DomainError("bounded_owner_checks_required", 422)
    if row.content["scope"] == "routing" and len(request.checks) < load_config(
        "routing_policy.json"
    ).get("minimum_routing_cases", 3):
        raise DomainError("routing_pilot_requires_representative_paired_cases", 422)
    if (
        any(metric["name"] == "profit_per_sale" for metric in row.content["plan"]["metrics"])
        and not request.business_currency
    ):
        raise DomainError("business_currency_required", 422)
    if request.provider == "mock" and (request.max_total_cost_usd or request.max_cost_usd_per_job):
        raise DomainError("mock_cost_must_be_zero", 422)
    if request.provider != "mock" and (row.simulation or not request.max_cost_usd_per_job):
        raise DomainError("real_reviewed_change_and_budget_required")
    if request.max_cost_usd_per_job * (len(request.checks) * 2 + 1) > request.max_total_cost_usd:
        raise DomainError("evaluation_total_budget_exceeded")
    approval = Approval(
        id=uuid.uuid4(),
        kind="learning_change_pilot",
        payload={"change_id": str(row.id), "version_hash": row.content["version_hash"]},
        expires_at=session.scalar(select(func.now()))
        + timedelta(seconds=request.expires_in_seconds),
    )
    session.add(approval)
    row.content = {
        **row.content,
        "pilot_approval_id": str(approval.id),
        "business_currency": request.business_currency,
        "pilot": request.model_dump(mode="json"),
        "admitted_jobs": [],
        "admitted_usd": "0",
    }
    return approval


def grade_change(session, row, request):
    from app.evaluations import check_result
    from app.models import CostEntry, Run, Workflow

    if row.content["plan"]["baseline_version"] != scope_hash(session, row.content["scope"]):
        raise DomainError("improvement_baseline_changed")

    if row.content.get("evaluation", {}).get("finalized"):
        raise DomainError("evaluation_finalized_new_version_required")
    pilot = row.content.get("pilot", {})
    approval = session.get(
        Approval, uuid.UUID(row.content.get("pilot_approval_id", str(uuid.UUID(int=0))))
    )
    if (
        not approval
        or approval.status != "approved"
        or len(request.pairs) != len(pilot.get("checks", []))
    ):
        raise DomainError("approved_paired_evaluation_required")
    measured, used, used_workflows, critical = [], set(), set(), False
    for pair, checks in zip(request.pairs, pilot["checks"], strict=True):
        if set(pair) != {"baseline", "candidate"}:
            raise DomainError("evaluation_pairs_mismatch")
        values, inputs = {}, []
        for variant in ("baseline", "candidate"):
            job = session.get(Job, pair[variant])
            if (
                not job
                or job.id in used
                or job.status != "succeeded"
                or job.execution_snapshot.get("evaluation")
            ):
                raise DomainError("distinct_completed_pilot_jobs_required")
            used.add(job.id)
            tag = job.execution_snapshot.get("change_pilot") or {}
            if (
                job.agent_id != row.content["target"]
                or tag != {"id": str(row.id), "variant": variant}
                or job.execution_snapshot["route"]["provider"] != pilot["provider"]
            ):
                raise DomainError("evaluation_version_attribution_mismatch")
            ids = [job.id]
            if row.content["scope"] == "process":
                workflow = (
                    session.get(Workflow, uuid.UUID(job.execution_snapshot["workflow_id"]))
                    if job.execution_snapshot.get("workflow_id")
                    else None
                )
                if (
                    not workflow
                    or workflow.status != "completed"
                    or workflow.brief.get("change_version_id") != str(row.id)
                    or workflow.brief.get("change_variant") != variant
                ):
                    raise DomainError("completed_versioned_workflow_required")
                if workflow.id in used_workflows:
                    raise DomainError("independent_workflow_samples_required")
                used_workflows.add(workflow.id)
                ids = list(
                    session.scalars(
                        select(Job.id).where(
                            Job.execution_snapshot["workflow_id"].astext == str(workflow.id)
                        )
                    )
                )
            runs = session.scalars(select(Run).where(Run.job_id.in_(ids))).all()
            costs = session.execute(
                select(CostEntry.amount, CostEntry.state).where(
                    CostEntry.run_id.in_([run.id for run in runs])
                )
            ).all()
            if (
                len(costs) != len(runs)
                or not runs
                or any(
                    not run.finished_at
                    or run.started_at < approval.decided_at
                    or run.finished_at > approval.expires_at
                    or run.finished_at < run.started_at
                    for run in runs
                )
                or any(
                    amount is None or state not in {"known", "reconciled"}
                    for amount, state in costs
                )
            ):
                raise DomainError("evaluation_measurement_uncertain")
            context = json.loads(job.payload["text"])
            if not isinstance(context, dict):
                raise DomainError("comparable_structured_inputs_required")
            for field in ("agent_memory", "shared_experience", "coordination"):
                context.pop(field, None)
            if isinstance(context.get("brief"), dict):
                context["brief"] = {
                    key: value
                    for key, value in context["brief"].items()
                    if key
                    not in {
                        "change_version_id",
                        "change_variant",
                        "change_versions",
                        *row.content["patch"].keys(),
                    }
                }
            inputs.append(context)
            result = job.result or {}
            score = Decimal(5) * sum(check_result(result, check) for check in checks) / len(checks)
            if variant == "candidate" and score < Decimal(str(pilot["min_case_score"])):
                critical = True
            critical |= (
                result.get("verdict") == "fail"
                or result.get("file_checks", {}).get("passed") is False
            )
            profile = job.execution_snapshot.get("capabilities", {})
            tool_result = result.get("file_checks", {}).get("passed")
            values[variant] = {
                "quality_score": score,
                "cost_usd": sum((amount for amount, state in costs), Decimal(0)),
                "elapsed_seconds": Decimal(
                    str(
                        (
                            max(run.finished_at for run in runs)
                            - min(run.started_at for run in runs)
                        ).total_seconds()
                    )
                ),
                "tool_success_rate": Decimal(int(tool_result is True))
                if tool_result is not None
                else None,
                "job_id": str(job.id),
                "selected_tools": profile.get("selected_tools", []),
            }
        if inputs[0] != inputs[1]:
            raise DomainError("evaluation_inputs_differ")
        left_job, right_job = [
            session.get(Job, pair[variant]) for variant in ("baseline", "candidate")
        ]
        if (
            left_job.execution_snapshot["prompt_id"] != right_job.execution_snapshot["prompt_id"]
            or left_job.execution_snapshot["policy_revision"]
            != right_job.execution_snapshot["policy_revision"]
        ):
            raise DomainError("configuration_comparison_prompt_or_permissions_differ")
        if values["candidate"]["quality_score"] < values["baseline"]["quality_score"]:
            critical = True
        measured.append(values)
    plan = ImprovementPlan.model_validate(row.content["plan"])
    criteria = []
    for metric in plan.metrics:
        if metric.name in {"conversion", "profit_per_sale"}:
            from types import SimpleNamespace

            from app.learning_outcomes import business_comparison

            # Canonical Commerce reports were explicitly assigned to these versioned jobs.
            business = business_comparison(
                session,
                SimpleNamespace(id=row.id),
                {
                    "business_metric": metric.name,
                    "min_business_sales": metric.minimum_samples,
                    "min_business_gain": 0,
                    "business_currency": row.content.get("business_currency"),
                },
            )
            observations = business.get("observations", [])
            left = (
                sum((Decimal(item["baseline"]) for item in observations), Decimal(0))
                / len(observations)
                if observations
                else None
            )
            right = (
                sum((Decimal(item["candidate"]) for item in observations), Decimal(0))
                / len(observations)
                if observations
                else None
            )
            passed = bool(
                business.get("passed")
                and left is not None
                and right is not None
                and (metric.baseline is None or abs(left - metric.baseline) <= Decimal("0.000001"))
                and (
                    right >= metric.target and right > left
                    if metric.direction == "increase"
                    else right <= metric.target and right < left
                )
            )
            criteria.append(
                {
                    "metric": metric.name,
                    "baseline": str(left),
                    "candidate": str(right),
                    "passed": passed,
                    "business": business,
                }
            )
            continue
        samples = [
            pair
            for pair in measured
            if pair["baseline"].get(metric.name) is not None
            and pair["candidate"].get(metric.name) is not None
        ]
        left = (
            sum((pair["baseline"][metric.name] for pair in samples), Decimal(0)) / len(samples)
            if samples
            else None
        )
        right = (
            sum((pair["candidate"][metric.name] for pair in samples), Decimal(0)) / len(samples)
            if samples
            else None
        )
        passed = bool(
            len(samples) >= metric.minimum_samples
            and left is not None
            and right is not None
            and (metric.baseline is None or abs(left - metric.baseline) <= Decimal("0.000001"))
            and (
                right >= metric.target and right > left
                if metric.direction == "increase"
                else right <= metric.target and right < left
            )
        )
        criteria.append(
            {
                "metric": metric.name,
                "samples": len(samples),
                "baseline": str(left) if left is not None else None,
                "candidate": str(right) if right is not None else None,
                "passed": passed,
            }
        )
    totals = {
        variant: {
            key: sum((pair[variant][key] for pair in measured), Decimal(0))
            for key in ("cost_usd", "elapsed_seconds")
        }
        for variant in ("baseline", "candidate")
    }
    guards = (
        totals["candidate"]["cost_usd"]
        <= totals["baseline"]["cost_usd"] * Decimal(str(plan.max_cost_ratio))
        and totals["candidate"]["elapsed_seconds"]
        <= totals["baseline"]["elapsed_seconds"] * Decimal(str(plan.max_latency_ratio))
        and totals["candidate"]["cost_usd"]
        + totals["baseline"]["cost_usd"]
        + Decimal(pilot["max_cost_usd_per_job"])
        <= Decimal(pilot["max_total_cost_usd"])
    )
    simulation = pilot["provider"] == "mock"
    evaluation = {
        "finalized": True,
        "passed": bool(
            criteria
            and all(item["passed"] for item in criteria)
            and guards
            and not critical
            and not simulation
        ),
        "simulation": simulation,
        "provider": pilot["provider"],
        "criteria": criteria,
        "pairs": [{key: str(value) for key, value in pair.items()} for pair in request.pairs],
        "measurements": json.loads(json.dumps(measured, default=str)),
        "guardrails_passed": guards,
        "critical_regression": critical,
        "review_cost_cap": pilot["max_cost_usd_per_job"],
        "causal_uplift": False,
    }
    row.content = {**row.content, "evaluation": evaluation}
    audit(
        session,
        "learning.configuration_evaluated",
        row.id,
        details={"passed": evaluation["passed"], "simulation": simulation},
    )
    return row


def bundle(session, agent_id, change_id=None, variant="candidate"):
    result = {
        row.content["scope"]: {
            "id": str(row.id),
            "hash": row.content["version_hash"],
            "patch": row.content["patch"],
        }
        for row in active_changes(session, agent_id)
    }
    if change_id:
        row = get_change(session, change_id)
        approval = session.get(
            Approval, uuid.UUID(row.content.get("pilot_approval_id", str(uuid.UUID(int=0))))
        )
        now = session.scalar(select(func.now()))
        if (
            row.content["target"] != agent_id
            or not approval
            or approval.status != "approved"
            or approval.expires_at <= now
            or row.content.get("rolled_back")
            or row.content["review_verdict"] != "approve"
            or not row.content["executable"]
            or approval.payload["version_hash"] != row.content["version_hash"]
        ):
            raise DomainError("approved_current_improvement_pilot_required", 403)
        if row.content["plan"]["baseline_version"] != scope_hash(session, row.content["scope"]):
            raise DomainError("improvement_baseline_changed", 409)
        if variant == "candidate":
            result[row.content["scope"]] = {
                "id": str(row.id),
                "hash": row.content["version_hash"],
                "patch": row.content["patch"],
            }
    return result


def admit_pilot(session, change_id, request, key):
    if not change_id:
        return
    row = get_change(session, change_id, lock=True)
    pilot = row.content["pilot"]
    used = row.content.get("admitted_jobs", [])
    if request.provider != pilot["provider"] or request.max_cost_usd > Decimal(
        pilot["max_cost_usd_per_job"]
    ):
        raise DomainError("improvement_pilot_provider_or_budget_mismatch")
    if len(used) >= len(pilot["checks"]) * 2 or Decimal(
        row.content["admitted_usd"]
    ) + request.max_cost_usd > Decimal(pilot["max_total_cost_usd"]):
        raise DomainError("improvement_pilot_limit")
    row.content = {
        **row.content,
        "admitted_jobs": used + [fingerprint(key)],
        "admitted_usd": str(Decimal(row.content["admitted_usd"]) + request.max_cost_usd),
    }


def validate_bundle(session, job):
    snapshot = job.execution_snapshot
    if snapshot.get("change_pilot"):
        bundle(
            session,
            job.agent_id,
            uuid.UUID(snapshot["change_pilot"]["id"]),
            snapshot["change_pilot"]["variant"],
        )
    if snapshot.get("workflow_change_pilot"):
        tag = snapshot["workflow_change_pilot"]
        bundle(session, "manager", uuid.UUID(tag["id"]), tag["variant"])
    for item in list(snapshot.get("change_versions", {}).values()) + list(
        snapshot.get("workflow_change_versions", {}).values()
    ):
        row = get_change(session, uuid.UUID(item["id"]))
        if row.content["version_hash"] != item["hash"] or row.content.get("rolled_back"):
            raise DomainError("improvement_version_changed", 403)


def request_activation(session, row, ttl=3600, *, rollback=False):
    evaluation = row.content.get("evaluation", {})
    if not rollback:
        from app.learning_review import require_review

        require_review(session, evaluation)
    if not rollback and (
        row.simulation
        or row.content["review_verdict"] != "approve"
        or not evaluation.get("passed")
        or evaluation.get("simulation", True)
        or evaluation.get("final_review", {}).get("verdict") != "approve"
    ):
        raise DomainError("measured_independent_change_review_required")
    if rollback and not row.content.get("active"):
        raise DomainError("rollback_active_version_changed")
    approval = Approval(
        id=uuid.uuid4(),
        kind="learning_change_rollback" if rollback else "learning_change_activation",
        payload={
            "change_id": str(row.id),
            "version_hash": row.content["version_hash"],
            "baseline": scope_hash(session, row.content["scope"]),
        },
        expires_at=session.scalar(select(func.now())) + timedelta(seconds=ttl),
    )
    session.add(approval)
    return approval


def apply_activation(session, approval):
    if approval.status != "approved":
        return
    session.execute(select(func.pg_advisory_xact_lock(7349910037)))
    row = get_change(session, uuid.UUID(approval.payload["change_id"]), lock=True)
    scope, target = row.content["scope"], row.content["target"]
    if (
        row.content["version_hash"] != approval.payload["version_hash"]
        or scope_hash(session, scope) != approval.payload["baseline"]
    ):
        raise DomainError("stale_improvement_activation")
    if approval.kind == "learning_change_rollback":
        if not row.content.get("active"):
            raise DomainError("rollback_active_version_changed")
        row.content = {
            **row.content,
            "active": False,
            "rolled_back": True,
            "record_state": "hypothesis",
        }
        if row.content.get("previous_id"):
            previous = get_change(session, uuid.UUID(row.content["previous_id"]), lock=True)
            if previous.content.get("rolled_back"):
                raise DomainError("rollback_previous_version_invalid")
            previous.content = {**previous.content, "active": True}
            refresh_lessons(session, previous)
    else:
        evaluation = row.content.get("evaluation", {})
        from app.learning_review import require_review

        require_review(session, evaluation)
        if (
            row.simulation
            or row.content.get("rolled_back")
            or row.content["review_verdict"] != "approve"
            or not evaluation.get("passed")
            or evaluation.get("final_review", {}).get("verdict") != "approve"
            or row.content["plan"]["baseline_version"] != approval.payload["baseline"]
        ):
            raise DomainError("stale_improvement_review")
        previous = next(
            (item for item in active_changes(session, target) if item.content["scope"] == scope),
            None,
        )
        if previous:
            previous.content = {**previous.content, "active": False}
            refresh_lessons(session, previous)
        row.content = {
            **row.content,
            "active": True,
            "previous_id": str(previous.id) if previous else None,
            "activation_id": str(approval.id),
            "owner_approved": True,
            "record_state": "confirmed",
            "verification": "measured_owner_approved_configuration; no_causal_sales_claim",
        }
        refresh_lessons(session, row, approval=approval)
    audit(session, approval.kind, row.id, actor="owner")
    if approval.kind == "learning_change_rollback":
        for lesson in session.scalars(
            select(SharedExperience)
            .where(
                SharedExperience.kind == "lesson",
                SharedExperience.job_id == row.job_id,
                SharedExperience.content["lesson_index"].as_integer()
                == row.content["lesson_index"],
            )
            .with_for_update()
        ):
            lesson.content = {
                **lesson.content,
                "owner_approved": False,
                "rolled_back": True,
                "record_state": "hypothesis",
                "confirmation_scope": [],
            }


def refresh_lessons(session, change, approval=None):
    from app.learning_memory import refresh_confirmation

    for lesson in session.scalars(
        select(SharedExperience)
        .where(
            SharedExperience.kind == "lesson",
            SharedExperience.job_id == change.job_id,
            SharedExperience.content["lesson_index"].as_integer() == change.content["lesson_index"],
        )
        .with_for_update()
    ):
        if approval:
            lesson.content = {
                **lesson.content,
                "owner_approved": True,
                "owner_approval_id": str(approval.id),
            }
        refresh_confirmation(session, lesson)
