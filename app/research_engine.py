"""Resumable portfolio discovery; bounded public reads and existing agent workflows."""

import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import func, select

from app.capabilities import load_config
from app.errors import DomainError
from app.market_intelligence import (
    analyze_opportunity,
    hypothesis_terms,
)
from app.models import ResearchPortfolio
from app.registry import audit
from app.research import normalize
from app.research_contracts import PortfolioCreate, ResearchSeed
from app.research_sources import describe_sources
from app.research_viability import qualify


def objective_query(objective):
    """Search words of an objective; the beginning of its sentence finds nothing."""
    return " ".join(hypothesis_terms(normalize(objective))[:4]) or objective.strip()[:128]


def create_portfolio(session, request, key):
    from app.campaign_policy import CampaignExecution

    excluded = {"execution"} if request.execution == CampaignExecution() else set()
    if not request.economics:
        excluded.add("economics")
    if request.targets is None:
        excluded.add("targets")
    for field in ("objective", "categories"):
        if getattr(request, field) == PortfolioCreate.model_fields[field].get_default(
            call_default_factory=True
        ):
            excluded.add(field)
    digest = hashlib.sha256(request.model_dump_json(exclude=excluded).encode()).hexdigest()
    lock_key = int.from_bytes(
        hashlib.sha256(("research:" + key).encode()).digest()[:8], signed=True
    )
    session.execute(select(func.pg_advisory_xact_lock(lock_key)))
    existing = session.scalar(
        select(ResearchPortfolio).where(ResearchPortfolio.idempotency_key == key)
    )
    if existing:
        if existing.request_hash != digest:
            raise DomainError("idempotency_conflict")
        return existing
    config = load_config("research_engine.json")
    targets = request.targets.model_dump() if request.targets else config["targets"]
    if any(value > config["targets"][key] for key, value in targets.items()):
        raise DomainError("research_targets_exceed_policy", 422)
    available = {item["id"] for item in describe_sources()["adapters"] if item["available"]}
    if not set(request.adapters) <= available:
        raise DomainError("research_adapter_unavailable", 422)
    frontier = []
    seeds = request.seeds or [
        ResearchSeed(query=objective_query(request.objective), category=category)
        for category in request.categories
    ]
    for seed in seeds:
        for adapter in dict.fromkeys(request.adapters):
            if seed.category not in config["adapters"][adapter]["categories"]:
                continue
            query = normalize(seed.query)
            if not query:
                raise DomainError("empty_niche", 422)
            frontier.append({"query": query, "category": seed.category, "adapter": adapter})
    if not frontier:
        raise DomainError("research_no_compatible_sources", 422)
    now = session.scalar(select(func.now()))
    row = ResearchPortfolio(
        id=uuid.uuid4(),
        idempotency_key=key,
        request_hash=digest,
        title=request.title,
        status="discovering",
        deadline=now + timedelta(hours=request.deadline_hours),
        state={
            "schema": "research-v1",
            "request": request.model_dump(mode="json"),
            "frontier": frontier,
            "visited": [],
            "candidates": [],
            "analysis_workflows": [],
            "product_workflows": [],
            "requests_used": 0,
            "queries_processed": 0,
            "revision": 0,
            "last_collection": None,
            "targets": targets,
            "analysis_cohort": request.execution.provider,
            "execution": request.execution.model_dump(mode="json"),
            "api_cost_usd": "0",
        },
    )
    session.add(row)
    session.flush()
    audit(session, "research.portfolio_created", row.id, actor="owner")
    return row


def research_quality(candidate):
    """Observable coverage, never a confidence/sales-probability claim."""
    evidence = candidate["evidence_quality"]
    offers = candidate["competition"]["offers"]
    metrics = {
        "current_sources": sum(item["current"] for item in evidence),
        "total_sources": len(evidence),
        "need_source_families": len(candidate["verification"]["source_families"]),
        "attributed_need_authors": candidate["verification"]["distinct_attributed_authors"],
        "alternatives_observed": len(candidate["competition"]["observed_entities"]),
        "priced_alternatives": len(
            {
                (offer.get("entity"), offer.get("currency"))
                for offer in offers
                if offer.get("asking_price") is not None and offer.get("currency")
            }
        ),
        "positive_payment_statements": len(candidate["payment_intent_signals"]),
        "negative_payment_statements": len(candidate["negative_payment_signals"]),
    }

    checks = {
        "need": candidate["verification"]["corroborated"],
        "competition": metrics["alternatives_observed"] >= 2,
        "pricing": metrics["priced_alternatives"] >= 2,
        "payment": bool(candidate["payment_intent_signals"])
        and not candidate["conflicting_payment_signals"],
        "trend": candidate["trend"]["direction"] != "unknown",
        "customer": candidate.get("customer_segment", "not_established") != "not_established",
        "economics": candidate["economics"]["status"] == "documented_scenario",
        "counterevidence": bool(candidate.get("counterevidence_searches")),
    }
    return {
        "version": "evidence-coverage-v1",
        "metrics": metrics,
        "checks": checks,
        "coverage_fraction": round(sum(checks.values()) / len(checks), 3),
        "gaps": [key for key, passed in checks.items() if not passed],
        "meaning": "Coverage only; statements and attempted searches do not prove demand",
    }


