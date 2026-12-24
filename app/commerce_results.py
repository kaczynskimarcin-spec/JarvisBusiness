"""Owner-attested, nonoverlapping sales reports in the canonical source registry."""

import hashlib
import json
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import DateTime, cast, func, select
from sqlalchemy.dialects.postgresql import insert

from app.agent_schemas import AgentJobCreate
from app.capabilities import fingerprint
from app.commerce_adapters import get_adapter
from app.commerce_engine import get_offer, offer_context
from app.errors import DomainError
from app.execution import enqueue_agent
from app.models import CommercePublication, SourceObservation, Workflow
from app.registry import audit
from app.research import normalize
from app.team_memory import remember
from app.tools import performance_metrics


def import_sales(session, request):
    publication = session.get(CommercePublication, request.publication_id)
    if not publication or publication.status not in {
        "owner_reported_live",
        "owner_reported_withdrawn",
        "owner_reported_superseded",
    }:
        raise DomainError("commerce_publication_receipt_required")
    offer = get_offer(session, publication.offer_id)
    if offer.snapshot["simulation"] or not publication.receipt:
        raise DomainError("commerce_real_sales_attribution_required", 422)
    if not get_adapter(offer.platform).accepts_receipt_url(str(request.source_url)):
        raise DomainError("commerce_report_origin_not_supported", 422)
    if request.currency != offer.snapshot["pricing"]["currency"]:
        raise DomainError("commerce_report_currency_mismatch", 422)
    now = session.scalar(select(func.now()))
    if request.period_end > now:
        raise DomainError("commerce_future_sales_report", 422)
    identity = {
        "platform": offer.platform,
        "account_reference": publication.intent["account_reference"],
        "external_product_id": publication.receipt["external_product_id"],
    }
    scope_hash = fingerprint(identity)
    session.execute(
        select(
            func.pg_advisory_xact_lock(
                int.from_bytes(bytes.fromhex(scope_hash)[:8], signed=True),
            )
        )
    )
    data = {
        "schema": "v1",
        **request.model_dump(mode="json"),
        **identity,
        "offer_id": str(offer.id),
        "artifact_id": str(offer.artifact_id),
        "product_id": offer.product_id,
        "scope_hash": scope_hash,
        "verification": "owner_attested_not_platform_verified",
    }
    digest = fingerprint(
        {
            **identity,
            "start": request.period_start.isoformat(),
            "end": request.period_end.isoformat(),
        }
    )
    key = hashlib.sha256(("commerce-report:" + digest).encode()).hexdigest()
    existing = session.scalar(select(SourceObservation).where(SourceObservation.fingerprint == key))
    if existing:
        if existing.provenance["commerce_outcome"] != data:
            raise DomainError("commerce_sales_report_conflict")
        return existing
    outcome = SourceObservation.provenance["commerce_outcome"]
    overlap = session.scalar(
        select(SourceObservation.id)
        .where(
            outcome["scope_hash"].astext == scope_hash,
            cast(outcome["period_start"].astext, DateTime(timezone=True)) < request.period_end,
            cast(outcome["period_end"].astext, DateTime(timezone=True)) > request.period_start,
        )
        .limit(1)
    )
    if overlap:
        raise DomainError("commerce_overlapping_sales_period", 409)
    artifact = offer.snapshot["artifact"]
    from app.products import get_artifact

    stored = get_artifact(session, offer.artifact_id)
    workflow = session.get(Workflow, stored.workflow_id) if stored.workflow_id else None
    niches = workflow.brief.get("niches", []) if workflow else []
    quote = "Owner-attested period sales report; not independently verified."
    source_id = uuid.uuid4()
    session.execute(
        insert(SourceObservation).values(
            id=source_id,
            fingerprint=key,
            niche=normalize(niches[0] if niches else offer.snapshot["facts"]["title"])[:128],
            url=str(request.source_url),
            title="Commerce report: " + request.report_reference[:128],
            excerpt=quote,
            evidence_type="owner_sales",
            reliability="medium",
            provenance={
                "owner_import": True,
                "commerce_outcome": data,
                "verification": "owner_attested",
                "artifact_id": artifact["artifact_id"],
                "market_signals": [
                    {
                        "kind": "sale",
                        "quote": quote,
                        "polarity": "positive" if request.sales else "negative",
                    }
                ],
            },
            expires_at=now + timedelta(days=3650),
        )
    )
    remember(
        session,
        f"commerce:report:{source_id}",
        "outcome",
        {
            "summary": "Owner-attested period results; no causal uplift established",
            "canonical_source_id": str(source_id),
            "commerce_offer_id": str(offer.id),
            "currency": request.currency,
            "record_state": "hypothesis",
            "verification": "owner_attested_sales_report",
        },
    )
    audit(session, "commerce.sales_imported", source_id)
    session.flush()
    return session.get(SourceObservation, source_id)


