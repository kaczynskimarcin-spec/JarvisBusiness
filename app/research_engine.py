"""Resumable portfolio discovery; bounded public reads and existing agent workflows."""

import copy
import hashlib
import json
import uuid
from datetime import timedelta

from sqlalchemy import func, or_, select

from app.capabilities import load_config
from app.errors import DomainError
from app.market_intelligence import (
    analyze_opportunity,
    candidate_from_source,
    hypothesis_terms,
    relevant_to,
)
from app.models import Approval, Artifact, Job, ResearchPortfolio, SourceObservation, Workflow
from app.registry import audit
from app.research import normalize
from app.research_contracts import EvidenceResearchPlan, PortfolioCreate, ResearchSeed
from app.research_sources import canonical_url, collect_sources, describe_sources
from app.research_viability import qualify
from app.team_memory import remember
from app.workflow_schemas import WorkflowCreate
from app.workflows import create_workflow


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
        ResearchSeed(query=request.objective.strip()[:128], category=category)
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


def ranking(session, portfolio):
    from app.product_engine import production_options

    options = production_options()
    candidates = portfolio.state["candidates"]
    ids = {uuid.UUID(value) for candidate in candidates for value in candidate["evidence_ids"]}
    niches = [candidate["niche"] for candidate in candidates]
    rows = session.scalars(
        select(SourceObservation)
        .where(
            or_(
                SourceObservation.id.in_(ids),
                (func.lower(SourceObservation.niche).in_(niches))
                & or_(
                    SourceObservation.provenance["owner_import"].as_boolean().is_(True),
                    SourceObservation.provenance["learning_outcome"]["schema"].astext == "v1",
                ),
            )
        )
        .order_by(SourceObservation.retrieved_at.desc(), SourceObservation.id)
        .limit(2400)
    ).all()
    by_id = {str(row.id): row for row in rows}
    now = session.scalar(select(func.now()))
    ranked = [
        qualify(
            analyze_opportunity(
                candidate,
                list(
                    {
                        str(row.id): row
                        for row in (
                            [by_id[value] for value in candidate["evidence_ids"] if value in by_id]
                            + [row for row in rows if normalize(row.niche) == candidate["niche"]]
                        )
                    }.values()
                ),
                now,
            ),
            portfolio.state.get("economics", portfolio.state["request"].get("economics", {})).get(
                candidate["id"]
            ),
            now,
            options,
        )
        for candidate in candidates
    ]
    for candidate in ranked:
        candidate["research_quality"] = research_quality(candidate)
        candidate["pricing_research"] = {
            "quotes": [
                offer
                for offer in candidate["competition"]["offers"]
                if offer.get("asking_price") is not None and offer.get("currency")
            ],
            "proposed_price": candidate["economics"]["base"].get("inputs", {}).get("price"),
            "status": "asking_prices_not_transactions",
            "currency_conversion": "not_performed",
            "unknown_costs_remain_missing": True,
        }
    return sorted(ranked, key=lambda value: (-value["priority_score"], value["id"]))


def queue_key(item):
    return (
        item["adapter"]
        + ":"
        + normalize(item["query"])
        + (":" + item["candidate_id"] if item.get("candidate_id") else "")
    )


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


def research_control(session, workflow):
    root_id = workflow.brief.get("research_portfolio_id")
    root = session.get(ResearchPortfolio, uuid.UUID(root_id)) if root_id else None
    if not root or root.state.get("private_pilot_plan_hash"):
        return {
            "collection_authorized": False,
            "limitation": "Use supplied evidence; collection requires an owner-created portfolio",
        }
    request = PortfolioCreate.model_validate(root.state["request"])
    sources = {item["id"]: item for item in describe_sources()["adapters"]}
    return {
        "collection_authorized": True,
        "objective": request.objective or root.title,
        "authorized_adapters": {
            key: {
                field: sources[key][field]
                for field in ("provider", "categories", "available", "cost")
            }
            for key in request.adapters
        },
        "remaining_queries": max(0, request.max_requests - root.state["queries_processed"]),
        "deadline": root.deadline.isoformat(),
        "source_yield": root.state.get("source_yield", {}),
        "quality_criteria": {
            "need": "Two current source families and two attributed authors",
            "competition": "Compare at least two observed alternatives including doing nothing",
            "pricing": "Two dated attributed asking prices in explicit currencies; never sales",
            "counterevidence": "State a falsification criterion and search for negative evidence",
            "economics": "Document all price/cost/effort inputs; missing figures remain unknown",
        },
    }


