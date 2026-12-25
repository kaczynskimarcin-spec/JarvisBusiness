"""Read-time team analysis over canonical Run/CostEntry/Job data, with separate cohorts."""

import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import DateTime, cast, func, select

from app.models import (
    Agent,
    Artifact,
    CostEntry,
    Job,
    Run,
    SharedExperience,
    SourceObservation,
    TaskConflict,
    Workflow,
)


def team_analysis(session, *, simulation=False, days=30):
    from app.capabilities import fingerprint
    from app.commerce_engine import commerce_summary
    from app.commerce_results import sales_metrics
    from app.learning_changes import scope_hash
    from app.model_measurements import model_report
    from app.model_router import policy_fingerprint
    from app.research_engine import research_summary

    now = session.scalar(select(func.now()))
    criteria = [
        Job.kind == "agent.execute",
        Run.started_at >= now - timedelta(days=days),
        Run.finished_at.is_not(None),
        Job.execution_snapshot["evaluation"].as_boolean().is_distinct_from(True),
        Job.execution_snapshot["team_phase"].astext.is_distinct_from("communication"),
        Run.provider == "mock" if simulation else Run.provider != "mock",
    ]
    # This is an aggregate of the whole cohort, not a second store of results.
    groups = session.execute(
        select(
            Run.agent_id,
            func.count(),
            func.count().filter(Run.status == "succeeded"),
            func.coalesce(func.sum(CostEntry.amount), 0),
            func.count().filter(CostEntry.amount.is_(None)),
            func.avg(func.extract("epoch", Run.finished_at - Run.started_at)),
        )
        .join(Job, Job.id == Run.job_id)
        .outerjoin(CostEntry, CostEntry.run_id == Run.id)
        .where(*criteria)
        .group_by(Run.agent_id)
        .order_by(Run.agent_id)
        .limit(50)
    ).all()
    errors = session.execute(
        select(
            Run.error_code,
            func.count(func.distinct(Run.job_id)),
            func.count(func.distinct(Run.agent_id)),
        )
        .join(Job, Job.id == Run.job_id)
        .where(*criteria, Run.error_code.is_not(None))
        .group_by(Run.error_code)
        .having(func.count(func.distinct(Run.job_id)) >= 2)
        .order_by(func.count(func.distinct(Run.job_id)).desc(), Run.error_code)
        .limit(8)
    ).all()
    samples = session.execute(
        select(Job.id, Run.agent_id, Run.error_code, Job.result)
        .select_from(Run)
        .join(Job, Job.id == Run.job_id)
        .where(*criteria)
        .order_by(Run.error_code.is_not(None).desc(), Run.started_at.desc(), Run.id.desc())
        .limit(12)
    ).all()
    quality = session.execute(
        select(
            func.count().filter(Job.result["file_checks"]["passed"].as_boolean().is_(True)),
            func.count().filter(Job.result["file_checks"]["passed"].as_boolean().is_(False)),
        )
        .select_from(Run)
        .join(Job, Job.id == Run.job_id)
        .where(*criteria, Job.execution_snapshot["role"].astext == "quality")
    ).one()
    business = business_summary(session, now - timedelta(days=days)) if not simulation else []
    conflicts = session.execute(
        select(TaskConflict.status, func.count(), func.max(TaskConflict.round))
        .join(Workflow, Workflow.id == TaskConflict.workflow_id)
        .where(
            TaskConflict.created_at >= now - timedelta(days=days),
            Workflow.provider == "mock" if simulation else Workflow.provider != "mock",
        )
        .group_by(TaskConflict.status)
        .order_by(TaskConflict.status)
    ).all()
    memory_counts = session.execute(
        select(SharedExperience.kind, func.count())
        .where(
            SharedExperience.simulation == simulation,
            SharedExperience.created_at >= now - timedelta(days=days),
        )
        .group_by(SharedExperience.kind)
        .order_by(SharedExperience.kind)
    ).all()
    strategy = json.loads(
        (Path(__file__).resolve().parents[1] / "config/business_strategy.json").read_text(
            encoding="utf-8"
        )
    )
    commerce = commerce_summary(session, simulation=simulation)
    commerce["sales"] = (
        sales_metrics(session, since=now - timedelta(days=days))
        if not simulation
        else {
            "status": "simulation_cohort_no_real_sales",
            "groups": [],
        }
    )
    return {
        "improvement_targets": {
            "instructions": {
                agent.id: str(agent.active_prompt_id)
                for agent in session.scalars(
                    select(Agent)
                    .where(Agent.active_prompt_id.is_not(None))
                    .order_by(Agent.id)
                    .limit(50)
                )
            },
            "routing": policy_fingerprint(session),
            "tools": scope_hash(session, "tools"),
            "process": scope_hash(session, "process"),
            "strategy": fingerprint(strategy),
        },
        "window_days": days,
        "model_observations": model_report(session, simulation=simulation, days=days),
        "commerce": commerce,
        "production": production_summary(
            session, simulation=simulation, since=now - timedelta(days=days)
        ),
        "research": research_summary(session)
        if not simulation
        else {"portfolios": [], "record_state": "simulation"},
        "cohort": "simulation" if simulation else "real",
        "agents": [
            {
                "agent": a,
                "runs": n,
                "successes": ok,
                "known_cost_usd": str(cost),
                "unknown_costs": unknown,
                "mean_seconds": round(float(seconds or 0), 3),
            }
            for a, n, ok, cost, unknown, seconds in groups
        ],
        "recurring_errors": [
            {"code": code, "distinct_jobs": count, "agents_affected": agents}
            for code, count, agents in errors
        ],
        "source_jobs": [
            {
                "id": str(j),
                "agent": a,
                "error": code,
                "result_excerpt": json.dumps(
                    {k: v for k, v in (result or {}).items() if k != "collaboration"},
                    ensure_ascii=False,
                )[:160],
            }
            for j, a, code, result in samples
        ],
        "conflicts": [
            {"status": status, "count": count, "max_round": rounds}
            for status, count, rounds in conflicts
        ],
        "memory_kinds": dict(memory_counts),
        "strategy": {
            "id": strategy["id"],
            "version": strategy["version"],
            "priorities": strategy["priority_products"],
            "funnel": "100 -> 10 -> 3",
        },
        "file_quality": {"passed": quality[0], "failed": quality[1]},
        "business": business,
        "strategy_status": "observations_only"
        if business or commerce["sales"]["groups"]
        else "insufficient_business_evidence",
        "limitations": "Job samples and business groups bounded; aggregates include all team runs. "
        "Owner-attested observations do not establish causal uplift.",
    }


