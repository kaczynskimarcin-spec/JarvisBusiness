"""Read-time team analysis over canonical Run/CostEntry/Job data, with separate cohorts."""

import json
import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import DateTime, String, cast, func, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by

from app.models import (
    Agent,
    Artifact,
    CostEntry,
    Job,
    LearningProposal,
    ResearchPortfolio,
    Run,
    SharedExperience,
    SourceObservation,
    TaskConflict,
    Workflow,
)


def terminal_revision():
    """SQL fingerprint excludes narrative and changes when a retained job finishes or retries."""
    states = (
        select(
            func.md5(
                func.coalesce(
                    func.string_agg(
                        func.concat_ws(":", cast(Job.id, String), Job.status, Job.error_code),
                        aggregate_order_by(",", Job.id),
                    ),
                    "",
                )
            )
        )
        .where(Job.execution_snapshot["workflow_id"].astext == cast(Workflow.id, String))
        .correlate(Workflow)
        .scalar_subquery()
    )
    return func.md5(func.concat_ws("|", Workflow.status, Workflow.error_code, states))


def capture_terminal_campaigns(factory):
    """Free host analysis survives failed controllers; it never schedules a paid model call."""
    from app.controller_runtime import failure_code
    from app.registry import audit
    from app.team_memory import remember

    revision = terminal_revision()
    recorded = (
        select(SharedExperience.id)
        .where(
            SharedExperience.workflow_id == Workflow.id,
            SharedExperience.content["campaign_review"]["revision"].astext == revision,
        )
        .correlate(Workflow)
        .exists()
    )
    with factory.begin() as session:
        rows = session.execute(
            select(Workflow, revision)
            .where(
                Workflow.status.in_(["completed", "failed", "stopped"]),
                ~recorded,
            )
            .order_by(Workflow.created_at, Workflow.id)
            .with_for_update(of=Workflow, skip_locked=True)
            .limit(10)
        ).all()
        for workflow, version in rows:
            try:
                with session.begin_nested():
                    report = campaign_postmortem(session, workflow)
                    remember(
                        session,
                        f"workflow:{workflow.id}:postmortem:{version}",
                        "outcome",
                        {
                            "summary": (
                                f"{workflow.status}: {workflow.error_code or 'terminal campaign'}"
                            ),
                            "record_state": "simulation" if report["simulation"] else "confirmed",
                            "verification": "host_campaign_facts_not_causal_analysis",
                            "campaign_review": {
                                **report,
                                "revision": version,
                                "analysis_status": "pending_authorized_learning",
                            },
                        },
                        workflow_id=workflow.id,
                        simulation=report["simulation"],
                    )
            except Exception as exc:
                audit(
                    session,
                    "learning.campaign_capture_failed",
                    workflow.id,
                    actor="worker",
                    details={"code": failure_code(exc)},
                )
    capture_terminal_research(factory)