def apply_research_plan(session, workflow, job, raw):
    """Accept proposals only inside an existing owner-authorized free-source envelope."""
    from app.campaign_policy import check_scope
    from app.campaign_policy import portfolio as get_root

    plan = EvidenceResearchPlan.model_validate(raw)
    if job.execution_snapshot.get("role") not in {
        "manager",
        "independent_reviewer",
        "market_research",
    }:
        raise DomainError("research_planning_role_forbidden", 403)
    root_id = workflow.brief.get("research_portfolio_id")
    if not root_id:
        raise DomainError("research_collection_scope_required", 403)
    root = get_root(session, root_id, lock=True)
    check_scope(session, root)
    if root.state.get("private_pilot_plan_hash"):
        raise DomainError("research_pilot_scope_locked", 403)
    state = copy.deepcopy(root.state)
    if str(job.id) in state.get("research_plan_jobs", []):
        return
    request = PortfolioCreate.model_validate(state["request"])
    supplied = json.loads(job.payload["text"])
    provided = {item["id"] for item in supplied.get("sources", [])}
    offered = {
        item["id"]: item
        for item in supplied.get("market_intelligence", {}).get("opportunities", [])
    }
    config = load_config("research_engine.json")
    hypotheses = {}
    candidates = {item["id"]: item for item in state["candidates"]}
    for hypothesis in plan.hypotheses:
        if not set(hypothesis.evidence_ids) <= provided:
            raise DomainError("research_hypothesis_evidence_not_in_input", 422)
        try:
            if any(
                session.get(SourceObservation, uuid.UUID(ref)) is None
                for ref in hypothesis.evidence_ids
            ):
                raise ValueError("Missing source")
        except ValueError:
            raise DomainError("research_hypothesis_source_missing", 422) from None
        if hypothesis.category not in request.categories:
            raise DomainError("research_category_outside_scope", 403)
        niche = normalize(hypothesis.statement)
        key = hypothesis.candidate_id or hashlib.sha256(niche.encode()).hexdigest()[:24]
        opportunity = None
        if hypothesis.candidate_id and key not in candidates:
            # The host offered this opportunity itself; it need not be a stored candidate yet.
            opportunity = offered.get(key)
            if opportunity is None:
                raise DomainError("research_candidate_not_found", 404)
            origin = normalize(opportunity["niche"])
            key = next(
                (
                    item["id"]
                    for item in candidates.values()
                    if origin in [item["niche"], *item.get("previous_statements", [])]
                ),
                key,
            )
        if key not in candidates and len(candidates) >= state["targets"]["discovery"]:
            raise DomainError("research_discovery_limit", 403)
        previous = candidates.get(key, {})
        if opportunity and not previous:
            previous = {"niche": origin, "evidence_ids": opportunity.get("evidence_ids", [])}
        candidates[key] = {
            **previous,
            "id": key,
            "niche": niche,
            "category": hypothesis.category,
            "customer_segment": hypothesis.customer_segment,
            "customer_segment_status": "agent_hypothesis",
            "previous_statements": list(
                dict.fromkeys(
                    previous.get("previous_statements", [])
                    + ([previous["niche"]] if previous.get("niche") != niche and previous else [])
                )
            )[-5:],
            "falsification_criterion": hypothesis.falsification_criterion,
            "alternatives_to_compare": hypothesis.alternatives,
            "evidence_ids": list(
                dict.fromkeys(previous.get("evidence_ids", []) + hypothesis.evidence_ids)
            )[:32],
            "state": "hypothesis",
        }
        hypotheses[hypothesis.key] = candidates[key]
    frontier = list(state["frontier"])
    seen = {(item["adapter"], normalize(item["query"])) for item in frontier}
    seen.update(tuple(item) for item in state.get("completed_queries", []))
    for question in plan.questions:
        candidate = hypotheses.get(question.hypothesis_key)
        category = candidate["category"] if candidate else question.category
        if category not in request.categories:
            raise DomainError("research_category_outside_scope", 403)
        spec = config["adapters"].get(question.adapter, {})
        if question.adapter not in request.adapters:
            raise DomainError("research_source_outside_scope", 403)
        if category not in spec.get("categories", []):
            # An authorized source without this category cannot answer: skip the query only.
            continue
        query = normalize(question.query)
        if (question.adapter, query) in seen:
            continue
        if (
            state["queries_processed"] + len(frontier) >= request.max_requests
            or len(frontier) >= config["max_frontier"]
        ):
            break  # The collection limit holds; surplus questions are simply not queued.
        frontier.append(
            {
                "query": query,
                "adapter": question.adapter,
                "category": category,
                **({"candidate_id": candidate["id"]} if candidate else {}),
                "gap": question.gap,
                "acceptance_criterion": question.acceptance_criterion,
                "plan_job_id": str(job.id),
            }
        )
        seen.add((question.adapter, query))
    if len(state.get("research_plan_jobs", [])) >= 30:
        raise DomainError("research_plan_limit", 403)
    waiters = list(
        dict.fromkeys(
            state.get("research_waiters", []) + ([str(workflow.id)] if plan.questions else [])
        )
    )
    collecting = bool(
        frontier and (plan.questions or state.get("active_research", {}).get("collecting"))
    )
    state.update(
        candidates=list(candidates.values()),
        frontier=frontier,
        research_plan_jobs=state.get("research_plan_jobs", []) + [str(job.id)],
        active_research={
            "direction": plan.direction,
            "job_id": str(job.id),
            "collecting": collecting,
        },
        research_waiters=waiters,
    )
    root.state = state
    if collecting:
        root.status = "discovering"
    workflow.brief = {
        **workflow.brief,
        "niches": list(
            dict.fromkeys(
                workflow.brief["niches"] + [item["niche"] for item in hypotheses.values()]
            )
        )[:10],
        "research_evidence_ids": list(
            dict.fromkeys(
                workflow.brief.get("research_evidence_ids", [])
                + [ref for item in hypotheses.values() for ref in item["evidence_ids"]]
            )
        )[:80],
    }
    remember(
        session,
        f"research-plan:{job.id}",
        "plan",
        {
            "summary": plan.reason,
            "direction": plan.direction,
            "research_portfolio_id": str(root.id),
            "canonical_job_id": str(job.id),
            "queries_queued": len(frontier),
            "record_state": "hypothesis",
        },
        workflow_id=workflow.id,
        job=job,
        simulation=job.execution_snapshot["route"]["provider"] == "mock",
    )


