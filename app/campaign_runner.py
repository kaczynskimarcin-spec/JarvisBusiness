"""One explicitly approved real research campaign through the existing queue and worker."""

import argparse
import json
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide
from app.campaign import (
    ROOT,
    choose_shortlist,
    deep_context,
    digest,
    financial_context,
    independent_context,
    pack_sources,
)
from app.config import get_settings
from app.db import build_engine, session_factory
from app.errors import DomainError
from app.execution import dispatch, enqueue_agent
from app.models import Agent, BudgetAccount, CostEntry, Job, ModelRoute, ResearchPortfolio
from app.openai_provider import OpenAIProvider
from app.queue import claim_job, finish_job
from app.registry import audit
from app.research import normalize
from app.worker import execute_claim


def validate_approval(args, plan, sources, catalog, settings):
    quote = plan["quote"]
    if (
        args.approved_limit_pln != 10
        or len(args.approval_ref) < 8
        or args.approved_plan_sha256 != digest(plan)
        or plan["sources_sha256"] != digest(sources)
        or plan["catalog_sha256"] != digest(catalog)
        or plan.get("routing_sha256")
        != digest(json.loads((ROOT / "config/routing_policy.json").read_text()))
        or datetime.fromisoformat(quote["quote_expires_at"]) <= datetime.now(UTC)
        or settings.mode != "LIVE"
        or not settings.paid_calls_enabled
        or settings.api_budget != Decimal(quote["runtime_cap_usd"])
        or quote["maximum_model_requests"] > 23
        or plan["campaign"]["scope"] != "research_only"
        or settings.usd_pln_rate != Decimal(quote["fx_rate"])
    ):
        raise ValueError("Explicit valid owner scope, current quote and isolated LIVE are required")
    if (
        settings.api_budget
        * settings.usd_pln_rate
        * (1 + Decimal(quote["fx_buffer"]))
        * (1 + Decimal(quote["billing_buffer"]))
        > 10
    ):
        raise ValueError("PLN cap exceeded")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--approved-limit-pln", type=Decimal, required=True)
    parser.add_argument("--approved-plan-sha256", required=True)
    parser.add_argument("--approval-ref", required=True)
    args = parser.parse_args()
    plan = json.loads(Path("/reports/plan.json").read_text())
    sources = json.loads(Path("/reports/sources.json").read_text())
    catalog = json.loads(Path("/app/config/models.json").read_text())
    settings = get_settings()
    quote = plan["quote"]
    validate_approval(args, plan, sources, catalog, settings)
    # Keep raw observations for audit, but never send excluded search noise to models.
    source_ids = set(plan["source_ids"])
    sources = [row for row in sources if row["id"] in source_ids]
    with OpenAIProvider(
        api_key=settings.openai_api_key.get_secret_value(), authorized=True
    ).client as client:
        for model in {step["model"] for step in quote["steps"]}:
            client.models.retrieve(model)  # Metadata only; no generation retry or substitution.
    engine = build_engine(settings)
    factory = session_factory(engine)
    prefix = "campaign:" + digest(args.approval_ref)[:32]
    root_key = "api-pilot:" + digest(plan)
    previous_accounts, previous_agents, previous_routes = {}, {}, {}
    job_ids = []
    deadline = time.monotonic() + 900
    lock = engine.connect()
    lock_key = 7349910041  # Serialize temporary policy configuration across live campaigns.
    if not lock.scalar(select(func.pg_try_advisory_lock(lock_key))):
        lock.close()
        raise ValueError("Campaign approval already in use")
    try:
        with factory.begin() as s:
            if s.scalar(
                select(ResearchPortfolio.id).where(ResearchPortfolio.idempotency_key == root_key)
            ):
                print(json.dumps({"status": "approval_already_used", "generation_requests": 0}))
                return
            from app.campaign_policy import request_activation
            from app.research_contracts import PortfolioCreate
            from app.research_engine import create_portfolio

            root = create_portfolio(
                s,
                PortfolioCreate.model_validate(
                    {
                        "title": plan["campaign"]["id"],
                        "seeds": [
                            {"query": c["query"], "category": "utility_3d"}
                            for c in plan["candidates"][:5]
                        ],
                        "adapters": ["owner_import"],
                        "max_requests": 1,
                        "targets": plan["campaign"].get(
                            "targets", {"discovery": 100, "deep_analysis": 10, "products": 0}
                        ),
                        "execution": {
                            "provider": "openai",
                            "max_cost_usd": quote["runtime_cap_usd"],
                            "max_job_cost_usd": str(
                                max(Decimal(step["upper_per_job_usd"]) for step in quote["steps"])
                            ),
                            "max_jobs": quote["maximum_model_requests"],
                        },
                    }
                ),
                root_key,
            )
            root.status = "analyzing"
            root.deadline = min(root.deadline, datetime.fromisoformat(quote["quote_expires_at"]))
            root.state = {**root.state, "approved_plan_sha256": digest(plan)}
            campaign_id = str(root.id)
            decide(
                s,
                request_activation(s, root).id,
                Decision(decision="approve", reason=args.approval_ref),
            )
            agent_ids = sorted({step["agent_id"] for step in quote["steps"]})
            for key in sorted(["system"] + ["agent:" + agent_id for agent_id in agent_ids]):
                account = s.scalar(
                    select(BudgetAccount).where(BudgetAccount.key == key).with_for_update()
                )
                if account.blocked or account.spent_usd + account.held_usd > settings.api_budget:
                    raise ValueError("Budget blocked or previously committed")
                previous_accounts[key] = account.limit_usd
                account.limit_usd = settings.api_budget
            for agent_id in agent_ids:
                agent = s.get(Agent, agent_id, with_for_update=True)
                pinned = next(a for a in plan["agents"] if a["id"] == agent_id)
                if (
                    str(agent.active_prompt_id) != pinned["active_prompt_id"]
                    or agent.policy_revision != pinned["policy_revision"]
                ):
                    raise ValueError("Approved agent instructions or policy changed")
                previous_agents[agent_id] = agent.task_limit_usd
                agent.task_limit_usd = settings.api_budget
            for step in quote["steps"]:
                route_id = f"{step['agent_id']}.openai.{step['complexity']}"
                if route_id in previous_routes:
                    continue
                route = s.get(ModelRoute, route_id, with_for_update=True)
                expected = next(m for m in catalog["models"].values() if m["id"] == step["model"])
                if (
                    route.model != step["model"]
                    or route.max_input_tokens < step.get("max_input_tokens", 16384)
                    or route.max_output_tokens < step["max_output_tokens"]
                    or route.input_per_million != Decimal(expected["input"])
                    or route.output_per_million != Decimal(expected["output"])
                    or route.cached_input_per_million != Decimal(expected["cached"])
                ):
                    raise ValueError("Approved route changed")
                previous_routes[route_id] = route.enabled
                route.enabled = True
            audit(
                s,
                "campaign.authorized",
                plan["campaign"]["id"],
                details={
                    "approval_ref": args.approval_ref,
                    "plan_sha256": digest(plan),
                    "cap_pln": "10",
                    "maximum_requests": quote["maximum_model_requests"],
                    "scope": "research_only",
                },
            )

        def execute(phase, number, context, source_ids=()):
            if time.monotonic() >= deadline or len(job_ids) >= quote["maximum_model_requests"]:
                raise ValueError("Campaign deadline or request limit")
            step = next(s for s in quote["steps"] if s["phase"] == phase)
            with factory.begin() as s:
                job, created = enqueue_agent(
                    s,
                    AgentJobCreate(
                        agent_id=step["agent_id"],
                        provider="openai",
                        complexity=step["complexity"],
                        text=json.dumps(context, ensure_ascii=False),
                        max_attempts=1,
                        timeout_seconds=90,
                        max_output_tokens=step["max_output_tokens"],
                        max_input_tokens=step.get("max_input_tokens", 16384),
                        max_cost_usd=Decimal(step["upper_per_job_usd"]),
                        stage=f"{plan['campaign']['id']}:{phase}:{number}",
                    ),
                    f"{prefix}:{phase}:{number}",
                    settings,
                    campaign_id=campaign_id,
                )
                if created:
                    from app.telemetry import campaign_handoffs

                    campaign_handoffs(s, campaign_id, job, source_ids)
                job_id = job.id
                pinned = next(a for a in plan["agents"] if a["id"] == step["agent_id"])
                if (
                    job.execution_snapshot["prompt_id"] != pinned["active_prompt_id"]
                    or job.execution_snapshot["policy_revision"] != pinned["policy_revision"]
                ):
                    raise ValueError("Approved agent changed during campaign")
                if job.execution_snapshot["route"]["id"] != (
                    f"{step['agent_id']}.openai.{step['complexity']}"
                ):
                    raise ValueError("Admission selected an unapproved route")
                decide(s, job.approval_id, Decision(decision="approve", reason=args.approval_ref))
            job_ids.append(job_id)
            claim = claim_job(factory, "owner-real-campaign", settings=settings, only_job_id=job_id)
            if claim is None:
                raise ValueError("Campaign job admission denied")
            try:
                dispatch(factory, claim, settings)
                settings._job_timeout = claim.timeout_seconds
                outcome = execute_claim(claim, settings=settings)
            except DomainError as exc:
                outcome = {
                    "status": "failed",
                    "billing": "not_sent",
                    "error_code": exc.code,
                    "retryable": False,
                }
            if not finish_job(factory, claim, outcome):
                raise ValueError("Campaign result fenced; inspect held cost")
            with factory() as s:
                job = s.get(Job, job_id)
                if job.status != "succeeded":
                    raise ValueError("Campaign stopped: " + str(job.error_code))
                return job.result

        candidates = plan["candidates"]
        screening = []
        screening_jobs = {}
        for start in range(0, len(candidates), 10):
            batch = candidates[start : start + 10]
            names = [c["niche"] for c in batch]
            # One source per niche first; remaining source coverage stays in the full register.
            batch_sources = [
                next((r for r in sources if r["niche"] == name), None) for name in names
            ]
            result = execute(
                "screen",
                start // 10,
                {
                    "niches": names,
                    "sources": pack_sources([r for r in batch_sources if r]),
                    "instruction": "Screen hypotheses for needs. Cite only supplied IDs. "
                    "Discard unsupported niches; no invented sales or scores. Return findings.",
                },
            )
            screening += result["findings"]
            for finding in result["findings"]:
                screening_jobs[normalize(finding["niche"])] = job_ids[-1]
        shortlist = choose_shortlist(screening, candidates)
        target = plan["campaign"].get("targets", {}).get("deep_analysis", 10)
        shortlist = shortlist[:target]
        if not shortlist:
            raise ValueError("No supported hypothesis; collect evidence before continuing")
        deep = []
        deep_jobs = []
        for index, finding in enumerate(shortlist):
            niche_sources = [r for r in sources if r["niche"] == finding["niche"]][:3]
            result = execute(
                "deep",
                index,
                deep_context(finding, niche_sources),
                source_ids=[screening_jobs[finding["niche"]]],
            )
            count_before = len(deep)
            deep += [
                {**f, "niche": finding["niche"]}
                for f in result["findings"]
                if normalize(f["niche"]) == finding["niche"]
            ][:1]
            if len(deep) > count_before:
                deep_jobs.append(job_ids[-1])
        compact = [
            {
                "niche": f["niche"],
                "customer": f["customer"][:60],
                "need": f["need"][:100],
                "opportunity": f["opportunity"][:100],
                "evidence_ids": f["evidence_ids"][:1],
                "confidence": f["confidence"],
                "unknowns": [str(value)[:100] for value in f["unknowns"][:1]],
                "score": None,
            }
            for f in deep
        ]
        refs = {ref for f in compact for ref in f["evidence_ids"]}
        shared_sources = [
            r for r in sources if r["id"] in refs or r["niche"] == "marketplace-platforms"
        ]
        financial = execute(
            "finance",
            0,
            financial_context(plan["campaign"]["id"], compact, shared_sources),
            source_ids=deep_jobs,
        )
        finance_job = job_ids[-1]
        shared = independent_context(plan["campaign"]["id"], compact, shared_sources, financial)
        manager = execute("manager", 0, shared, source_ids=[*deep_jobs, finance_job])
        reviewer = execute(
            "reviewer", 0, shared, source_ids=[*deep_jobs, finance_job]
        )  # Same evidence; no Manager output or prior memory.
        learning = None
        if any(step["phase"] == "learning" for step in quote["steps"]):
            learning = execute(
                "learning",
                0,
                {
                    "brief": {
                        "campaign_id": campaign_id,
                        "scope": "Research-only lessons, no activation or sales claims",
                        "independent_decisions": {"manager": manager, "reviewer": reviewer},
                    },
                    "observed_performance": {},
                },
                source_ids=list(job_ids),
            )
        with factory.begin() as s:
            jobs = [
                s.get(Job, job_id)
                for job_id in job_ids
                if s.get(Job, job_id).agent_id in {"manager", "independent-reviewer"}
            ]
            if jobs[0].payload != jobs[1].payload:
                raise ValueError("First decision inputs must be identical")
            # Job.active_run_id is cleared at finalize: use Runs for completed cost reporting.
            from app.models import Run

            costs = s.scalars(
                select(CostEntry)
                .join(Run, Run.id == CostEntry.run_id)
                .where(Run.job_id.in_(job_ids))
            ).all()
            if len(costs) != len(job_ids) or any(c.amount is None for c in costs):
                raise ValueError("Campaign billing needs reconciliation")
            result = {
                "status": "completed",
                "simulation": False,
                "published": False,
                "campaign_id": plan["campaign"]["id"],
                "plan_sha256": digest(plan),
                "job_ids": [str(j) for j in job_ids],
                "shortlist": compact,
                "manager": manager,
                "reviewer": reviewer,
                "financial": financial,
                "learning": learning,
                "actual_cost_usd": str(sum(c.amount for c in costs)),
                "independent_first_inputs_equal": True,
                "scope": "real research, no products or sales claimed",
            }
            audit(s, "campaign.completed", plan["campaign"]["id"], details={"jobs": len(job_ids)})
        Path("/reports/result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(
            json.dumps(
                {
                    k: v
                    for k, v in result.items()
                    if k not in ("shortlist", "manager", "reviewer", "financial", "learning")
                }
            )
        )
    finally:
        with factory.begin() as s:
            root = s.scalar(
                select(ResearchPortfolio)
                .where(ResearchPortfolio.idempotency_key == root_key)
                .with_for_update()
            )
            if root:
                root.status = (
                    "stopped"  # Seal the one-time scope, including failure/uncertain cost.
                )
            for key in sorted(previous_accounts):
                account = s.get(BudgetAccount, key, with_for_update=True)
                account.limit_usd = max(
                    previous_accounts[key], account.spent_usd + account.held_usd
                )
            for agent_id, limit in previous_agents.items():
                s.get(Agent, agent_id).task_limit_usd = limit
            for route_id, enabled in previous_routes.items():
                s.get(ModelRoute, route_id).enabled = enabled
        lock.execute(select(func.pg_advisory_unlock(lock_key)))
        lock.close()
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "stopped", "error_type": type(error).__name__}))
        raise SystemExit(1) from None
