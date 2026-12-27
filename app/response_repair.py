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
    "product_order_required": "Return the complete order in product_order with requirements and "
    "a design_brief.",
    "product_requirements_unavailable": "No available tool set covers these deliverables. "
    "Request only deliverables listed in coordination.production.",
    "product_tool_unavailable": "A chosen format has no available tool. Choose another format.",
    "quality_review_citation_invalid": "Review every product.review_contract criterion exactly "
    "once. A design_review pass must cite design:rationale and a file: reference; a file_check "
    "needs a file: reference and a measurement needs a measurement: reference. Keep an honest "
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
    "dynamic_design_required": "Return generation.design with a complete bounded design.",
    "evidence_not_in_input": "Cite only ids listed in sources of this request.",
    "improvement_baseline_not_in_host_context": "Copy baseline_version for the chosen scope from "
    "learning_analysis.improvement_targets.",
    "instruction_baseline_not_in_host_context": "For an instructions change, target must equal "
    "the agent of the referenced proposal and baseline_version its value in "
    "learning_analysis.improvement_targets.instructions.",
    "instruction_candidate_required": "A lesson with scope instructions needs proposal_index of "
    "the matching item in proposals; otherwise choose another scope.",
    "invalid_structured_output": "Follow the violated rule in "
    "provider_diagnostics.validation_errors at the given location.",
    "lesson_evidence_not_in_host_context": "Cite only job ids supplied in learning_analysis.",
    "lesson_proposal_not_found": "proposal_index must point to an existing item in proposals.",
    "lesson_recipient_not_in_host_context": "Choose target_agents only from "
    "learning_analysis.improvement_targets.instructions.",
    "openai_incomplete": "The previous answer was cut off at its output limit. Return a much "
    "shorter complete answer: fewer list items and brief texts.",
    "product_concept_technology_unavailable": "Choose a concept whose adapters are available in "
    "production_options and supported by the design.",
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
