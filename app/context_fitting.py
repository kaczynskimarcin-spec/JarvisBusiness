"""Fit an input to the model limit without dropping evidence, decisions or criteria."""

import copy


def optional_context_variants(context):
    """Fit optional history without dropping evidence, typed decisions or acceptance criteria."""
    context = copy.deepcopy(context)
    context.setdefault("coordination", {})
    omitted = []
    attribution = context.get("commerce_context", {}).get("attribution", {})
    trace = attribution.get("decisions", [])
    if isinstance(trace, list) and trace:
        # Lossless tabular encoding: provenance, decisions and every measurement remain.
        common = {}
        routings = [item.get("routing") or {} for item in trace]
        for key, value in routings[0].items():
            if all(key in routing and routing[key] == value for routing in routings):
                common[key] = value
        for item in trace:
            item["routing"] = {
                key: value
                for key, value in (item.get("routing") or {}).items()
                if key not in common
            }
        columns = list(dict.fromkeys(key for item in trace for key in item))
        attribution["decisions"] = {
            "encoding": "columns_rows",
            "columns": columns,
            "rows": [[item.get(key) for key in columns] for item in trace],
            "shared_routing_fields": common,
        }
        omitted.append("commerce_trace_lossless_table")
        context["coordination"]["omitted_context"] = list(omitted)
        yield copy.deepcopy(context), list(omitted)
    brief = context.get("brief", {})
    if brief.get("experiment_plan"):
        plan = brief.pop("experiment_plan")
        brief["constraints"] = list(
            dict.fromkeys(brief.get("constraints", []) + plan.get("constraints", []))
        )
        omitted.append("brief.experiment_plan_host_metadata")
    for field in ("experiment_plan_hash", "available_production"):
        if field in brief:
            brief.pop(field)
            omitted.append("brief." + field)
    duplicate_fields = {
        "economics": "finance",
        "performance": "metrics",
        "feedback": "feedback",
        "generation": "generation",
        "pilot_plan": None,
        "pilot_resume": None,
    }
    for field, canonical in duplicate_fields.items():
        if field in brief and (canonical is None or context.get(canonical)):
            brief.pop(field)
            omitted.append("brief." + field)
    # These are duplicate narratives, never the canonical evidence/decision/check fields.
    for field in ("history", "execution_history", "execution_measurements"):
        if context.get(field):
            context[field] = {} if field == "history" else []
            omitted.append(field)
    for item in context.get("coordination", {}).get("dependencies", {}).values():
        item.pop("result_excerpt", None)
    if omitted:
        context["coordination"]["omitted_context"] = list(omitted)
        yield copy.deepcopy(context), list(omitted)
    if context.get("production_options"):
        context.pop("production_options")
        omitted.append("production_options")
        context["coordination"]["omitted_context"] = list(omitted)
        yield copy.deepcopy(context), list(omitted)
    for field in ("agent_memory", "shared_experience"):
        while context.get(field):
            removable = [
                index
                for index, item in enumerate(context[field])
                if not (
                    field == "shared_experience"
                    and item.get("kind") == "lesson"
                    and item.get("record_state") == "confirmed"
                )
            ]
            if not removable:
                break
            context[field].pop(removable[-1])
            if field not in omitted:
                omitted.append(field)
            context["coordination"]["omitted_context"] = list(omitted)
            yield copy.deepcopy(context), list(omitted)
    dependencies = context.get("coordination", {}).get("dependencies", {})
    if any("result_excerpt" in item for item in dependencies.values()):
        for item in dependencies.values():
            item.pop("result_excerpt", None)
        omitted.append("dependency_excerpts")
        context["coordination"]["omitted_context"] = list(omitted)
        yield copy.deepcopy(context), list(omitted)
    opportunities = (context.get("market_intelligence") or {}).get("opportunities", [])
    if opportunities:
        # Host-made presentation text; evidence, economics, gaps and blockers all remain.
        for item in opportunities:
            for field in (
                "product_brief",
                "production_fit",
                "ranking_version",
                "score_meaning",
                "unmet_need_hypotheses",
            ):
                item.pop(field, None)
        omitted.append("opportunity_presentation")
        context["coordination"]["omitted_context"] = list(omitted)
        yield copy.deepcopy(context), list(omitted)
    if context.get("learning_analysis"):
        analysis = context["learning_analysis"]
        fields = ("runs", "successes", "known_cost_usd", "unknown_costs", "mean_seconds")
        analysis["agent_metrics"] = {
            "columns": list(fields),
            "rows": {
                row["agent"]: [row[field] for field in fields] for row in analysis.pop("agents", [])
            },
        }
        for sample in analysis.get("source_jobs", []):
            sample.pop("result_excerpt", None)
        omitted.append("learning_detail_excerpts")
        context["coordination"]["omitted_context"] = list(omitted)
        yield copy.deepcopy(context), list(omitted)
        observations = analysis.get("model_observations", {})
        while len(observations.get("groups", [])) > 1:
            observations["groups"].pop()
            observations["context_groups_omitted"] = (
                observations.get("context_groups_omitted", 0) + 1
            )
            if "learning_optional_model_cohorts" not in omitted:
                omitted.append("learning_optional_model_cohorts")
            context["coordination"]["omitted_context"] = list(omitted)
            yield copy.deepcopy(context), list(omitted)
        while len(analysis.get("source_jobs", [])) > 1:
            analysis["source_jobs"].pop()
            if "learning_job_samples" not in omitted:
                omitted.append("learning_job_samples")
            context["coordination"]["omitted_context"] = list(omitted)
            yield copy.deepcopy(context), list(omitted)
