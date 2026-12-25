"""A bounded research campaign. Plans do not grant budgets or execute any models."""

import hashlib
import json
import re
import urllib.parse
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

from app.research import normalize

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_PATH = ROOT / "config/campaigns/pilot-001.json"


def load_campaign(path=None):
    campaign = json.loads((path or CAMPAIGN_PATH).read_text(encoding="utf-8"))
    candidates = [
        {
            "id": f"{group['id']}-{index:02d}",
            "niche": normalize(niche),
            "query": query,
            "family": group["family"],
            "site": group["site"],
            "customer_hypothesis": group["customer"],
        }
        for group in campaign["groups"]
        for index, (niche, query) in enumerate(group["niches"], 1)
    ]
    expected = campaign.get("targets", {}).get("discovery", 100)
    if (
        not 1 <= expected <= 100
        or len(candidates) != expected
        or len({c["niche"] for c in candidates}) != expected
    ):
        raise ValueError("Campaign requires its declared number of distinct hypotheses")
    return campaign, candidates


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def route_matches_catalog(route, expected):
    # API JSON encodes numeric DB prices as numbers; avoid binary float Decimal conversion.
    return route["model"] == expected["id"] and all(
        Decimal(str(route[key])) == Decimal(expected[name])
        for key, name in (
            ("input_per_million", "input"),
            ("output_per_million", "output"),
            ("cached_input_per_million", "cached"),
        )
    )


def quote_campaign(campaign, catalog):
    tiers = {
        "market-research": "analysis",
        "financial-analyst": "analysis",
        "manager": "decision",
        "independent-reviewer": "decision",
        "learning": "analysis",
    }
    steps = []
    total = Decimal(0)
    for step in campaign["model_steps"]:
        tier = step.get("profile") or (
            "economy" if step["phase"] == "screen" else tiers[step["agent_id"]]
        )
        model = catalog["models"][tier]
        upper = (
            Decimal(step.get("max_input_tokens", 16384)) * Decimal(model["input"]) * Decimal("1.25")
            + Decimal(step["max_output_tokens"]) * Decimal(model["output"])
        ) / 1000000
        total += upper * step["count"]
        steps.append({**step, "model": model["id"], "upper_per_job_usd": str(upper)})
    multiplier = (
        Decimal(catalog["fx"]["usd_pln"])
        * (1 + Decimal(campaign["fx_buffer_fraction"]))
        * (1 + Decimal(campaign["billing_buffer_fraction"]))
    )
    cap = (Decimal(campaign["proposed_limit_pln"]) / multiplier).quantize(
        Decimal("0.00000001"), rounding=ROUND_DOWN
    )
    if total > cap:
        raise ValueError("Campaign estimate exceeds the proposed PLN cap")
    return {
        "steps": steps,
        "maximum_model_requests": sum(s["count"] for s in steps),
        "reserved_upper_usd": str(total),
        "buffered_upper_pln": str(total * multiplier),
        "runtime_cap_usd": str(cap),
        "proposed_limit_pln": campaign["proposed_limit_pln"],
        "fx_rate": catalog["fx"]["usd_pln"],
        "fx_buffer": campaign["fx_buffer_fraction"],
        "billing_buffer": campaign["billing_buffer_fraction"],
        "billing_buffer_is_not_a_tax_determination": True,
        "tools": "public free search only; no paid built-in tools or images",
        "quote_expires_at": min(
            datetime.fromisoformat(catalog["price_valid_until"]),
            datetime.now(UTC) + timedelta(hours=6),
        ).isoformat(),
    }


def pack_sources(rows, limit=16):
    return [
        {
            "id": row["id"],
            "niche": row["niche"],
            "source_host": urllib.parse.urlsplit(row["url"]).hostname,
            "title": row["title"][:160],
            "excerpt": row["excerpt"][:500],
            "evidence_type": row["evidence_type"],
            "reliability": row["reliability"],
        }
        for row in rows[:limit]
    ]