def advance_agent_research(session, workflow):
    """One free bounded collection per tick; never starts a model or renews a grant."""
    if workflow.deadline <= session.scalar(select(func.now())):
        workflow.status, workflow.error_code = "failed", "workflow_deadline"
        return True
    root_id = workflow.brief.get("research_portfolio_id")
    if not root_id:
        return False
    root = session.scalar(
        select(ResearchPortfolio)
        .where(ResearchPortfolio.id == uuid.UUID(root_id))
        .with_for_update()
    )
    active = root.state.get("active_research", {}) if root else {}
    if root is None or str(workflow.id) not in root.state.get("research_waiters", []):
        return False
    if active.get("collecting") and root.status != "discovering":
        return True  # Explicit portfolio pause/stop must not be bypassed.
    from app.campaign_policy import check_scope

    check_scope(session, root)
    if active.get("collecting"):
        advance_portfolio(session, root, max_requests=1)
    workflow.brief = {
        **workflow.brief,
        "research_evidence_ids": list(
            dict.fromkeys(
                workflow.brief.get("research_evidence_ids", [])
                + [ref for c in root.state["candidates"] for ref in c["evidence_ids"]]
            )
        )[:80],
    }
    if root.status != "discovering":
        root.state = {
            **root.state,
            "active_research": {**active, "collecting": False},
            "research_waiters": [
                key for key in root.state.get("research_waiters", []) if key != str(workflow.id)
            ],
        }
        if root.status == "analysis_ready":
            root.status = "analyzing"
        if workflow.status == "paused" and workflow.error_code == "new_evidence_required":
            from app.workflow_controls import resume_guard

            try:
                resume_guard(session, workflow)
            except DomainError:
                pass
            else:
                workflow.status, workflow.error_code = "running", None
        return False
    return True


def collection_pending(session, workflow):
    root_id = workflow.brief.get("research_portfolio_id")
    root = session.get(ResearchPortfolio, uuid.UUID(root_id)) if root_id else None
    return bool(
        root
        and str(workflow.id) in root.state.get("research_waiters", [])
        and root.state.get("active_research", {}).get("collecting")
    )