def business_summary(session, since):
    rows = session.scalars(
        select(SourceObservation)
        .where(
            SourceObservation.evidence_type == "owner_sales",
            SourceObservation.provenance["learning_outcome"]["schema"].astext == "v1",
            cast(
                SourceObservation.provenance["learning_outcome"]["period_end"].astext,
                DateTime(timezone=True),
            )
            >= since,
        )
        .order_by(SourceObservation.retrieved_at.desc(), SourceObservation.id.desc())
        .limit(100)
    ).all()
    observations = []
    for row in rows[:6]:
        data = row.provenance["learning_outcome"]
        observations.append(
            {
                "source_id": str(row.id),
                **{
                    key: data[key]
                    for key in (
                        "product",
                        "platform",
                        "currency",
                        "variant",
                        "period_start",
                        "period_end",
                        "job_id",
                        "sales",
                    )
                },
                "observed_net": str(
                    Decimal(data["revenue"]) - Decimal(data["cost"]) - Decimal(data["refunds"])
                ),
                "verification": "owner_attested",
            }
        )
    # Never pool overlapping periods, currencies, variants or independently sampled experiments.
    return observations


def production_summary(session, *, simulation, since):
    cohort = Job.execution_snapshot["route"]["provider"].astext
    criteria = [
        Artifact.created_at >= since,
        cohort == "mock" if simulation else cohort != "mock",
        Job.execution_snapshot["evaluation"].as_boolean().is_distinct_from(True),
    ]
    total, passed = session.execute(
        select(func.count(), func.count().filter(Artifact.qa["passed"].as_boolean().is_(True)))
        .select_from(Artifact)
        .join(Job, Job.id == Artifact.job_id)
        .where(*criteria)
    ).one()
    formats_expression = Artifact.manifest["generation"]["formats"]
    groups = session.execute(
        select(formats_expression, func.count())
        .join(Job, Job.id == Artifact.job_id)
        .where(*criteria)
        .group_by(formats_expression)
        .order_by(func.count().desc())
        .limit(16)
    ).all()
    recent = session.execute(
        select(Artifact.id, Artifact.job_id, Artifact.manifest, Artifact.qa["passed"])
        .join(Job, Job.id == Artifact.job_id)
        .where(*criteria)
        .order_by(Artifact.created_at.desc(), Artifact.id.desc())
        .limit(12)
    ).all()
    failures = session.execute(
        select(Job.error_code, func.count())
        .where(
            Job.created_at >= since,
            Job.status == "failed",
            Job.execution_snapshot["role"].astext == "product_creator",
            cohort == "mock" if simulation else cohort != "mock",
            Job.execution_snapshot["evaluation"].as_boolean().is_distinct_from(True),
        )
        .group_by(Job.error_code)
        .order_by(func.count().desc())
        .limit(8)
    ).all()
    return {
        "scope": "technical_production_not_business_results",
        "artifacts": total,
        "build_checks_passed": passed,
        "formats": [{"formats": formats or ["html"], "count": count} for formats, count in groups],
        "failures": [{"code": code, "jobs": count} for code, count in failures],
        "recent_versions": [
            {
                "artifact_id": str(artifact_id),
                "job_id": str(job_id),
                "lineage": manifest.get("lineage", {"product_id": str(artifact_id), "version": 1}),
                "engine_version": ((manifest.get("production") or {}).get("receipt") or {}).get(
                    "engine_version", "legacy"
                ),
                "adapters": ((manifest.get("production") or {}).get("receipt") or {}).get(
                    "adapters", []
                ),
                "technical_qa_passed": passed,
            }
            for artifact_id, job_id, manifest, passed in recent
        ],
        "limitations": "Format groups and recent versions are bounded; build checks are not "
        "independent Quality approval, usability or sales.",
    }


