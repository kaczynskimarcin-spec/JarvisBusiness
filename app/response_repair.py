"""One bounded repair of a rejected model answer: which errors qualify and what to tell the model.

Hints are host-authored. They never quote the answer and never relax the rule they explain.
"""

# Host rules on a well-formed proposal, checked when the controller applies it.
PROPOSAL_HINTS = {
    "agent_competency_mismatch": "Request only competencies listed for the chosen agent in "
    "coordination.available_agents, or leave required_competencies empty.",
    "campaign_product_limit": "Propose fewer creation tasks: brief.max_products is the limit.",
    "communication_tools_are_read_only": "A communication task may select only memory.read; "
    "set tool_choices to null.",
    "delegation_depth_limit": "No further delegation is allowed here: return an empty tasks list.",
    "duplicate_task_key": "Give every proposed task its own unique key.",
    "initial_assessment_dependencies_differ": "Give both assessment tasks exactly the same "
    "depends_on list.",
    "initial_assessment_evidence_only": "The first assessment tasks may depend, also indirectly, "
    "only on research, finance or performance tasks.",
    "initial_assessment_pair_required": "Propose at most two first assessments: one for the "
    "manager and one for the independent reviewer.",
    "initial_assessment_roles_differ": "The two first assessments need different agents: the "
    "manager and the independent reviewer.",
    "initial_reanalysis_only": "From an initial assessment propose only research, finance or "
    "performance tasks, or no tasks.",
    "invalid_reply_reference": "Set reply_to to an id from coordination.messages or to null.",
    "message_reply_forbidden": "Reply only to a message addressed to you and send the answer to "
    "its sender; otherwise set reply_to to null.",
    "owner_recommendation_recipient": "A message of kind owner_recommendation must have the "
    "recipient owner.",
    "product_criterion_unverifiable": "A required criterion needs an available check. Do not "
    "require physical verification, nor visual verification when "
    "coordination.visual_review_available is false.",
    "product_deliverables_not_covered": "The chosen formats do not produce every requested "
    "deliverable. Match them or use selection auto.",
    "product_marketing_requires_quality_dependency": "A marketing task for a product must also "
    "depend on the quality task that checks this product.",
    "product_requirements_unavailable": "No available tool set covers these deliverables. "
    "Request fewer deliverables or allow other adapters.",
    "product_tool_unavailable": "A chosen format has no available tool. Choose another format.",
    "quality_requires_product_dependency": "A quality task must depend on the creation task it "
    "checks.",
    "quality_review_citation_invalid": "Review every product.review_contract criterion exactly "
    "once. A design_review pass must cite design:rationale and a file: reference; a file_check "
    "needs a file: reference and a measurement needs a measurement: reference. Keep an honest "
    "verdict; do not pass what the evidence does not show.",
    "reconciliation_reanalysis_only": "From a reconciliation propose only research, finance or "
    "performance tasks, or no tasks.",
    "research_candidate_not_found": "Set candidate_id to an id from "
    "market_intelligence.opportunities, or to null for a new hypothesis.",
    "task_dependency_cycle": "Remove the circular dependency between tasks.",
    "task_dependency_not_found": "In depends_on use only keys from this proposal or from "
    "coordination.task_keys.",
    "task_key_conflict": "This key already belongs to another task. Use a new key.",
    "task_outside_research_scope": "This campaign allows no creation, quality or marketing tasks.",
    "task_role_forbidden": "Choose a kind listed in task_kinds of the chosen agent.",
    "tool_unavailable_or_forbidden": "Choose tools only from selectable_tools of the chosen "
    "agent, or set tool_choices to null.",
    "workflow_step_limit": "Propose fewer tasks: coordination.remaining_steps is the limit and "
    "the host may add one independent assessment.",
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