def compact_opportunity(candidate):
    result = {
        key: candidate[key]
        for key in (
            "id",
            "niche",
            "category",
            "priority_score",
            "score_meaning",
            "ranking_version",
            "evidence_ids",
            "demand_status",
            "product_brief",
            "unknowns",
            "conflicting_payment_signals",
            "verification",
            "production_fit",
            "economics",
            "product_eligible",
            "product_blockers",
            "complaint_signals",
            "reported_prices",
            "research_quality",
            "pricing_research",
        )
        if key in candidate
    }
    result["competition"] = {
        key: candidate["competition"][key]
        for key in ("saturation", "coverage", "pressure_in_sample")
    }
    result["competition"]["observed_entities"] = candidate["competition"]["observed_entities"][:4]
    result["competition"]["offers"] = [
        {key: offer[key] for key in ("entity", "asking_price", "currency", "source_id")}
        for offer in candidate["competition"]["offers"][:2]
    ]
    result["competition"]["asking_prices_are_sales"] = False
    result["trend"] = {key: candidate["trend"][key] for key in ("status", "direction")}
    result["trend"].update(
        {
            key: candidate["trend"][key]
            for key in ("metric", "unit", "scope", "series")
            if key in candidate["trend"]
        }
    )
    result["unmet_need_hypotheses"] = {
        "requests": [
            {"source_id": item["source_id"], "quote": item["quote"][:160], "origin": item["origin"]}
            for item in candidate["need_signals"][:1]
        ],
        "reported_competitor_gaps": candidate["unmet_need_hypotheses"]["reported_competitor_gaps"][
            :2
        ],
        "verified_market_gap": False,
    }
    return result


def research_context(session, brief, sources):
    """Host-derived intelligence shared before the first independent decision pair freezes."""
    now = session.scalar(select(func.now()))
    root_id = brief.get("research_portfolio_id")
    root = session.get(ResearchPortfolio, uuid.UUID(root_id)) if root_id else None
    stored = root.state.get("candidates", []) if root else []
    ideas = {}
    for niche in brief["niches"]:
        # A renamed hypothesis is still one idea: show it once, under its stored identity.
        known = next(
            (c for c in stored if niche in [c["niche"], *c.get("previous_statements", [])]), None
        )
        key = known["id"] if known else hashlib.sha256(niche.encode()).hexdigest()[:24]
        ideas.setdefault(key, {"known": known, "names": []})["names"].append(niche)
    result = []
    for key, idea in list(ideas.items())[:3]:
        known = idea["known"]
        related = [
            row
            for row in sources
            if row.niche in idea["names"] or str(row.id) in brief.get("research_evidence_ids", [])
        ]
        candidate = {
            "id": key,
            "niche": known["niche"] if known else idea["names"][0],
            "category": known["category"]
            if known
            else brief.get("research_hypothesis", {}).get("category", "utility_3d"),
            "evidence_ids": [str(row.id) for row in related],
        }
        evaluated = qualify(analyze_opportunity(candidate, related, now), None, now)
        evaluated["research_quality"] = research_quality(evaluated)
        # Preserve the frozen, owner-documented scenario used by Finance and both first assessments.
        if brief.get("research_economics"):
            evaluated["economics"] = brief["research_economics"]
            evaluated["product_blockers"] = [
                blocker
                for blocker in evaluated["product_blockers"]
                if blocker != "documented_current_positive_economics_required"
            ]
            from datetime import datetime

            if (
                not evaluated["economics"].get("viable_scenario")
                or not evaluated["economics"].get("valid_until")
                or datetime.fromisoformat(evaluated["economics"]["valid_until"]) <= now
            ):
                evaluated["product_blockers"].append(
                    "documented_current_positive_economics_required"
                )
            evaluated["product_eligible"] = not evaluated["product_blockers"]
        result.append(compact_opportunity(evaluated))
    return {"opportunities": result, "scope": "bounded_input_sources", "not_sales_forecast": True}


def agent_source_view(source):
    from app.research import source_view

    result = {**source_view(source), "excerpt": source.excerpt[:200]}
    provenance = source.provenance or {}
    result["provenance"] = {
        key: provenance[key]
        for key in (
            "adapter",
            "provider",
            "source",
            "license",
            "author",
            "published_at",
            "verification",
            "owner_import",
            "limitations",
        )
        if key in provenance
    }
    if provenance.get("learning_outcome"):
        result["provenance"]["learning_outcome"] = {
            key: value
            for key, value in provenance["learning_outcome"].items()
            if key
            in {
                "sales",
                "revenue",
                "cost",
                "refunds",
                "currency",
                "platform",
                "period_start",
                "period_end",
            }
        }
    return result


def research_summary(session):
    rows = session.scalars(
        select(ResearchPortfolio).order_by(ResearchPortfolio.created_at.desc()).limit(6)
    ).all()
    return {
        "portfolios": [
            {
                "id": str(row.id),
                "status": row.status,
                "discovered": len(row.state["candidates"]),
                "analyses": len(row.state["analysis_workflows"]),
                "requests": row.state["requests_used"],
                "analysis_cohort": row.state["analysis_cohort"],
                "revision": row.state["revision"],
                "candidate_ids": [candidate["id"] for candidate in row.state["candidates"][:3]],
                "product_workflow_ids": [
                    link["workflow_id"] for link in row.state.get("product_workflows", [])
                ],
            }
            for row in rows
        ],
        "record_state": "hypotheses",
        "sales_measurement": False,
        "canonical_sources": "source_observations",
        "sample_limit": 6,
    }
