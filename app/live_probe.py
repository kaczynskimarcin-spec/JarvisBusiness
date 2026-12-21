"""One paid probe, invoked only after explicit human approval. Never runs at startup."""

import argparse
import hashlib
import json
from decimal import Decimal

from sqlalchemy import select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide
from app.config import get_settings
from app.db import build_engine, session_factory
from app.execution import dispatch, enqueue_agent
from app.models import Agent, BudgetAccount, Job, ModelRoute
from app.openai_provider import OpenAIProvider
from app.queue import claim_job, finish_job
from app.registry import audit
from app.worker import execute_claim


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--approved-limit-pln", type=Decimal, required=True)
    parser.add_argument("--approval-ref", required=True)
    args = parser.parse_args()
    settings = get_settings()
    if args.approved_limit_pln != 10 or len(args.approval_ref) < 8:
        raise SystemExit("Exactly 10 PLN and an explicit approval reference are required")
    if settings.mode != "LIVE" or not settings.paid_calls_enabled or settings.api_budget <= 0:
        raise SystemExit("Explicit isolated LIVE configuration is required")
    if (
        settings.usd_pln_rate <= 0
        or settings.api_budget * settings.usd_pln_rate * Decimal("1.10") > 10
    ):
        raise SystemExit("The conservative PLN cap exceeds 10 PLN")
    engine = build_engine(settings)
    factory = session_factory(engine)
    key = "live-probe:" + hashlib.sha256(args.approval_ref.encode()).hexdigest()
    previous = {}
    job_id = None
    try:
        with factory.begin() as s:
            existing = s.scalar(select(Job).where(Job.idempotency_key == key))
            if existing:
                print(json.dumps({"status": "already_used", "job_id": str(existing.id)}))
                return
            accounts = [
                s.scalar(
                    select(BudgetAccount).where(BudgetAccount.key == account_key).with_for_update()
                )
                for account_key in sorted(["system", "agent:market-research"])
            ]
            agent = s.scalar(select(Agent).where(Agent.id == "market-research").with_for_update())
            route = s.scalar(
                select(ModelRoute)
                .where(
                    ModelRoute.role == agent.role,
                    ModelRoute.provider == "openai",
                    ModelRoute.complexity == 1,
                )
                .with_for_update()
            )
            for account in accounts:
                previous[account.key] = account.limit_usd
                account.limit_usd = settings.api_budget
            previous.update(
                task_limit=agent.task_limit_usd, route_enabled=route.enabled, route_id=route.id
            )
            agent.task_limit_usd = settings.api_budget
            route.enabled = True
            request = AgentJobCreate(
                agent_id=agent.id,
                provider="openai",
                complexity=1,
                max_cost_usd=settings.api_budget,
                max_output_tokens=256,
                max_attempts=1,
                timeout_seconds=30,
                text=json.dumps(
                    {
                        "niches": ["probe"],
                        "sources": [],
                        "instruction": "Schema probe; invent no facts.",
                    }
                ),
            )
            job, _ = enqueue_agent(s, request, key, settings)
            job_id = job.id
            s.flush()
            decide(
                s,
                job.approval_id,
                Decision(
                    decision="approve", reason="Owner one-time approval: " + args.approval_ref
                ),
            )
            audit(
                s,
                "live_probe.authorized",
                job.id,
                details={"cap_pln": "10", "approval_ref": args.approval_ref},
            )
        # Unbilled access check; no generation retry or silent model replacement.
        provider = OpenAIProvider(
            api_key=settings.openai_api_key.get_secret_value(), authorized=True
        )
        try:
            with factory() as s:
                model = s.get(Job, job_id).execution_snapshot["route"]["model"]
            provider.client.models.retrieve(model)
        finally:
            provider.close()
        claim = claim_job(factory, "owner-live-probe", settings=settings, only_job_id=job_id)
        if claim is None:
            raise RuntimeError("Live probe admission denied; inspect job audit")
        dispatch(factory, claim, settings)
        settings._job_timeout = claim.timeout_seconds
        outcome = execute_claim(claim, settings=settings)
        finish_job(factory, claim, outcome)
        with factory() as s:
            job = s.get(Job, job_id)
            print(
                json.dumps(
                    {"status": job.status, "job_id": str(job.id), "error_code": job.error_code}
                )
            )
    except Exception:
        if job_id is not None:
            with factory.begin() as s:
                job = s.get(Job, job_id, with_for_update=True)
                if job.status in {"queued", "waiting_approval"}:
                    job.status = "failed"
                    job.error_code = "live_probe_preflight_failed"
                    audit(s, "live_probe.preflight_failed", job.id, actor="worker")
        raise
    finally:
        if previous:
            with factory.begin() as s:
                for account_key in sorted(["system", "agent:market-research"]):
                    account = s.scalar(
                        select(BudgetAccount)
                        .where(BudgetAccount.key == account_key)
                        .with_for_update()
                    )
                    account.limit_usd = max(
                        previous[account_key], account.spent_usd + account.held_usd
                    )
                s.get(Agent, "market-research").task_limit_usd = previous["task_limit"]
                s.get(ModelRoute, previous["route_id"]).enabled = previous["route_enabled"]
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        raise SystemExit(1) from None
