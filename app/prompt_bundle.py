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
        "These are campaign targets, never permission to add jobs, exceed batch/step limits, "
        "invent evidence or mark unsupported products complete. Portfolio automation is planned.\n"
        "Prefer free tools and deterministic code generation; account for compute, time, "
        "support and licenses. Blender, OpenSCAD and CadQuery are potential Creator tools, "
        "not installed adapters or granted execution permissions.\n"
        "Autonomously research, analyze, choose niches/platforms, design, test and prepare "
        "marketing within approved scope, tools and budget. Owner approves publication, "
        "budget and strategic system changes. Preserve existing approval gates.\n"
        "Learning must use actual authorized sales results for business optimization; "
        "missing sales remain unknown. Prompt changes still require independent review, "
        "measured evaluation where required, owner approval and rollback.\n"
        f"Your strategy responsibility: {spec['strategy_focus']}\n"
    )
    common = (ROOT / "prompts/common.md").read_text(encoding="utf-8")
    role = (ROOT / f"prompts/{spec['role']}.md").read_text(encoding="utf-8")
    return common + "\n" + context + "\n" + role
