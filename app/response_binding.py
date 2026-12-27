"""Bind a role's response schema to the values the host supplied in this very request.

Every rule here mirrors a host check that runs after the paid call. The checks stay in place;
the schema only stops a strict response from choosing something the host would then reject.
"""

import copy

NULL = {"type": "null"}


def choice(values):
    return {"type": "string", "enum": sorted(values)}


def optional(values):
    return {"anyOf": [choice(values), NULL]} if values else dict(NULL)


def fields(defs, name):
    return defs.get(name, {}).get("properties")


def limit_items(array, values):
    """An array may contain only supplied values; with none supplied it must stay empty."""
    if values:
        array["items"] = choice(values)
    else:
        array.pop("minItems", None)
        array["maxItems"] = 0


def share(defs, name, *varying):
    """Variants of one shape refer to its common fields once, which keeps the schema small."""
    properties = defs[name]["properties"]
    for field, value in properties.items():
        if field not in varying and "$ref" not in value:
            defs[f"{name}_{field}"] = value
            properties[field] = {"$ref": f"#/$defs/{name}_{field}"}
    return defs[name]


def bind_response(schema, context):
    defs = schema.get("$defs", {})
    coordination = context.get("coordination") or {}
    bind_step(schema, defs, coordination)
    if coordination.get("visual_review_available") is False:
        bind_unavailable_vision(defs)
    if "review_contract" in (context.get("product") or {}):
        bind_quality(schema, defs, context)
    if (context.get("learning_analysis") or {}).get("improvement_targets"):
        bind_learning(defs, context["learning_analysis"])
    prune(schema)


def bind_step(schema, defs, coordination):
    """Each process step may fill only its own fields; the rest stays empty and costs nothing."""
    output, step = schema.get("properties", {}), coordination.get("step")
    if "selected_niche" in output:
        names = {item["niche"] for item in coordination.get("candidates", [])}
        output["selected_niche"] = optional(names if step == "compare_candidates" else ())
        finding = fields(defs, "Finding")
        if step == "compare_candidates" and names:
            finding["niche"] = choice(names)
        if step == "name_candidates":
            finding["category"] = choice(coordination["production"]["categories"])
    if "assumed_economics" in output:
        currency = (coordination.get("owner_inputs") or {}).get("currency")
        if coordination.get("kind") != "finance":
            output["assumed_economics"] = dict(NULL)
        elif currency:
            defs["AssumedEconomics"]["properties"]["currency"] = choice({currency})
    if "product_order" in output:
        if step == "product_order":
            bind_order(output, defs, coordination)
        else:
            output["product_order"] = dict(NULL)
        if coordination.get("kind") in {"assessment", "planning"}:
            # In the process everything unresolved is a risk or a typed hard blocker.
            output["blockers"]["maxItems"] = 0
        else:
            output["hard_blockers"]["maxItems"] = 0


def bind_order(output, defs, coordination):
    """An order is always a described product; the Creator owns the design."""
    output["product_order"] = {"$ref": "#/$defs/ProductSpec"}
    output["hard_blockers"]["maxItems"] = 0
    spec, needs = fields(defs, "ProductSpec"), fields(defs, "ProductRequirements")
    spec["design"] = dict(NULL)
    spec["design_brief"] = {"$ref": "#/$defs/DesignBrief"}
    spec["requirements"] = {"$ref": "#/$defs/ProductRequirements"}
    spec["selection"] = choice({"auto"})
    spec["template"] = choice({"declarative-product-v1"})
    production = coordination.get("production") or {}
    if production.get("deliverables"):
        known = set(needs["deliverables"]["items"]["enum"])
        needs["deliverables"]["items"] = choice(known & set(production["deliverables"]))
        needs["category"] = choice(production["categories"])


def bind_unavailable_vision(defs):
    """No verified vision quote: a visual requirement could never be checked or passed."""
    checks, criterion = fields(defs, "AcceptanceChecks"), fields(defs, "ProductCriterion")
    if checks:
        checks["visual_criteria"]["maxItems"] = 0
    if criterion:
        criterion["verification"]["enum"] = [
            value for value in criterion["verification"]["enum"] if value != "visual"
        ]