def capture_terminal_research(factory):
    """Include campaigns that terminate before any agent task can be admitted."""
    from app.registry import audit
    from app.team_memory import remember

    revision = func.md5(
        func.concat_ws("|", ResearchPortfolio.status, cast(ResearchPortfolio.state, String))
    )
    recorded = (
        select(SharedExperience.id)
        .where(
            SharedExperience.content["campaign_review"]["research_portfolio_id"].astext
            == cast(ResearchPortfolio.id, String),
            SharedExperience.content["campaign_review"]["revision"].astext == revision,
        )
        .correlate(ResearchPortfolio)
        .exists()
    )
    with factory.begin() as session:
        rows = session.execute(
            select(ResearchPortfolio, revision)
            .where(
                ResearchPortfolio.status.in_(
                    ["completed", "failed", "stopped", "expired", "insufficient_evidence"]
                ),
                ~recorded,
            )
            .order_by(ResearchPortfolio.created_at, ResearchPortfolio.id)
            .with_for_update(of=ResearchPortfolio, skip_locked=True)
            .limit(10)
        ).all()
        for root, version in rows:
            try:
                with session.begin_nested():
                    execution = root.state.get("execution", {})
                    simulation = execution.get("provider") == "mock" or bool(
                        root.state.get("integration_test")
                    )
                    report = {
                        "version": 1,
                        "revision": version,
                        "research_portfolio_id": str(root.id),
                        "purpose": "research",
                        "terminal_status": root.status,
                        "simulation": simulation,
                        "analysis_status": "pending_authorized_learning",
                        "source_jobs": [],
                        "observed_errors": [],
                        "research_metrics": {
                            key: root.state.get(key)
                            for key in ("requests_used", "queries_processed", "source_yield")
                        },
                        "candidate_count": len(root.state.get("candidates", [])),
                        "analysis_workflow_count": len(root.state.get("analysis_workflows", [])),
                        "unexploited_opportunities": [
                            "No qualified evidence means no forced product selection; "
                            "revisit source coverage"
                        ]
                        if root.status == "insufficient_evidence"
                        else [],
                        "root_cause_status": (
                            "Source yield is observed; market demand remains unknown"
                        ),
                    }
                    remember(
                        session,
                        f"research:{root.id}:postmortem:{version}",
                        "outcome",
                        {
                            "summary": f"Research closed: {root.status}",
                            "record_state": "simulation" if simulation else "confirmed",
                            "verification": "host_research_facts_not_causal_analysis",
                            "campaign_review": report,
                        },
                        simulation=simulation,
                    )
            except Exception:
                audit(
                    session,
                    "learning.research_capture_failed",
                    root.id,
                    actor="worker",
                    details={"code": "campaign_capture_failed"},
                )


def record_campaign(session, workflow, status, code):
    """The same free report, written before a campaign closes so Learning can read it."""
    from app.team_memory import remember

    key = f"workflow:{workflow.id}:postmortem:closing"
    report = {
        **campaign_postmortem(session, workflow),
        "terminal_status": status,
        "controller_error": code,
    }
    remember(
        session,
        key,
        "outcome",
        {
            "summary": f"{status}: {code or 'terminal campaign'}",
            "record_state": "simulation" if report["simulation"] else "confirmed",
            "verification": "host_campaign_facts_not_causal_analysis",
            "campaign_review": {
                **report,
                "revision": "closing",
                "analysis_status": "pending_authorized_learning",
            },
        },
        workflow_id=workflow.id,
        simulation=report["simulation"],
    )
    return session.scalar(select(SharedExperience.id).where(SharedExperience.event_key == key))


def settle_report(session, workflow):
    """Bind the closing report to the final state, so the same ending is not reported twice."""
    session.flush()
    row = session.scalar(
        select(SharedExperience).where(
            SharedExperience.event_key == f"workflow:{workflow.id}:postmortem:closing"
        )
    )
    if row:
        version = session.scalar(select(terminal_revision()).where(Workflow.id == workflow.id))
        review = {**row.content["campaign_review"], "revision": version}
        row.content = {**row.content, "campaign_review": review}