def expand_evidence_gaps(session, state, candidate, request, now):
    """Choose missing signals and source diversity using measured collection yield."""
    config = load_config("research_engine.json")
    rows = session.scalars(
        select(SourceObservation).where(
            SourceObservation.id.in_([uuid.UUID(ref) for ref in candidate["evidence_ids"]])
        )
    ).all()
    assessment = qualify(analyze_opportunity(candidate, rows, now), None, now)
    quality = research_quality(assessment)
    candidate["research_quality"] = quality
    anchor = " ".join(hypothesis_terms(candidate["niche"]))
    if len(anchor) < 3:
        return
    observed_families = set(assessment["verification"]["source_families"])
    focus = next(
        (
            gap
            for gap in ("need", "competition", "payment", "pricing", "counterevidence", "trend")
            if gap in quality["gaps"] and gap != candidate.get("last_gap")
        ),
        "need",
    )
    suffixes = {
        "need": "",
        "competition": "alternative",
        "payment": "willing to pay",
        "pricing": "price",
        "counterevidence": "not useful",
        "trend": "",
    }
    seen = {(item["adapter"], normalize(item["query"])) for item in state["frontier"]}
    seen.update(tuple(item) for item in state.get("completed_queries", []))
    adapters = sorted(
        request.adapters,
        key=lambda key: (
            config["adapters"][key]["provider"] in observed_families,
            state.get("source_yield", {}).get(key, {}).get("empty", 0),
            key,
        ),
    )
    for adapter in adapters:
        if candidate["category"] not in config["adapters"][adapter]["categories"]:
            continue
        query = normalize(anchor + " " + suffixes[focus])[:128]
        if (adapter, query) in seen:
            continue
        if state["queries_processed"] + len(state["frontier"]) >= request.max_requests:
            break
        if len(state["frontier"]) >= config["max_frontier"]:
            break
        state["frontier"].append(
            {
                "adapter": adapter,
                "query": query,
                "category": candidate["category"],
                "candidate_id": candidate["id"],
                "gap": focus,
            }
        )
        candidate["last_gap"] = focus
        break  # Observe the result before spending another query on this hypothesis.