def bind_quality(schema, defs, context):
    contract = context["product"]["review_contract"]
    review = fields(defs, "RequirementReview")
    rows = schema.get("properties", {}).get("requirement_reviews")
    criteria = {item["id"] for item in contract["criteria"]}
    if review and rows:
        rows["maxItems"] = len(criteria)
        if criteria:
            review["criterion_id"] = choice(criteria)
            limit_items(review["evidence_refs"], set(contract["evidence"]))
    visual = context.get("visual_context") or {}
    check = fields(defs, "VisualCheck")
    rows = schema.get("properties", {}).get("visual_checks")
    if check and rows:
        images = {item["file_id"] for item in visual.get("images", [])}
        wanted = {item["id"] for item in visual.get("criteria", [])}
        if images and wanted:
            check["criterion_id"] = choice(wanted)
            check["evidence_file_ids"]["items"] = choice(images)
            rows["maxItems"] = min(8, len(wanted))
        else:
            rows["maxItems"] = 0


def lesson_sources(analysis):
    """The only job references a lesson may cite; shared with the host check."""
    found = {item["id"] for item in analysis.get("source_jobs", [])}
    found.update(item["job_id"] for item in analysis.get("business", []))
    found.update(
        item["job_id"] for item in analysis.get("production", {}).get("recent_versions", [])
    )
    for group in analysis.get("model_observations", {}).get("groups", []):
        found.update(group.get("source_job_ids", []))
    for report in analysis.get("campaign_reviews", []):
        found.update(item["id"] for item in report.get("source_jobs", []))
    return found


def bind_learning(defs, analysis):
    from app.learning_contracts import SETTING_KEYS

    targets = analysis["improvement_targets"]
    agents = targets.get("instructions", {})
    improvement, lesson = fields(defs, "Improvement"), defs.get("Lesson")
    if improvement and agents:
        improvement["agent_id"] = choice(agents)
    plan = defs.get("ImprovementPlan")
    if not lesson or not plan:
        return
    sources = lesson_sources(analysis)
    limit_items(lesson["properties"]["target_agents"], set(agents))
    lesson["properties"]["source_job_ids"]["items"] = {"$ref": "#/$defs/LessonSource"}
    share(defs, "Lesson", "scope", "proposal_index", "change")
    share(defs, "ImprovementPlan", "scope", "target", "baseline_version", "settings")
    share(defs, "ProposedSetting", "key")
    variants = []
    for scope, keys in SETTING_KEYS.items():
        baseline = set(agents.values()) if scope == "instructions" else {targets.get(scope)}
        baseline.discard(None)
        proposal = copy.deepcopy(plan)
        change = proposal["properties"]
        change["scope"] = choice({scope})
        change["settings"]["maxItems"] = len(keys)
        if baseline:
            change["baseline_version"] = choice(baseline)
        if scope == "instructions" and agents:
            change["target"] = choice(agents)
        setting = copy.deepcopy(defs["ProposedSetting"])
        setting["properties"]["key"] = choice(keys)
        change["settings"]["items"] = {"$ref": f"#/$defs/Setting_{scope}"}
        variant = copy.deepcopy(lesson)
        row = variant["properties"]
        row["scope"] = choice({scope})
        reference = {"$ref": f"#/$defs/Plan_{scope}"}
        required = scope in {"instructions", "routing", "tools"}
        if required and not baseline:
            continue
        row["change"] = (
            reference if required else {"anyOf": [reference, NULL]} if baseline else dict(NULL)
        )
        if scope == "instructions":
            row["proposal_index"] = {"type": "integer", "minimum": 0, "maximum": 2}
        defs[f"Plan_{scope}"], defs[f"Setting_{scope}"] = proposal, setting
        variants.append(variant)
    # Providers bound the total enum size; a shorter list only narrows the choice.
    defs["LessonSource"] = choice(sorted(sources)[:200]) if sources else {"type": "string"}
    defs["Lesson"] = {"anyOf": variants}


def bind_lessons_without_sources(schema, analysis):
    """A lesson must cite a job, so no supplied job means no lesson."""
    rows = schema.get("properties", {}).get("lessons")
    if rows and not lesson_sources(analysis):
        rows["maxItems"] = 0


def prune(schema):
    """Drop definitions no longer reachable, so tokens are not spent on forbidden shapes."""
    defs = schema.get("$defs")
    if not defs:
        return
    reached, pending = set(), [{key: value for key, value in schema.items() if key != "$defs"}]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            name = str(node.get("$ref", "")).removeprefix("#/$defs/")
            if name in defs and name not in reached:
                reached.add(name)
                pending.append(defs[name])
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    schema["$defs"] = {key: value for key, value in defs.items() if key in reached}
