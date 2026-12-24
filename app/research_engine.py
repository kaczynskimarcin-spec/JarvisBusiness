"""Resumable portfolio discovery; bounded public reads and existing agent workflows."""

import copy
import hashlib
import uuid
from datetime import timedelta

from sqlalchemy import func, or_, select

from app.capabilities import load_config
from app.errors import DomainError
from app.market_intelligence import analyze_opportunity, candidate_from_source
from app.models import Approval, Artifact, Job, ResearchPortfolio, SourceObservation, Workflow
from app.registry import audit
from app.research import normalize
from app.research_contracts import PortfolioCreate
from app.research_sources import canonical_url, collect_sources, describe_sources
from app.team_memory import remember
from app.workflow_schemas import WorkflowCreate
from app.workflows import create_workflow


def create_portfolio(session, request, key):
    digest = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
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
    available = {item["id"] for item in describe_sources()["adapters"] if item["available"]}
    if not set(request.adapters) <= available:
        raise DomainError("research_adapter_unavailable", 422)
    frontier = []
    for seed in request.seeds:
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
            "targets": config["targets"],
            "analysis_cohort": "mock",
            "api_cost_usd": "0",
        },
    )
    session.add(row)
    session.flush()
    audit(session, "research.portfolio_created", row.id, actor="owner")
    return row


def ranking(session, portfolio):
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
        )
        for candidate in candidates
    ]
    return sorted(ranked, key=lambda value: (-value["priority_score"], value["id"]))


def queue_key(item):
    return item["adapter"] + ":" + normalize(item["query"])


def advance_portfolio(session, portfolio, *, max_requests=1):
    """Caller locks portfolio. Each step performs at most three bounded free reads."""
    if portfolio.status != "discovering":
        raise DomainError("research_portfolio_not_discovering")
    now = session.scalar(select(func.now()))
    if portfolio.deadline <= now:
        portfolio.status = "expired"
        return portfolio
    state = copy.deepcopy(portfolio.state)
    config = load_config("research_engine.json")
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
        seen_queries = set(state["visited"]) | {queue_key(pending) for pending in state["frontier"]}
        for source in result["sources"]:
            candidate = candidate_from_source(source, item["category"])
            if candidate is None:
                continue
            origin = canonical_url(source.url)
            existing = next(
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
            )[:12]
            candidate["origins"] = list(dict.fromkeys(candidate.get("origins", []) + [origin]))[:12]
            candidates[candidate["id"]] = candidate
            # Query expansion is anchored to a retrieved title, not a fabricated niche count.
            analysis = analyze_opportunity(candidate, [source], now)
            if not analysis["need_signals"]:
                continue
            for adapter in request.adapters:
                if candidate["category"] not in config["adapters"][adapter]["categories"]:
                    continue
                for query in (candidate["niche"], candidate["niche"][:105] + " alternative"):
                    expanded = {
                        "query": query[:128],
                        "category": candidate["category"],
                        "adapter": adapter,
                    }
                    if (
                        queue_key(expanded) not in seen_queries
                        and len(seen_queries) < config["max_frontier"]
                    ):
                        state["frontier"].append(expanded)
                        seen_queries.add(queue_key(expanded))
        if len(candidates) >= state["targets"]["discovery"]:
            break
    state["candidates"] = list(candidates.values())
    state["revision"] += 1
    portfolio.state = state
    complete = len(candidates) >= state["targets"]["discovery"]
    exhausted = not state["frontier"] or state["queries_processed"] >= request.max_requests
    if expired:
        portfolio.status = "expired"
    elif complete or exhausted:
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
    if portfolio.state["analysis_workflows"]:
        return portfolio
    if portfolio.status != "analysis_ready":
        raise DomainError("research_analysis_not_ready")
    now = session.scalar(select(func.now()))
    if portfolio.deadline <= now:
        portfolio.status = "expired"
        return portfolio
    state = copy.deepcopy(portfolio.state)
    selected = [value for value in ranking(session, portfolio) if value["deep_analysis_eligible"]][
        : state["targets"]["deep_analysis"]
    ]
    for candidate in selected:
        workflow = create_workflow(
            session,
            WorkflowCreate(
                title=(portfolio.title[:70] + " / " + candidate["niche"])[:128],
                niches=[candidate["niche"]],
                purpose="research",
                provider="mock",
                max_cost_usd="0",
                max_steps=16,
            ),
            f"research:{portfolio.id}:{candidate['id']}",
        )
        workflow.brief = {
            **workflow.brief,
            "research_portfolio_id": str(portfolio.id),
            "research_candidate_id": candidate["id"],
            "research_evidence_ids": candidate["evidence_ids"],
            "research_hypothesis": {
                key: candidate[key] for key in ("category", "ranking_version", "priority_score")
            },
        }
        state["analysis_workflows"].append(
            {"candidate_id": candidate["id"], "workflow_id": str(workflow.id)}
        )
    portfolio.state = state
    portfolio.status = "analyzing" if selected else "insufficient_evidence"
    audit(
        session,
        "research.analysis_handoff",
        portfolio.id,
        details={"workflows": len(selected), "provider": "mock"},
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
        )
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
        if recommended and workflow.status == "completed":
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
        "progress": {
            "discovered": len(ranked),
            "deep_analysis_started": len(children),
            "polished_products": len(accepted),
            "accepted_mock_prototypes": len(mock_accepted),
        },
        "requests_used": portfolio.state["requests_used"],
        "queries_processed": portfolio.state["queries_processed"],
        "request_limit": portfolio.state["request"]["max_requests"],
        "last_collection": portfolio.state["last_collection"],
        "ranking": ranked,
        "analyses": children,
        "product_shortlist": shortlist,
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
    if not candidate["deep_analysis_eligible"]:
        raise DomainError("research_evidence_expired")
    workflow = create_workflow(
        session,
        WorkflowCreate(
            title=("Private prototype / " + candidate["niche"])[:128],
            niches=[candidate["niche"]],
            purpose="experiment",
            provider="mock",
            max_cost_usd="0",
            max_steps=20,
            generation=request.generation,
        ),
        f"research-product:{portfolio.id}:{candidate['id']}",
    )
    workflow.brief = {
        **workflow.brief,
        "research_portfolio_id": str(portfolio.id),
        "research_candidate_id": candidate["id"],
        "research_evidence_ids": candidate["evidence_ids"],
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
        details={"workflow_id": str(workflow.id), "provider": "mock"},
    )
    return workflow


def scheduled_tick(session, schedule, now):
    """Existing schedule approval/interval gate runs before entering here."""
    request = PortfolioCreate.model_validate(schedule.template["portfolio"])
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
        workflow = create_workflow(
            session,
            WorkflowCreate(
                title="Research strategy review",
                niches=[seed.query for seed in request.seeds],
                purpose="strategy",
                provider="mock",
                max_cost_usd="0",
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
    result = []
    for niche in brief["niches"][:3]:
        related = [
            row
            for row in sources
            if row.niche == niche or str(row.id) in brief.get("research_evidence_ids", [])
        ]
        candidate = {
            "id": hashlib.sha256(niche.encode()).hexdigest()[:24],
            "niche": niche,
            "category": brief.get("research_hypothesis", {}).get("category", "utility_3d"),
            "evidence_ids": [str(row.id) for row in related],
        }
        result.append(compact_opportunity(analyze_opportunity(candidate, related, now)))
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