def advance_portfolio(session, portfolio, *, max_requests=1):
    """Caller locks portfolio. Each step performs at most three bounded free reads."""
    if portfolio.status != "discovering":
        raise DomainError("research_portfolio_not_discovering")
    now = session.scalar(select(func.now()))
    if portfolio.deadline <= now:
        portfolio.status = "expired"
        return portfolio
    state = copy.deepcopy(portfolio.state)
    request = PortfolioCreate.model_validate(state["request"])
    candidates = {candidate["id"]: candidate for candidate in state["candidates"]}
    expired = False
    # Provider locks always follow one common collection lock across batches/campaigns.
    session.execute(select(func.pg_advisory_xact_lock(7349910026)))
    for _ in range(min(3, max(1, max_requests))):
        now = session.scalar(select(func.clock_timestamp()))
        if now >= portfolio.deadline:
            expired = True
            break
        if not state["frontier"] or state["queries_processed"] >= request.max_requests:
            break
        item = state["frontier"].pop(0)
        result = collect_sources(session, item["adapter"], item["query"])
        state["last_collection"] = {
            "adapter": item["adapter"],
            "status": result["status"],
            "at": now.isoformat(),
            "resume_at": result.get("resume_at"),
        }
        state["requests_used"] += int(result["network_request"])
        if result["status"] == "backoff":
            state["frontier"].append(item)
            continue
        state["queries_processed"] += 1
        state["visited"].append(queue_key(item))
        for source in result["sources"]:
            parent = candidates.get(item.get("candidate_id"))
            if (
                parent
                and not relevant_to(parent, source)
                and not (
                    item.get("gap") in {"competition", "pricing", "counterevidence"}
                    and relevant_to({"niche": item["query"]}, source)
                )
            ):
                continue
            candidate = parent or candidate_from_source(source, item["category"], exploration=True)
            if candidate is None:
                continue
            origin = canonical_url(source.url)
            existing = parent or next(
                (value for value in candidates.values() if origin in value.get("origins", [])), None
            )
            if existing is not None:
                candidate = existing
            elif candidate["id"] in candidates:
                candidate = candidates[candidate["id"]]
            elif len(candidates) >= state["targets"]["discovery"]:
                continue
            candidate["evidence_ids"] = list(
                dict.fromkeys(candidate["evidence_ids"] + [str(source.id)])
            )[:32]
            candidate["origins"] = list(dict.fromkeys(candidate.get("origins", []) + [origin]))[:32]
            candidates[candidate["id"]] = candidate
        stats = state.setdefault("source_yield", {}).setdefault(
            item["adapter"], {"queries": 0, "observations": 0, "empty": 0}
        )
        stats["queries"] += 1
        stats["observations"] += len(result["sources"])
        stats["empty"] += int(not result["sources"])
        state.setdefault("completed_queries", []).append(
            [item["adapter"], normalize(item["query"])]
        )
        parent = candidates.get(item.get("candidate_id"))
        if parent and item.get("gap") == "counterevidence" and result["status"] in {"ok", "cached"}:
            parent["counterevidence_searches"] = (
                parent.get("counterevidence_searches", [])
                + [
                    {
                        "query": item["query"],
                        "adapter": item["adapter"],
                        "status": result["status"],
                        "sources_returned": len(result["sources"]),
                    }
                ]
            )[-8:]
        touched = (
            [parent]
            if parent
            else [
                value
                for value in candidates.values()
                if any(str(source.id) in value["evidence_ids"] for source in result["sources"])
            ]
        )
        for candidate in touched[:8]:
            expand_evidence_gaps(session, state, candidate, request, now)
    state["candidates"] = list(candidates.values())
    state["revision"] += 1
    portfolio.state = state
    exhausted = not state["frontier"] or state["queries_processed"] >= request.max_requests
    if expired:
        portfolio.status = "expired"
    elif exhausted:
        portfolio.status = "analysis_ready" if candidates else "insufficient_evidence"
    remember(
        session,
        f"research:{portfolio.id}:{state['revision']}",
        "experience",
        {
            "summary": "Bounded source discovery; market demand remains a hypothesis",
            "research_portfolio_id": str(portfolio.id),
            "revision": state["revision"],
            "discovered": len(candidates),
            "queries_processed": state["queries_processed"],
            "record_state": "hypothesis",
            "verification": "host_source_triage",
            "canonical_source_table": "source_observations",
            "api_cost_usd": "0",
        },
    )
    audit(
        session,
        "research.portfolio_advanced",
        portfolio.id,
        details={
            "queries": state["queries_processed"],
            "candidates": len(candidates),
        },
    )
    return portfolio


