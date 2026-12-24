"""A bounded four-job admission path using existing routing, queue and cost approvals."""

import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate
from app.capabilities import fingerprint
from app.commerce_engine import offer_context, validate_current_offer
from app.errors import DomainError
from app.execution import enqueue_agent
from app.models import CommerceOffer, Job, SourceObservation
from app.registry import audit
from app.research_engine import agent_source_view

ROLES = {
    "finance": "financial-analyst",
    "marketing": "marketing",
    "manager": "manager",
    "reviewer": "independent-reviewer",
}


def decision_jobs(session, offer):
    ids = offer.coordination.get("jobs", {})
    return {name: session.get(Job, uuid.UUID(value)) for name, value in ids.items()}


def independent_decisions(session, offer, *, require_real=False):
    jobs = decision_jobs(session, offer)
    if not {"finance", "marketing", "manager", "reviewer"} <= jobs.keys():
        return False
    if any(job is None or job.status != "succeeded" for job in jobs.values()):
        return False
    if any(job.agent_id != ROLES[name] for name, job in jobs.items()):
        return False
    if require_real and any(
        job.execution_snapshot["route"]["provider"] == "mock" for job in jobs.values()
    ):
        return False
    first, second = jobs["manager"], jobs["reviewer"]
    if first.payload != second.payload or first.id == second.id:
        return False
    if jobs["finance"].result.get("decision") not in {"viable", "conditional"}:
        return False
    if jobs["marketing"].result.get("claims_to_verify"):
        return False
    return all(
        job.result.get("recommendation") == "proceed" and not job.result.get("blockers")
        for job in (first, second)
    )


def start_coordination(session, offer, request, settings):
    if offer.coordination:
        if offer.coordination["request"] != request.model_dump(mode="json"):
            raise DomainError("commerce_coordination_already_started")
        return offer
    validate_current_offer(session, offer)
    now = session.scalar(select(func.now()))
    ids = [uuid.UUID(value) for value in offer.snapshot["facts"]["evidence_ids"]]
    sources = session.scalars(
        select(SourceObservation).where(
            SourceObservation.id.in_(ids),
            SourceObservation.expires_at > now,
        )
    ).all()
    common = {
        "brief": {
            "title": offer.snapshot["facts"]["title"],
            "goal": "Assess price, risks, legal readiness and commercial fit; do not publish",
        },
        "sources": [agent_source_view(source) for source in sources],
        "finance": offer.snapshot["pricing"]["finance"],
        "commerce_context": {
            **offer_context(offer),
            "customer": offer.snapshot["facts"]["customer"],
            "use_case": offer.snapshot["facts"]["use_case"],
            "rights_note": offer.snapshot["facts"]["rights_note"],
            "platform_requirements": offer.snapshot["platform_policy"]["requirements"],
            "manual_blockers": offer.snapshot["package"]["blockers"],
        },
    }
    state = {
        "request": request.model_dump(mode="json"),
        "phase": "analysis",
        "deadline": (now + timedelta(hours=24)).isoformat(),
        "input": common,
        "jobs": {},
        "maximum_jobs": 4,
    }
    for role in ("finance", "marketing"):
        context = dict(common)
        if role == "marketing":
            context["product"] = {
                "title": offer.snapshot["facts"]["title"],
                "description": offer.snapshot["package"]["fields"]["description"][:3000],
                "files": offer.snapshot["facts"]["files"],
            }
        job = submit(session, offer, role, context, state, settings)
        state["jobs"][role] = str(job.id)
    offer.coordination = state
    audit(session, "commerce.coordination_started", offer.id)
    return offer


def submit(session, offer, role, context, state, settings):
    from app.campaign_policy import for_offer

    request = state["request"]
    job, _ = enqueue_agent(
        session,
        AgentJobCreate(
            agent_id=ROLES[role],
            text=json.dumps(context, ensure_ascii=False),
            complexity=3 if role in {"manager", "reviewer"} else 2,
            provider=request["provider"],
            max_cost_usd=request["max_cost_usd_per_job"],
            max_output_tokens=4096,
            max_attempts=1,
            timeout_seconds=120,
            stage=f"commerce:{offer.id}:{role}",
        ),
        f"commerce:{offer.id}:{role}",
        settings,
        campaign_id=for_offer(session, offer),
    )
    return job


def advance_one(session, offer, settings):
    state = {**offer.coordination, "jobs": dict(offer.coordination["jobs"])}
    if datetime.fromisoformat(state["deadline"]) <= session.scalar(select(func.now())):
        offer.coordination = {**state, "phase": "expired"}
        return
    validate_current_offer(session, offer)
    jobs = decision_jobs(session, offer)
    if any(job is None or job.status == "failed" for job in jobs.values()):
        offer.coordination = {**state, "phase": "blocked", "reason": "job_failed_or_missing"}
        return
    if not all(job.status == "succeeded" for job in jobs.values()):
        return
    if state["phase"] == "analysis":
        shared = {
            **state["input"],
            "financial_analysis": jobs["finance"].result,
            "commerce_context": {
                **state["input"]["commerce_context"],
                "marketing_recommendation": {
                    key: jobs["marketing"].result.get(key)
                    for key in ("title", "channels", "claims_to_verify")
                },
            },
        }
        # Both first assessments receive exactly one frozen package, with no prior decision.
        for role in ("manager", "reviewer"):
            job = submit(session, offer, role, shared, state, settings)
            state["jobs"][role] = str(job.id)
        state["first_input_hash"] = fingerprint(shared)
        state["phase"] = "decisions"
    elif state["phase"] == "decisions":
        state["phase"] = "reviewed" if independent_decisions(session, offer) else "rejected"
    offer.coordination = state


def advance_commerce(factory, settings):
    with factory.begin() as session:
        offers = session.scalars(
            select(CommerceOffer)
            .where(
                CommerceOffer.coordination["phase"].astext.in_(["analysis", "decisions"]),
            )
            .order_by(CommerceOffer.created_at)
            .with_for_update(skip_locked=True)
            .limit(10)
        ).all()
        for offer in offers:
            try:
                with session.begin_nested():
                    from app.campaign_policy import for_offer, paused

                    if paused(session, for_offer(session, offer)):
                        continue
                    advance_one(session, offer, settings)
                    session.flush()
            except Exception as exc:
                from app.controller_runtime import failure_code

                code = failure_code(exc)
                offer.coordination = {**offer.coordination, "phase": "blocked", "reason": code}
                audit(
                    session,
                    "commerce.coordination_blocked",
                    offer.id,
                    actor="worker",
                    details={"code": code, "error_type": type(exc).__name__},
                )


def review_view(session, offer):
    return {
        "phase": offer.coordination.get("phase", "not_started"),
        "deadline": offer.coordination.get("deadline"),
        "independent_recommendation": independent_decisions(session, offer),
        "real_independent_recommendation": independent_decisions(session, offer, require_real=True),
        "jobs": [
            {
                "role": role,
                "id": str(job.id),
                "status": job.status,
                "simulation": job.execution_snapshot["route"]["provider"] == "mock",
                "result": job.result,
                "error_code": job.error_code,
            }
            for role, job in decision_jobs(session, offer).items()
            if job
        ],
    }
