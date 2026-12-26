"""A bounded research campaign. Plans do not grant budgets or execute any models."""

import hashlib
import json
import re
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