def start_analysis(session, portfolio):
    from app.campaign_policy import check_scope, policy, request_activation

    try:
        check_scope(session, portfolio)
    except DomainError as exc:
        if exc.code != "campaign_owner_approval_required":
            raise
        # Keep collected evidence committed while waiting for the owner's decision.
        request_activation(session, portfolio, actor="system")
        return portfolio
    execution = policy(portfolio)
    if portfolio.state["analysis_workflows"] and portfolio.status == "analyzing":
        return portfolio
    if portfolio.status not in {"analysis_ready", "insufficient_evidence"}:
        raise DomainError("research_analysis_not_ready")
    now = session.scalar(select(func.now()))
    if portfolio.deadline <= now:
        portfolio.status = "expired"
        return portfolio
    state = copy.deepcopy(portfolio.state)
    ranked = ranking(session, portfolio)
    if not ranked and state["request"].get("objective") and not state["analysis_workflows"]:
        workflow = create_workflow(
            session,
            WorkflowCreate(
                title=(portfolio.title[:95] + " / exploratory research")[:128],
                niches=[state["request"]["objective"][:128]],
                purpose="research",
                provider=execution.provider,
                max_cost_usd=min(execution.max_cost_usd, execution.max_job_cost_usd * 16),
            ),
            f"research:{portfolio.id}:objective",
        )
        workflow.brief = {
            **workflow.brief,
            "research_portfolio_id": str(portfolio.id),
            "research_exploration": True,
            "scope_kind": "research_objective_not_niche",
        }
        state["analysis_workflows"].append(
            {
                "candidate_id": "objective",
                "workflow_id": str(workflow.id),
                "analysis_kind": "objective_discovery",
            }
        )
    selected = [
        value for value in ranked if value["research_quality"]["metrics"]["current_sources"]
    ][: state["targets"]["deep_analysis"]]
    existing_candidates = {link["candidate_id"] for link in state["analysis_workflows"]}
    selected = [value for value in selected if value["id"] not in existing_candidates]
    for candidate in selected:
        workflow = create_workflow(
            session,
            WorkflowCreate(
                title=(portfolio.title[:70] + " / " + candidate["niche"])[:128],
                niches=[candidate["niche"]],
                purpose="research",
                provider=execution.provider,
                max_cost_usd=min(execution.max_cost_usd, execution.max_job_cost_usd * 16),
                max_steps=16,
                economics=candidate["economics"]["base"].get("inputs", {}),
            ),
            f"research:{portfolio.id}:{candidate['id']}"
            + (
                ":"
                + str(len(state.get("analysis_history", [])))
                + ":"
                + hashlib.sha256(
                    json.dumps(candidate["economics"], sort_keys=True).encode()
                ).hexdigest()[:16]
                if state.get("analysis_history")
                else ""
            ),
        )
        workflow.brief = {
            **workflow.brief,
            "research_portfolio_id": str(portfolio.id),
            "research_candidate_id": candidate["id"],
            "research_exploration": not candidate["deep_analysis_eligible"],
            "research_evidence_ids": candidate["evidence_ids"],
            "research_economics": candidate["economics"],
            "research_hypothesis": {
                key: candidate[key]
                for key in (
                    "category",
                    "ranking_version",
                    "priority_score",
                    "research_quality",
                    "falsification_criterion",
                    "alternatives_to_compare",
                    "customer_segment",
                )
                if key in candidate
            },
            "research_comparison": [
                {
                    "id": other["id"],
                    "niche": other["niche"],
                    "research_quality": other["research_quality"],
                    "product_blockers": other["product_blockers"],
                }
                for other in ranked[:3]
            ],
        }
        state["analysis_workflows"].append(
            {
                "candidate_id": candidate["id"],
                "workflow_id": str(workflow.id),
                "analysis_kind": "deep_analysis"
                if candidate["deep_analysis_eligible"]
                else "evidence_gap_exploration",
            }
        )
    portfolio.state = state
    portfolio.status = "analyzing" if state["analysis_workflows"] else "insufficient_evidence"
    learning_record = {
        "summary": (
            "Research qualification: abstain when evidence, economics or production is insufficient"
        ),
        "research_portfolio_id": str(portfolio.id),
        "record_state": "hypothesis",
        "verification": "host_current_evidence_gates",
        "analysis_provider": execution.provider,
        "business_outcome": None,
        "canonical_source_table": "source_observations",
        "candidates": [
            {
                "id": value["id"],
                "evidence_ids": value["evidence_ids"],
                "product_eligible": value["product_eligible"],
                "blockers": value["product_blockers"],
            }
            for value in ranked[:100]
        ],
    }
    record_hash = hashlib.sha256(json.dumps(learning_record, sort_keys=True).encode()).hexdigest()[
        :20
    ]
    remember(
        session,
        f"research:qualification:{portfolio.id}:{record_hash}",
        "experience",
        learning_record,
    )
    audit(
        session,
        "research.analysis_handoff",
        portfolio.id,
        details={"workflows": len(selected), "provider": execution.provider},
    )
    return portfolio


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


