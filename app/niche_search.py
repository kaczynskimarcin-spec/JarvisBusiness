"""Free, bounded evidence search for the niches one campaign compares.

Every query has one chance to run inside a short window. A source that is slow, limited or
broken is skipped and recorded; it can never hold the campaign.
"""

import hashlib
import re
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
MAX_QUERIES = 50
PER_QUERY = 4
PER_NICHE = 6
NEARBY_WORDS = 10
FOCUSED = 12
# Practical question sites come first: they describe real needs. Slow or loose sources go last.
SOURCES = (
    "owner_import",
    "stackexchange.3dprinting",
    "stackexchange.diy",
    "stackexchange.woodworking",
    "stackexchange.lifehacks",
    "stackexchange.photography",
    "stackexchange.superuser",
    "hn",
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
    """English names end with the thing itself, so a shorter question keeps the last words."""
    thing = re.split(r"\b(?:for|with|in|on|to|from)\b", niche)[0]
    return " ".join((hypothesis_terms(thing) or hypothesis_terms(niche))[-limit:]) or niche


def on_topic(source, niche):
    """Loose public search also returns texts that share one word, or two pages apart."""
    provenance = source.provenance or {}
    if provenance.get("owner_import") or provenance.get("learning_outcome"):
        return True
    terms = [term.removesuffix("s") for term in hypothesis_terms(niche)]
    needed = min(2, len(set(terms)))
    forms = [re.compile(re.escape(term) + r"(s|es|ed|ing|er|ers)?") for term in terms]
    text = f"{source.title} {source.excerpt}".lower()
    places = [
        (index, number)
        for index, word in enumerate(re.findall(r"[a-z0-9]+", text))
        for number, form in enumerate(forms)
        if form.fullmatch(word)
    ]
    return (
        any(
            len({number for index, number in places if start <= index <= start + NEARBY_WORDS})
            >= needed
            for start, _ in places
        )
        or not needed
    )


SAME_THING = {
    word: group[0]
    for group in (
        ("cable", "cord", "wire", "charger", "lead", "plug"),
        ("holder", "clip", "organizer", "organiser", "stand", "rack", "mount", "hook", "keeper"),
        ("holder", "storage", "tidy", "dock", "guide", "hanger", "caddy", "management"),
        ("opener", "remover", "gripper"),
        ("phone", "smartphone", "cellphone"),
        ("jar", "lid", "bottle", "cap"),
        ("drawer", "divider", "tray"),
    )
    for word in group
}


def meaning(niche):
    """Different words for one thing count as one; the English singular is enough here."""
    words = (term.removesuffix("s") for term in hypothesis_terms(niche))
    return {SAME_THING.get(word, word) for word in words}


def repeats(niche, past):
    """The same thing again: two shared words, or one that several campaigns already used."""
    words, own = [meaning(item) for item in past], meaning(niche)
    return any(len(own & item) >= min(2, len(own)) for item in words) or any(
        sum(term in item for item in words) >= 2 for term in own - {"holder"}
    )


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
        relevant = [source for source in result["sources"] if on_topic(source, item["niche"])]
        found = [str(source.id) for source in relevant[:PER_QUERY]]
        off_topic = len(result["sources"]) - len(relevant)
        log.append(
            {**item, "status": result["status"], "found": len(found), "off_topic": off_topic}
        )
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
        found = [row for row in found if str(row.id) in order or on_topic(row, group["niche"])]
        found = sorted(found, key=lambda row: order.get(str(row.id), len(order)))
        for row in found[:limit]:
            rows.setdefault(row.id, row)
    return list(rows.values())
