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
        "\nRicher bodies, all optional; use what serves the part and its looks, and leave edges "
        "sharp where that suits the form. shape stays null for the other operations. "
        "rounded_box: size_mm plus shape.radius_mm, flat below and rounded at the sides and top. "
        "ellipsoid: three diameters in size_mm. "
        "extrude: shape.outline lists [x,y] points around the edge of a silhouette, size_mm[2] is "
        "the height, twist_deg turns and top_scale narrows or widens the top. "
        "revolve: shape.outline lists [radius,height] points of the right half from the bottom to "
        "the top; the host turns it around and closes it to the axis; an outline that goes up "
        "outside and back down inside makes a hollow wall. "
        "smooth=true turns an outline into soft curves. hull: the tight skin around its inputs. "
        "ring: shape.count copies of one input around "
        "the vertical axis through [0,0]. row: count copies, each moved by shape.step_mm. "
        "The form is your own decision: develop it from this customer, this use and what the "
        "research says already exists. Make the concepts differ in form, not only in wording, and "
        "select the one that best joins the function, the ordered reason to choose it and clean "
        "printing. Original work only, no known characters or brands. Keep walls "
        "at least 2 mm and slopes printable without supports, and make the underside flat, for "
        "example by an intersection or a cut below height 0. "
        "Always return a real body: when something cannot be met fully, build the closest part and "
        "name the gap. "
        "\nPlacing solid nodes: every box, cylinder, cone, sphere and richer body gets either "
        "attach or "
        "center_mm, the middle of its body on all three axes; its from-to range is the centre "
        "minus and plus half its size. A cylinder is size_mm=[diameter, diameter, height] along Z "
        "and turns about its middle: rotated [90,0,0] it runs along Y, [0,90,0] along X. "
        "A union, difference, intersection, hull, ring or row only joins placed parts: give it "
        "center_mm=null and rotation_deg=[0,0,0]. "
        "Prefer attach={to: earlier node, side, offset_mm}: the host calculates the place from "
        "the real boxes. Side top, bottom, left (-X), right (+X), front (-Y) or back (+Y) puts the "
        "node against that side, centred on the other two axes; center makes both centres equal. "
        "offset_mm then moves it. The result must be one connected piece: sink joined parts into "
        "each other by at least 0.5 mm. "
        "\nMaking an opening: never build it by placing separate plates at calculated distances. "
        "Start with one solid block and cut the opening out of it, with the cut exactly as large "
        "as the opening. For a slot of width S with walls T: block thickness S+2T, cut thickness S "
        "and longer than the block on every open side, attached to the block with side center and "
        "moved by offset_mm only towards the open side, so that the closed side keeps a wall T. "
        "For a hole: a cylinder longer than its part, attached with side center. Put anything "
        "added later outside the opening. The host rejects a cut that removes nothing. "
        "\nFunctions: design_brief.checks.fits lists the real objects the part must take. A stand "
        "needs no location: the finished part must have a flat underside and its weight above the "
        "middle of it. Return one fit_locations item for each other fit: axis is the direction in "
        "which a round object runs, or the direction across the thickness of a flat one; "
        "node is the cut or the part that forms the place and center_mm "
        "the offset from its centre, or node=null and center_mm in final "
        "coordinates, for example the middle of the gap between two plates. Make an opening "
        "larger and a peg or tab smaller than size_mm by about half of max_play_mm. The host "
        "measures the finished file there. "
        "feedback.measured_in_failed_files gives the real sizes, ranges, gaps and the problem of "
        "each failed function, and previous_product.design gives real_range, the true from-to box "
        "of every node: correct the node that causes the difference, or rebuild the opening as one "
        "block and one cut when the parts do not add up. "
        "State in the description and instructions only sizes that follow from the design. "
        "In a revision inspect feedback.observed_validation and previous geometry; "
        "record defect -> implementation change -> expected measurable effect in "
        "design.revision_notes. Change the implementation or supported technology when "
        "evidence warrants it; never rewrite the acceptance criterion to hide a defect. "
        "Do not repeat an unchanged design or claim an unbuilt alternative was tested."
    ),
    "quality": (
        "\nQuality evidence contract v1: artifact_qa is the host's independent reread of "
        "stored artifact bytes, with per-file hashes, checks and measurements. Evaluate "
        "those measurements against product.design_brief.checks; functional_fits says for every "
        "ordered function whether the finished file has it and with what size; do not report "
        "missing geometry evidence solely because binary files are not in the text input. "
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
        "A design_review is an inference supported by the product itself, a file:, content: or "
        "product: reference; it does not prove customer fit. Measurements require measurement "
        "references; visual criteria require actual independent visual_review. Physical "
        "tests without an attached testing capability are unverifiable. For a reproducible "
        "failure give an actionable correction and a retest. Distinguish missing evidence "
        "from an implementation defect. Do not waive mandatory criteria."
    ),
    "learning": (
        "\nCampaign learning v1: return one campaign_reviews reflection per offered "
        "learning_analysis.campaign_reviews report_id, including failed/stopped campaigns. "
        "Distinguish observed error codes from causal hypotheses and unknown business "
        "effects. Identify ineffective decisions and unexploited opportunities with exact "
        "source_job_ids; never invent sales or verification. Address lessons to the "
        "relevant target_agents from lesson_recipients. Approval or repetition does not "
        "turn a hypothesis into a proven improvement."
        " For each campaign_reviews entry, copy report_id exactly and cite only job IDs "
        "from that same report's source_jobs, never another report or the general history. "
        "If that report has no source_jobs, return source_job_ids=[]; observed controller "
        "errors do not imply that an agent job ran."
    ),
}