def portfolio_view(session, portfolio):
    from app.campaign_policy import view as campaign_view

    ranked = ranking(session, portfolio)
    children, shortlist = [], []
    for link in portfolio.state["analysis_workflows"]:
        workflow = session.get(Workflow, uuid.UUID(link["workflow_id"]))
        if not workflow:
            continue
        decisions = session.scalars(
            select(Job)
            .where(
                Job.execution_snapshot["workflow_id"].astext == str(workflow.id),
                Job.execution_snapshot["team_phase"].astext == "initial_assessment",
                Job.status == "succeeded",
            )
            .order_by(Job.created_at, Job.id)
        ).all()
        pair = {
            job.agent_id: job
            for job in decisions
            if job.agent_id in {"manager", "independent-reviewer"}
        }
        independent = (
            len(pair) == 2 and pair["manager"].payload == pair["independent-reviewer"].payload
        )
        recommended = independent and all(
            job.result.get("recommendation") == "proceed" and not job.result.get("blockers")
            for job in pair.values()
        )
        children.append(
            {
                **link,
                "status": workflow.status,
                "simulation": workflow.provider == "mock",
                "independent_inputs_equal": independent if len(pair) == 2 else None,
                "decisions": {
                    role: {"job_id": str(job.id), "result": job.result}
                    for role, job in pair.items()
                },
            }
        )
        current = next((value for value in ranked if value["id"] == link["candidate_id"]), None)
        if (
            recommended
            and workflow.status == "completed"
            and current
            and current["product_eligible"]
            and workflow.brief.get("research_economics") == current["economics"]
        ):
            shortlist.append(
                {
                    **link,
                    "status": "simulation_recommendation_requires_owner"
                    if workflow.provider == "mock"
                    else "requires_owner_product_approval",
                }
            )
    shortlist.sort(
        key=lambda link: next(
            i for i, value in enumerate(ranked) if value["id"] == link["candidate_id"]
        )
    )
    shortlist = shortlist[: portfolio.state["targets"]["products"]]
    artifacts = session.scalars(
        select(Artifact)
        .where(
            Artifact.workflow_id.in_(
                [
                    uuid.UUID(link["workflow_id"])
                    for link in portfolio.state.get("product_workflows", [])
                ]
            )
        )
        .order_by(Artifact.created_at)
    ).all()
    accepted, mock_accepted = set(), set()
    for artifact in artifacts:
        approval = session.scalar(
            select(Approval)
            .where(
                Approval.kind == "product_acceptance",
                Approval.status == "approved",
                Approval.payload["artifact_id"].astext == str(artifact.id),
            )
            .limit(1)
        )
        if approval:
            product_id = artifact.manifest.get("lineage", {}).get("product_id", str(artifact.id))
            (mock_accepted if artifact.manifest.get("simulation", True) else accepted).add(
                product_id
            )
    return {
        "id": str(portfolio.id),
        "title": portfolio.title,
        "status": portfolio.status,
        "deadline": portfolio.deadline.isoformat(),
        "targets": portfolio.state["targets"],
        "campaign": campaign_view(session, portfolio),
        "progress": {
            "discovered": len(ranked),
            "deep_analysis_started": sum(
                child.get("analysis_kind", "deep_analysis") == "deep_analysis" for child in children
            ),
            "explorations_started": sum(
                child.get("analysis_kind") in {"evidence_gap_exploration", "objective_discovery"}
                for child in children
            ),
            "polished_products": len(accepted),
            "accepted_mock_prototypes": len(mock_accepted),
        },
        "requests_used": portfolio.state["requests_used"],
        "queries_processed": portfolio.state["queries_processed"],
        "request_limit": portfolio.state["request"]["max_requests"],
        "last_collection": portfolio.state["last_collection"],
        "research_control": {
            "active": portfolio.state.get("active_research"),
            "source_yield": portfolio.state.get("source_yield", {}),
            "remaining_queries": max(
                0, portfolio.state["request"]["max_requests"] - portfolio.state["queries_processed"]
            ),
            "plans": len(portfolio.state.get("research_plan_jobs", [])),
        },
        "ranking": ranked,
        "analyses": children,
        "product_shortlist": shortlist,
        "selection_status": "qualified_candidates_require_owner"
        if shortlist
        else "no_qualified_products",
        "analysis_history": portfolio.state.get("analysis_history", []),
        "analysis_status": "completed"
        if children and all(child["status"] == "completed" for child in children)
        else "pending_or_incomplete",
        "product_workflows": portfolio.state.get("product_workflows", []),
        "artifacts": [
            {
                "id": str(row.id),
                "workflow_id": str(row.workflow_id),
                "simulation": row.manifest.get("simulation", True),
            }
            for row in artifacts
        ],
        "production_status": "owner_requested_private_prototypes"
        if portfolio.state.get("product_workflows")
        else "not_started",
        "complete_discovery_target": len(ranked) >= portfolio.state["targets"]["discovery"],
        "limitations": load_config("research_engine.json")["limitations"],
    }