def sales_metrics(session, *, offer_id=None, since=None):
    outcome = SourceObservation.provenance["commerce_outcome"]
    query = select(SourceObservation).where(outcome["schema"].astext == "v1")
    if offer_id:
        query = query.where(outcome["offer_id"].astext == str(offer_id))
    if since:
        query = query.where(cast(outcome["period_end"].astext, DateTime(timezone=True)) >= since)
    rows = session.scalars(query.order_by(SourceObservation.retrieved_at.desc()).limit(1001)).all()
    groups = {}
    for row in rows[:1000]:
        data = row.provenance["commerce_outcome"]
        group = groups.setdefault(data["currency"], {"records": [], "source_ids": []})
        group["records"].append(
            {
                "sales": data["sales"],
                "views": data["views"],
                "revenue": data["revenue"],
                "refunds": data["refunds"],
                "cost": str(Decimal(data["fees"]) + Decimal(data["other_cost"])),
            }
        )
        group["source_ids"].append(str(row.id))
    results = []
    for currency, group in sorted(groups.items()):
        records = group["records"]
        if all(record["views"] is not None for record in records):
            metrics = performance_metrics(records)
        else:
            totals = {
                key: sum((Decimal(str(record[key])) for record in records), Decimal("0"))
                for key in ("sales", "revenue", "refunds", "cost")
            }
            metrics = {
                "status": "observed_partial",
                **{key: str(value) for key, value in totals.items()},
                "conversion": None,
                "views": None,
                "profit": str(totals["revenue"] - totals["refunds"] - totals["cost"]),
            }
        results.append(
            {
                "currency": currency,
                "metrics": metrics,
                "source_ids": sorted(group["source_ids"]),
                "reports": len(records),
            }
        )
    return {
        "status": "owner_attested_observations" if rows else "no_data",
        "groups": results,
        "truncated": len(rows) > 1000,
        "record_limit": 1000,
        "limitations": [
            "not_platform_verified",
            "profit_only_on_declared_costs",
            "conversion_requires_comparable_views",
            "no_fx_or_causal_uplift",
        ],
    }


def analyze_results(session, offer, request, settings):
    report = sales_metrics(session, offer_id=offer.id)
    if not report["groups"]:
        raise DomainError("commerce_observed_results_required")
    if len(report["groups"]) != 1:
        raise DomainError("commerce_single_currency_analysis_required")
    group = report["groups"][0]
    context = {
        "metrics": group["metrics"],
        "commerce_context": {
            **offer_context(offer),
            "currency": group["currency"],
            "source_ids": group["source_ids"][:20],
            "attribution": "owner_attested",
            "limitations": report["limitations"],
        },
    }
    digest = fingerprint(
        {
            "offer_id": str(offer.id),
            "sources": group["source_ids"],
            "request": request.model_dump(mode="json"),
        }
    )[:24]
    jobs = []
    for agent_id in ("performance", "learning"):
        job, _ = enqueue_agent(
            session,
            AgentJobCreate(
                agent_id=agent_id,
                text=json.dumps(context),
                provider=request.provider,
                max_cost_usd=request.max_cost_usd_per_job,
                max_attempts=1,
                complexity=3 if agent_id == "learning" else 1,
                max_output_tokens=4096,
                stage=f"commerce-results:{offer.id}:{agent_id}",
            ),
            f"commerce-results:{digest}:{agent_id}",
            settings,
        )
        jobs.append({"agent_id": agent_id, "job_id": str(job.id), "status": job.status})
    return jobs