def campaign_postmortem(session, workflow):
    """Facts, blocked opportunities and hypotheses remain separate; no inferred sales."""
    from collections import Counter

    jobs = session.scalars(
        select(Job)
        .where(Job.execution_snapshot["workflow_id"].astext == str(workflow.id))
        .order_by(Job.created_at, Job.id)
    ).all()
    costs = session.execute(
        select(
            CostEntry.currency,
            func.coalesce(func.sum(CostEntry.amount), 0),
            func.count().filter(CostEntry.amount.is_(None)),
        )
        .join(Run, Run.id == CostEntry.run_id)
        .join(Job, Job.id == Run.job_id)
        .where(Job.execution_snapshot["workflow_id"].astext == str(workflow.id))
        .group_by(CostEntry.currency)
        .order_by(CostEntry.currency)
    ).all()
    roles = {job.execution_snapshot.get("role") for job in jobs if job.status == "succeeded"}
    failures = Counter(
        job.error_code or "unclassified_failure" for job in jobs if job.status == "failed"
    )
    decisions = [
        {
            "job_id": str(job.id),
            "agent": job.agent_id,
            "recommendation": job.result.get("recommendation"),
            "blocker_count": len(job.result.get("blockers", [])),
            "blockers": [str(item)[:200] for item in job.result.get("blockers", [])[:3]],
            "reasons": [str(item)[:200] for item in job.result.get("reasons", [])[:3]],
        }
        for job in jobs
        if job.status == "succeeded"
        and job.result
        and job.execution_snapshot.get("role") in {"manager", "independent_reviewer"}
    ]
    quality = [
        {
            "job_id": str(job.id),
            "verdict": (job.result or {}).get("verdict"),
            "requirements_passed": (job.result or {}).get("product_review", {}).get("passed"),
            "file_checks_passed": (job.result or {}).get("file_checks", {}).get("passed"),
            "defects": [
                {
                    "severity": issue.get("severity"),
                    "description": str(issue.get("description", ""))[:200],
                }
                for issue in (job.result or {}).get("issues", [])[:4]
            ],
        }
        for job in jobs
        if job.execution_snapshot.get("role") == "quality"
    ]
    opportunities = []
    if "product_creator" in roles and "quality" not in roles:
        opportunities.append("Created artifact has no completed independent Quality assessment")
    if "market_research" in roles and "financial_analyst" not in roles:
        opportunities.append(
            "Research has no completed financial analysis; viability remains unknown"
        )
    if any(item["recommendation"] == "research_more" for item in decisions):
        opportunities.append("Evidence gaps require a new observation, not repeated persuasion")
    baseline = session.scalar(
        select(SharedExperience)
        .where(
            SharedExperience.content["campaign_review"]["purpose"].astext
            == workflow.brief.get("purpose", "business"),
            SharedExperience.workflow_id != workflow.id,
            SharedExperience.simulation.is_(
                workflow.provider == "mock" or bool(workflow.brief.get("integration_test"))
            ),
            SharedExperience.content["campaign_review"].is_not(None),
        )
        .order_by(SharedExperience.created_at.desc(), SharedExperience.id.desc())
        .limit(1)
    )
    return {
        "version": 1,
        "workflow_id": str(workflow.id),
        "purpose": workflow.brief.get("purpose", "business"),
        "terminal_status": workflow.status,
        "controller_error": workflow.error_code,
        "simulation": workflow.provider == "mock"
        or bool(workflow.brief.get("integration_test"))
        or any(job.execution_snapshot.get("integration_test") for job in jobs),
        "job_counts": dict(Counter(job.status for job in jobs)),
        "source_jobs": [
            {
                "id": str(job.id),
                "agent": job.agent_id,
                "status": job.status,
                "error": job.error_code,
                "model": job.execution_snapshot.get("route", {}).get("model"),
                "prompt_id": job.execution_snapshot.get("prompt_id"),
            }
            for job in jobs[:100]
        ],
        "omitted_jobs": max(0, len(jobs) - 100),
        "observed_errors": [
            {"code": code, "jobs": count} for code, count in sorted(failures.items())
        ],
        "decisions": decisions[-6:],
        "quality": quality[-3:],
        "finance": [
            {
                "job_id": str(job.id),
                "decision": (job.result or {}).get("decision"),
                "data_status": (job.result or {}).get("calculations", {}).get("status"),
            }
            for job in jobs
            if job.execution_snapshot.get("role") == "financial_analyst"
        ][-3:],
        "costs": [
            {"currency": currency, "known_total": str(total), "unknown_entries": unknown}
            for currency, total, unknown in costs
        ],
        "unexploited_opportunities": opportunities,
        "baseline_report_id": str(baseline.id) if baseline else None,
        "comparison_status": "historical_observation_not_matched_experiment"
        if baseline
        else "no_baseline",
        "business_effectiveness": "Not established by execution success or technical QA",
        "root_cause_status": "Error codes are observed; causal explanations require review",
    }