def start_product(session, portfolio, request):
    from app.campaign_policy import check_scope, policy

    check_scope(session, portfolio)
    execution = policy(portfolio)
    state = copy.deepcopy(portfolio.state)
    existing = next(
        (
            link
            for link in state["product_workflows"]
            if link["candidate_id"] == request.candidate_id
        ),
        None,
    )
    if existing:
        workflow = session.get(Workflow, uuid.UUID(existing["workflow_id"]))
        if workflow.brief.get("generation") != request.generation.model_dump(mode="json"):
            raise DomainError("idempotency_conflict")
        return workflow
    if portfolio.status in {"stopped", "expired"}:
        raise DomainError("research_product_not_allowed")
    summary = portfolio_view(session, portfolio)
    if request.candidate_id not in {link["candidate_id"] for link in summary["product_shortlist"]}:
        raise DomainError("independent_research_recommendations_required")
    if len(state["product_workflows"]) >= state["targets"]["products"]:
        raise DomainError("research_product_limit")
    candidate = next(
        value for value in ranking(session, portfolio) if value["id"] == request.candidate_id
    )
    if not candidate["product_eligible"]:
        raise DomainError("research_product_evidence_or_capability_insufficient")
    from app.product_engine import plan_production

    if (
        not request.generation.requirements
        or request.generation.requirements.category != candidate["category"]
    ):
        raise DomainError("research_product_category_mismatch", 422)
    plan_production(request.generation)  # Availability/coverage only; no tool execution.
    workflow = create_workflow(
        session,
        WorkflowCreate(
            title=("Private prototype / " + candidate["niche"])[:128],
            niches=[candidate["niche"]],
            purpose="experiment",
            provider=execution.provider,
            max_cost_usd=min(execution.max_cost_usd, execution.max_job_cost_usd * 20),
            max_steps=20,
            generation=request.generation,
            economics=candidate["economics"]["base"].get("inputs", {}),
        ),
        f"research-product:{portfolio.id}:{candidate['id']}",
    )
    workflow.brief = {
        **workflow.brief,
        "research_portfolio_id": str(portfolio.id),
        "research_candidate_id": candidate["id"],
        "research_evidence_ids": candidate["evidence_ids"],
        "research_economics": candidate["economics"],
        "research_hypothesis": {
            key: candidate[key] for key in ("category", "ranking_version", "priority_score")
        },
        "recipe_fit_owner_confirmed": True,
    }
    state["product_workflows"].append(
        {"candidate_id": candidate["id"], "workflow_id": str(workflow.id)}
    )
    portfolio.state = state
    audit(
        session,
        "research.product_handoff",
        portfolio.id,
        actor="owner",
        details={"workflow_id": str(workflow.id), "provider": execution.provider},
    )
    return workflow


def scheduled_tick(session, schedule, now):
    """Existing schedule approval/interval gate runs before entering here."""
    request = PortfolioCreate.model_validate(schedule.template["portfolio"])
    if request.execution.provider != "mock":
        raise DomainError("real_campaign_requires_explicit_owner_creation", 403)
    if schedule.template.get("mode") == "incremental":
        previous = session.scalar(
            select(ResearchPortfolio)
            .where(
                ResearchPortfolio.status.in_(["analyzing", "analysis_ready"]),
            )
            .order_by(ResearchPortfolio.created_at.desc())
            .limit(1)
        )
        if previous:
            from app.research_contracts import ResearchSeed

            followups = [
                ResearchSeed(query=value["niche"], category=value["category"])
                for value in ranking(session, previous)
                if value["deep_analysis_eligible"]
            ][:3]
            unique_seeds = {normalize(seed.query): seed for seed in followups + request.seeds}
            request = request.model_copy(update={"seeds": list(unique_seeds.values())[:10]})
    slot = int(now.timestamp()) // schedule.min_interval_seconds
    portfolio = create_portfolio(session, request, f"research-schedule:{schedule.id}:{slot}")
    schedule.template = {**schedule.template, "active_portfolio_id": str(portfolio.id)}
    advance_portfolio(session, portfolio, max_requests=1)
    if portfolio.status == "analysis_ready":
        start_analysis(session, portfolio)
    if schedule.template.get("mode") == "strategy":
        from app.campaign_policy import policy

        execution = policy(portfolio)
        workflow = create_workflow(
            session,
            WorkflowCreate(
                title="Research strategy review",
                niches=[seed.query for seed in request.seeds],
                purpose="strategy",
                provider=execution.provider,
                max_cost_usd=min(execution.max_cost_usd, execution.max_job_cost_usd * 16),
            ),
            f"research-strategy:{schedule.id}:{slot}",
        )
        workflow.brief = {**workflow.brief, "research_portfolio_id": str(portfolio.id)}
    return {
        "portfolio_id": str(portfolio.id),
        "status": portfolio.status,
        "continuation_required": portfolio.status == "discovering",
    }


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
