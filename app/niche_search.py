"""Free, bounded evidence search for the niches one campaign compares.

Every query has one chance to run inside a short window. A source that is slow, limited or
broken is skipped and recorded; it can never hold the campaign.
"""

import hashlib
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select

from app.capabilities import load_config
from app.market_intelligence import hypothesis_terms
from app.models import SourceObservation
from app.registry import audit
from app.research import normalize
from app.research_sources import collect_sources

MAX_NICHES = 5
WINDOW_MINUTES = 8
MAX_QUERIES = 30
PER_QUERY = 4
PER_NICHE = 6
FOCUSED = 12
# Discussions show the need; repositories show existing alternatives. Slow sources go last.
SOURCES = (
    "owner_import",
    "hn",
    "stackexchange.3dprinting",
    "stackexchange.photography",
    "stackexchange.superuser",
    "hn.comments",
    "github.repositories",
)


def candidates_from(findings, limit=MAX_NICHES):
    """A few distinct niches, in the order the researcher ranked them."""
    result = {}
    for finding in findings:
        name = normalize(finding["niche"])[:128]
        if name and name not in result and len(result) < limit:
            result[name] = {
                "niche": name,
                "category": finding.get("category"),
                "customer": finding.get("customer", "")[:200],
                "evidence_ids": [],
            }
    return list(result.values())


def search_words(niche, limit=4):
    return " ".join(hypothesis_terms(niche)[:limit]) or niche


def schedule(session, candidates):
    """Queue one question per niche and suitable source, all niches before the next source."""
    adapters = load_config("research_engine.json")["adapters"]
    queue = [
        {
            "niche": item["niche"],
            "adapter": adapter,
            "query": item["niche"] if adapter == "owner_import" else search_words(item["niche"]),
        }
        for adapter in SOURCES
        if adapters.get(adapter, {}).get("enabled")
        for item in candidates
        if not item.get("category") or item["category"] in adapters[adapter]["categories"]
    ]
    now = session.scalar(select(func.clock_timestamp()))
    return {
        "queue": queue[:MAX_QUERIES],
        "until": (now + timedelta(minutes=WINDOW_MINUTES)).isoformat(),
        "log": [],
    }


def step(session, workflow):
    """Run at most one network read. Returns True while the search still has work to do."""
    search = workflow.brief.get("search")
    if not search or not search["queue"]:
        return False
    queue, log = list(search["queue"]), list(search["log"])
    candidates = [dict(item) for item in workflow.brief["candidates"]]
    until = datetime.fromisoformat(search["until"])
    waiting = []
    while queue:
        item = queue.pop(0)
        now = session.scalar(select(func.clock_timestamp()))
        result = (
            {"status": "window_closed", "sources": [], "network_request": False}
            if now >= until
            else collect_sources(session, item["adapter"], item["query"])
        )
        if result["status"] == "backoff" and datetime.fromisoformat(result["resume_at"]) < until:
            waiting.append(item)
            continue
        found = [str(source.id) for source in result["sources"][:PER_QUERY]]
        log.append({**item, "status": result["status"], "found": len(found)})
        candidate = next(c for c in candidates if c["niche"] == item["niche"])
        candidate["evidence_ids"] = list(dict.fromkeys(candidate["evidence_ids"] + found))
        shorter = search_words(item["niche"], 2)
        if (
            result["status"] in {"ok", "cached"}
            and not found
            and item["adapter"] != "owner_import"
            and shorter != item["query"]
            and len(log) + len(queue) + len(waiting) < MAX_QUERIES
        ):
            # Public search needs every word: one broader question replaces an empty answer.
            queue.append({**item, "query": shorter})
        if result["network_request"]:
            break
    search = {**search, "queue": queue + waiting, "log": log}
    workflow.brief = {**workflow.brief, "search": search, "candidates": candidates}
    if not search["queue"]:
        audit(
            session,
            "research.niche_search_finished",
            workflow.id,
            actor="worker",
            details={
                "queries": len(log),
                "sources": sum(len(item["evidence_ids"]) for item in candidates),
                "skipped": sum(item["status"] not in {"ok", "cached"} for item in log),
            },
        )
    return bool(search["queue"])


def candidate_id(niche):
    return hashlib.sha256(niche.encode()).hexdigest()[:24]


def evidence(session, workflow):
    """Current sources of the compared niches, or of the selected one, in a fair order."""
    brief = workflow.brief
    selected = brief.get("selected_niche")
    groups = [
        item for item in brief.get("candidates", []) if not selected or item["niche"] == selected
    ] or [{"niche": niche, "evidence_ids": []} for niche in brief["niches"]]
    limit = FOCUSED if len(groups) == 1 else PER_NICHE
    # A portfolio analysis already owns its evidence list.
    shared = brief.get("research_evidence_ids", [])
    rows = {}
    for group in groups:
        ids = list(dict.fromkeys(group["evidence_ids"] + shared))
        found = session.scalars(
            select(SourceObservation)
            .where(
                or_(
                    SourceObservation.id.in_([uuid.UUID(value) for value in ids]),
                    func.lower(SourceObservation.niche) == group["niche"],
                ),
                SourceObservation.expires_at > func.now(),
            )
            .order_by(SourceObservation.retrieved_at.desc(), SourceObservation.id)
            .limit(80)
        ).all()
        order = {value: index for index, value in enumerate(ids)}
        found = sorted(found, key=lambda row: order.get(str(row.id), len(order)))
        for row in found[:limit]:
            rows.setdefault(row.id, row)
    return list(rows.values())
