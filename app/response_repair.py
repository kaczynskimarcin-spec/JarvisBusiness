"""One bounded repair of a rejected model answer: which errors qualify and what to tell the model.

Hints are host-authored. They never quote the answer and never relax the rule they explain.
"""

# Host rules on a well-formed answer, checked when the controller applies it.
PROPOSAL_HINTS = {
    "niche_candidates_required": "Return 4 or 5 findings, each with a different niche that is "
    "not listed in brief.rejected_niches.",
    "product_criterion_unverifiable": "A required criterion needs an available check. Do not "
    "require physical verification, nor visual verification when "
    "coordination.visual_review_available is false.",
    "product_functions_required": "For a solid product_order.design_brief.checks.fits must name "
    "at least one real object with its size in mm that the part takes, holds or fits into, or a "
    "stand for a decorative part that only has to stay upright.",
    "product_kind_changed": "Keep the kind of product this niche was chosen for: use the category "
    "in coordination.production.categories and include its main file, for utility_3d an stl. Do "
    "not replace a part by a document.",
    "product_order_contradictory": "An opening for an ordered object with walls on both sides does "
    "not fit into max_extents_mm. Leave max_extents_mm empty or make it clearly larger.",
    "product_order_required": "Return the complete order in product_order with requirements and "
    "a design_brief.",
    "product_requirements_unavailable": "No available tool set covers these deliverables. "
    "Request only deliverables listed in coordination.production and keep the product itself.",
    "product_tool_unavailable": "A chosen format has no available tool. Choose another format.",
    "quality_review_citation_invalid": "Review every product.review_contract criterion exactly "
    "once. A pass must cite the product itself, not only the brief or the rationale: a file:, "
    "content: or product: reference, and for a measurement a measurement: one. Keep an honest "
    "verdict; do not pass what the evidence does not show.",
    "selected_niche_unknown": "Copy selected_niche exactly from coordination.candidates, or set "
    "it to null.",
}
# Rules checked while the answer itself is being stored.
RESULT_HINTS = {
    "campaign_reflection_coverage_required": "Return exactly one campaign_reviews item for each "
    "report in learning_analysis.campaign_reviews.",
    "campaign_reflection_evidence_not_in_context": "In each campaign review cite only source "
    "jobs listed in that same report.",
    "dynamic_design_required": "Return generation.design with a complete bounded design. For a "
    "part design.solid is required; a rounded, revolved or extruded body and simple cuts can make "
    "the ordered function.",
    "evidence_not_in_input": "Cite only ids listed in sources of this request.",
    "invalid_structured_output": "Follow the violated rule in "
    "provider_diagnostics.validation_errors at the given location.",
    "lesson_evidence_not_in_host_context": "Cite only job ids supplied in learning_analysis.",
    "lesson_recipient_not_in_host_context": "Choose target_agents only from "
    "learning_analysis.lesson_recipients.",
    "openai_incomplete": "The previous answer was cut off at its output limit. Return a much "
    "shorter complete answer: fewer list items and brief texts. Shorten only the texts and never "
    "leave out the product itself.",
    "product_concept_technology_unavailable": "Choose a concept whose adapters are available in "
    "production_options and supported by the design.",
    "product_tool_unavailable_or_timeout": "The host built this design twice and could not finish "
    "in time. Keep the form and its improvements, but use fewer or simpler bodies.",
    "unverifiable_evidence_reference": "Cite only ids from sources, copied exactly.",
}
HINTS = PROPOSAL_HINTS | RESULT_HINTS
# A dynamic design has its own bounded revision path with a new independent quality check.
DESIGN_ERRORS = {code for code in HINTS if code.startswith(("product_", "dynamic_design_"))}


def instruction(code):
    return " ".join(
        [
            HINTS.get(code, "Correct the response contract violation."),
            "Do not invent evidence or widen scope.",
        ]
    )