def review_sources(candidates, observations):
    """Conservative title/context screen, not semantic relevance or demand validation."""
    known = {c["niche"]: c for c in candidates}
    contexts = {
        "utility_3d_models": {
            "3d",
            "printing",
            "printer",
            "filament",
            "openscad",
            "cadquery",
            "blender",
        },
        "photography_assets": {
            "photography",
            "photo",
            "photos",
            "camera",
            "lens",
            "image",
            "images",
        },
        "templates": {
            "spreadsheet",
            "spreadsheets",
            "template",
            "templates",
            "checklist",
            "workflow",
        },
        "automations": {"automation", "script", "python", "workflow", "backup", "file", "files"},
    }
    eligible, excluded = [], []
    for row in observations:
        candidate = known.get(row["niche"])
        if candidate is None:
            if (
                row["niche"] == "marketplace-platforms"
                and row["evidence_type"] == "official_report"
            ):
                eligible.append(row)
            else:
                excluded.append({"id": row["id"], "reason": "not_a_campaign_hypothesis"})
            continue
        title = normalize(row["title"])
        terms = re.findall(r"[a-z0-9]+", normalize(candidate["query"]))
        title_words = set(re.findall(r"[a-z0-9]+", title))
        has_query = all(term in title for term in terms)
        hn_context = "news.ycombinator.com" not in row["url"] or bool(
            title_words & contexts[candidate["family"]]
        )
        if has_query and hn_context:
            eligible.append(row)
        else:
            excluded.append({"id": row["id"], "reason": "title_or_domain_context_mismatch"})
    return eligible, excluded


def independent_context(campaign_id, findings, sources, financial):
    # Bounded evidence excerpts, identical for both first decisions. Full runs remain in DB.
    decisions = [
        {
            "niche": f["niche"][:100],
            "need": f["need"][:60],
            "opportunity": f["opportunity"][:80],
            "evidence_ids": f["evidence_ids"][:1],
            "unknowns": [str(value)[:60] for value in f.get("unknowns", [])[:1]],
        }
        for f in findings[:10]
    ]
    return {
        "brief": {
            "campaign_id": campaign_id,
            "scope": "research_only",
            "language": "en",
            "decision": "Name up to 3 defensible product hypotheses in reasons; no forced winners",
            "limitations": "Discussion only; sales, prices and costs remain unverified",
        },
        "niches": [f["niche"] for f in findings[:10]],
        "research": {"findings": decisions, "excerpts_limited": True},
        "sources": [
            {
                "id": r["id"],
                "url": r["url"],
                "title": r["title"][:160],
                "source_host": urllib.parse.urlsplit(r["url"]).hostname,
                "excerpt": r["excerpt"][:500],
                "evidence_type": r["evidence_type"],
                "retrieved_at": r.get("retrieved_at"),
            }
            for r in sources[:16]
        ],
        "financial_analysis": {
            "interpretation": financial.get("interpretation", "")[:400],
            "decision": financial.get("decision", "insufficient_data"),
            "risks": [str(r)[:100] for r in financial.get("risks", [])[:3]],
        },
    }


def financial_context(campaign_id, findings, sources):
    from app.tools import calculate_finance

    summary = independent_context(campaign_id, findings, sources, {})
    return {
        "brief": {
            "campaign_id": campaign_id,
            "scope": "Costs/prices unknown; compare platform terms",
        },
        "research": summary["research"],
        "sources": [
            {
                "id": r["id"],
                "source_host": urllib.parse.urlsplit(r["url"]).hostname,
                "excerpt": r["excerpt"][: 180 if r["evidence_type"] == "official_report" else 60],
                "evidence_type": r["evidence_type"],
            }
            for r in sources[:13]
        ],
        "finance": calculate_finance({}),
    }


def deep_context(finding, sources):
    # Bound even an unexpectedly verbose screening response before admitting the next paid job.
    summary = {
        "niche": finding["niche"][:100],
        "customer": finding["customer"][:80],
        "need": finding["need"][:200],
        "opportunity": finding["opportunity"][:300],
        "evidence_ids": finding["evidence_ids"][:3],
        "score": None,
        "confidence": finding["confidence"],
        "unknowns": [str(value)[:150] for value in finding["unknowns"][:3]],
    }
    return {
        "niches": [finding["niche"]],
        "sources": pack_sources(sources[:3]),
        "extraction": {"findings": [summary]},
        "instruction": "Analyze the need, differentiation, manufacturing/QA feasibility, "
        "missing demand evidence and next validation. No copied products.",
    }


def choose_shortlist(findings, candidates):
    known = {c["niche"]: c for c in candidates}
    supported = {
        normalize(f["niche"]): {**f, "niche": normalize(f["niche"])}
        for f in findings
        if normalize(f["niche"]) in known and f.get("evidence_ids")
    }
    # Coverage/strategy selection, explicitly not a profitability or sales ranking.
    return sorted(
        supported.values(),
        key=lambda f: (
            known[f["niche"]]["family"] != "utility_3d_models",
            -len(set(f["evidence_ids"])),
            f["niche"],
        ),
    )[:10]
