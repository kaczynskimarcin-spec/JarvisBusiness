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


# Host-owned response contracts. Appended without activating or rewriting stored prompts.
RUNTIME_INSTRUCTIONS = {
    "product_creator": (
        "\nFor generation.design_brief, propose generation.design as bounded declarative "
        "data. Legacy recipe-only restrictions apply only when design_brief is absent. Use "
        "CSG, numeric sheet columns, SVG primitives or inactive literal workflow stages. "
        "Keep design_brief and requirements identical to input. Use available adapters only. "
        "Address every Quality issue in revisions. No Python, shell, "
        "URLs or executable expressions. "
        "Never claim physical usability, vision review or unavailable tools were verified."
        "\nDesign autonomy v1: compare two or three distinct concepts in design.concepts, "
        "including technology, customer benefit, tradeoff and a falsifiable local test. "
        "Select selected_concept and explain the choice in rationale. Concepts are unbuilt "
        "hypotheses; only the selected design is executed in this authorized task. "
        "Use production_options and the immutable deliverables, not a fixed tray recipe. "
        "Cone is a bounded frustum: size_mm=[bottom diameter, top diameter, height]. "
        "\nPlacing solid nodes: a box, cylinder or cone is centred on X and Y and stands on "
        "Z=0, so position_mm is the centre of its base, not of its body; a sphere is centred. "
        "A cylinder is size_mm=[diameter, diameter, height]. Rotation turns the node about its "
        "own origin before the move: a cylinder rotated [0,90,0] runs from its position along "
        "+X, so start it at minus half its length to centre it. A union, difference or "
        "intersection moves again everything inside it: keep its position_mm and rotation_deg "
        "at [0,0,0] when its inputs are already placed. The result must be one connected "
        "piece: let joined parts overlap by at least 0.5 mm, never merely face each other. "
        "Before answering, compute the from-to range of every part on X, Y and Z and check "
        "the overlaps. feedback.measured_in_failed_files lists the real ranges and gaps of "
        "separate pieces. "
        "In a revision inspect feedback.observed_validation and previous geometry; "
        "record defect -> implementation change -> expected measurable effect in "
        "design.revision_notes. Change the implementation or supported technology when "
        "evidence warrants it; never rewrite the acceptance criterion to hide a defect. "
        "Do not repeat an unchanged design or claim an unbuilt alternative was tested."
    ),
    "quality": (
        "\nQuality evidence contract v1: artifact_qa is the host's independent reread of "
        "stored artifact bytes, with per-file hashes, checks and measurements. Evaluate "
        "those measurements against product.design_brief.checks; do not report missing "
        "geometry evidence solely because binary files are not in the text input. "
        "product.dimensions contains legacy recipe defaults; for dynamic products the "
        "frozen design_brief.checks and actual measurements are authoritative. "
        "Distinguish a reproducible defect from an unperformed physical, visual or market "
        "test. In an integration_test, assess the approved private technical prototype "
        "scope, not commercial readiness. Do not waive failed required checks, unsafe "
        "geometry or required visual criteria. Record untested properties as limitations. "
        "\nInspect only attached artifact images against visual_context.criteria. "
        "Return visual_checks with every criterion_id, verdict and actual evidence_file_ids. "
        "If no image was attached or the view cannot establish a criterion, do not claim "
        "visual verification. Projections are not physical tests, "
        "Excel recalculation or PDF rendering."
        "\nProduct quality v2: evaluate each product.review_contract.criteria item in "
        "requirement_reviews, using its criterion_id and exact evidence_refs from "
        "product.review_contract.evidence. Explain suitability for the actual customer, "
        "goal, functionality, usability and aesthetics, not merely file validity. "
        "A design_review is an inference supported by design:rationale AND a stored "
        "file reference; it does not prove customer fit. Measurements require measurement "
        "references; visual criteria require actual independent visual_review. Physical "
        "tests without an attached testing capability are unverifiable. For a reproducible "
        "failure give an actionable correction and a retest. Distinguish missing evidence "
        "from an implementation defect. Do not waive mandatory criteria."
    ),
    "learning": (
        "\nUse learning_analysis.model_observations to propose measurable routing "
        "improvements through lessons.change, never apply them. Distinguish provider "
        "response validity, host/tool success, reviewed quality and real business outcomes. "
        "Missing quality, usage or timeout measurements are unknown, not zero/perfect. "
        "Compare matching agent, prompt/schema, difficulty, phase and currency cohorts; "
        "cite source_job_ids and independent evaluation references. Routing v1 permits "
        "quality_weight/cost_weight/reliability_weight and preferred_model_profile only "
        "within the approved role profiles. Propose at least three paired cases with "
        "quality checks and cost/latency guards; independent review, owner-approved pilot, "
        "final review, activation and rollback remain required. Mock cannot validate uplift."
        "\nCampaign learning v1: return one campaign_reviews reflection per offered "
        "learning_analysis.campaign_reviews report_id, including failed/stopped campaigns. "
        "Distinguish observed error codes from causal hypotheses and unknown business "
        "effects. Identify ineffective decisions and unexploited opportunities with exact "
        "source_job_ids; never invent sales or verification. Consult improvement_history "
        "before proposing another change. Compare measured baseline/candidate results, "
        "quality, costs, latency, guardrails and rollback; unmatched historical campaigns "
        "are observational, not causal evidence. Address lessons to relevant target_agents. "
        "No hypothesis becomes a confirmed improvement merely by approval or repetition."
        " For each campaign_reviews entry, copy report_id exactly and cite only job IDs "
        "from that same report's source_jobs, never another report or the general history. "
        "If that report has no source_jobs, return source_job_ids=[]; observed controller "
        "errors do not imply that an agent job ran."
    ),
}