def compact_analysis(analysis):
    """Retain totals and error counts while bounding model context separately from API reports."""
    commerce = analysis.get("commerce", {"offers": [], "sales": {"groups": []}})
    return {
        "improvement_targets": analysis["improvement_targets"],
        "model_observations": {
            **analysis["model_observations"],
            "groups": analysis["model_observations"]["groups"][:12],
            "context_groups_omitted": max(0, len(analysis["model_observations"]["groups"]) - 12),
        },
        "production": {
            **analysis["production"],
            "recent_versions": analysis["production"]["recent_versions"][:3],
            "formats": analysis["production"]["formats"][:4],
            "failures": analysis["production"]["failures"][:4],
        },
        "cohort": analysis["cohort"],
        "commerce": {
            **commerce,
            "offers": commerce["offers"][:2],
            "sales": {
                **commerce["sales"],
                "groups": [
                    {**group, "source_ids": group["source_ids"][:4]}
                    for group in commerce["sales"]["groups"][:4]
                ],
            },
        },
        "window_days": analysis["window_days"],
        "agents": analysis["agents"][:9],
        "recurring_errors": analysis["recurring_errors"][:3],
        "source_jobs": analysis["source_jobs"][:6],
        "file_quality": analysis["file_quality"],
        "business": analysis["business"][:2],
        "strategy_status": analysis["strategy_status"],
        "strategy": analysis["strategy"],
        "conflicts": analysis["conflicts"],
        "memory_kinds": analysis["memory_kinds"],
        "history_limited": True,
    }
