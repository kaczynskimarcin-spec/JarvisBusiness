"""Build versioned instructions from the accepted strategy and role configuration."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def bundled_prompt(spec):
    strategy = json.loads((ROOT / "config/business_strategy.json").read_text(encoding="utf-8"))
    if spec["strategy_profile"] != strategy["id"]:
        raise ValueError("Unknown business strategy profile")
    funnel = strategy["funnel"]
    market = strategy["target_market"]
    context = (
        f"Accepted business strategy: {strategy['id']} (version {strategy['version']}).\n"
        f"Priority products: {', '.join(strategy['priority_products'])}.\n"
        f"Primary market: {market['scope']}; "
        f"customer-facing language: {market['primary_language']}.\n"
        "Select niches and sales platforms independently from evidence; no platform is fixed.\n"
        f"Portfolio funnel: {funnel['discovery_niches']} candidate niches -> "
        f"{funnel['deep_analysis_niches']} deep analyses -> "
        f"{funnel['polished_products']} polished products.\n"
        "Campaign targets do not grant jobs or tools; host admission enforces all limits.\n"
        "Prefer free tools and deterministic code generation. Learn from actual sales.\n"
        f"Your strategy responsibility: {spec['strategy_focus']}\n"
    )
    common = (ROOT / "prompts/common.md").read_text(encoding="utf-8")
    role = (ROOT / f"prompts/{spec['role']}.md").read_text(encoding="utf-8")
    return common + "\n" + context + "\n" + role