def pending_campaign_reviews(session, *, simulation, report_ids=()):
    failed_reservation = (
        select(Job.id)
        .where(
            cast(Job.id, String)
            == SharedExperience.content["campaign_review"]["learning_job_id"].astext,
            Job.status == "failed",
        )
        .correlate(SharedExperience)
        .exists()
    )
    rows = session.scalars(
        select(SharedExperience)
        .where(
            SharedExperience.id.in_([uuid.UUID(str(value)) for value in report_ids])
            if report_ids
            else SharedExperience.simulation.is_(simulation),
            or_(
                SharedExperience.content["campaign_review"]["analysis_status"].astext
                == "pending_authorized_learning",
                (
                    SharedExperience.content["campaign_review"]["analysis_status"].astext
                    == "reserved"
                )
                & failed_reservation,
            ),
        )
        .order_by(SharedExperience.created_at, SharedExperience.id)
        .with_for_update(skip_locked=True)
        .limit(3)
    ).all()
    return [
        {
            "report_id": str(row.id),
            **row.content["campaign_review"],
            "source_jobs": sorted(
                row.content["campaign_review"]["source_jobs"],
                key=lambda item: item["status"] != "failed",
            )[:6],
            "source_jobs_bounded": True,
        }
        for row in rows
    ]


def improvement_history(session, *, simulation):
    rows = session.scalars(
        select(SharedExperience)
        .where(
            SharedExperience.kind == "improvement",
            SharedExperience.simulation.is_(simulation),
        )
        .order_by(SharedExperience.created_at.desc(), SharedExperience.id.desc())
        .limit(6)
    ).all()
    changes = [
        {
            "id": str(row.id),
            "plan": row.content.get("plan"),
            "active": row.content.get("active", False),
            "rolled_back": row.content.get("rolled_back", False),
            "evaluation": {
                key: row.content.get("evaluation", {}).get(key)
                for key in (
                    "passed",
                    "simulation",
                    "criteria",
                    "critical_regression",
                    "final_review",
                )
            },
        }
        for row in rows
    ]
    prompts = session.scalars(
        select(LearningProposal)
        .join(Job, Job.id == LearningProposal.source_job_id)
        .where(
            Job.execution_snapshot["route"]["provider"].astext == "mock"
            if simulation
            else Job.execution_snapshot["route"]["provider"].astext != "mock"
        )
        .order_by(LearningProposal.created_at.desc(), LearningProposal.id.desc())
        .limit(6)
    ).all()
    return changes + [
        {
            "id": str(row.id),
            "scope": "instructions",
            "agent": row.agent_id,
            "prompt_id": str(row.prompt_id),
            "review_verdict": row.review_verdict,
            "evaluation": {
                key: row.evaluation.get(key)
                for key in (
                    "passed",
                    "simulation",
                    "criteria",
                    "final_review",
                    "business",
                    "critical_regression",
                    "rolled_back",
                    "criteria_results",
                    "quality_gain",
                    "baseline_prompt_id",
                    "grading",
                )
            },
            "measured_comparison": {
                "pairs": len(row.evaluation.get("measurements", [])),
                **{
                    key: str(
                        sum(
                            (
                                Decimal(str(item[key]))
                                for item in row.evaluation.get("measurements", [])
                                if item.get(key) is not None
                            ),
                            Decimal(0),
                        )
                    )
                    if row.evaluation.get("measurements")
                    and all(item.get(key) is not None for item in row.evaluation["measurements"])
                    else None
                    for key in (
                        "baseline_cost_usd",
                        "candidate_cost_usd",
                        "baseline_seconds",
                        "candidate_seconds",
                    )
                },
            },
        }
        for row in prompts
    ]


def team_analysis(session, *, simulation=False, days=30, campaign_review_ids=()):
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
        Job.execution_snapshot["integration_test"].as_boolean().is_distinct_from(True),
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
        "campaign_reviews": pending_campaign_reviews(
            session, simulation=simulation, report_ids=campaign_review_ids
        ),
        "improvement_history": improvement_history(session, simulation=simulation),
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
        Artifact.manifest["simulation"].as_boolean().is_(True if simulation else False),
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
            Job.execution_snapshot["integration_test"].as_boolean().is_distinct_from(True),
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
        "campaign_reviews": analysis.get("campaign_reviews", []),
        "improvement_history": analysis.get("improvement_history", []),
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
