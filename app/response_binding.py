"""Bind a role's response schema to the values the host supplied in this very request.

Every rule here mirrors a host check that runs after the paid call. The checks stay in place;
the schema only stops a strict response from choosing something the host would then reject.
"""

import copy

PLAN_KINDS = {"planning", "research", "assessment", "reconciliation"}
ANALYSIS_KINDS = {"research", "finance", "performance"}
PRODUCT_KINDS = {"creation", "quality", "marketing"}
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


def bind_response(schema, context, *, has_sources):
    defs = schema.get("$defs", {})
    coordination = context.get("coordination") or {}
    bind_research(defs, context, coordination, has_sources)
    if coordination.get("available_agents"):
        bind_tasks(defs, context, coordination)
        bind_messages(defs, coordination)
    if coordination.get("visual_review_available") is False:
        bind_unavailable_vision(defs)
    if "review_contract" in (context.get("product") or {}):
        bind_quality(schema, defs, context)
    if (context.get("learning_analysis") or {}).get("improvement_targets"):
        bind_learning(defs, context["learning_analysis"])
    prune(schema)


def bind_research(defs, context, coordination, has_sources):
    control = context.get("research_control") or {}
    output = fields(defs, "CollaborationOutput")
    kind = coordination.get("kind")
    if output and kind and (kind not in PLAN_KINDS or not control.get("collection_authorized")):
        output["research_plan"] = dict(NULL)
        return
    question = fields(defs, "EvidenceQuestion")
    if question:
        # A question names its own category; it may refer to a hypothesis only if one can exist.
        category = question["category"]
        question["category"] = next(
            (item for item in category.get("anyOf", []) if item.get("type") != "null"), category
        )
        if not has_sources:
            question["hypothesis_key"] = dict(NULL)
        if control.get("authorized_adapters"):
            question["adapter"] = choice(control["authorized_adapters"])
    hypothesis = fields(defs, "GroundedHypothesis")
    if hypothesis:
        offered = (context.get("market_intelligence") or {}).get("opportunities", [])
        hypothesis["candidate_id"] = optional({item["id"] for item in offered})


def bind_tasks(defs, context, coordination):
    output, base = fields(defs, "CollaborationOutput"), defs.get("TaskProposal")
    if not output or not base:
        return
    share(
        defs,
        "TaskProposal",
        "agent_id",
        "kind",
        "required_competencies",
        "tool_choices",
        "generation",
    )
    purpose = (context.get("brief") or {}).get("purpose")
    agents, exact = coordination["available_agents"], coordination.get("kind") in PLAN_KINDS
    if not exact:
        # Follow-up requests are rare outside planning: one compact shape for all agents.
        agents = [
            {
                "id": [item["id"] for item in agents],
                "task_kinds": {kind for item in agents for kind in item.get("task_kinds", [])},
            }
        ]
    variants = []
    for agent in agents:
        kinds = set(agent.get("task_kinds", []))
        if coordination.get("phase") in {"initial_assessment", "reconciliation"}:
            kinds &= ANALYSIS_KINDS
        if purpose in {"research", "strategy"}:
            kinds -= PRODUCT_KINDS
        if not kinds:
            continue
        variant = copy.deepcopy(base)
        task = variant["properties"]
        task["agent_id"], task["kind"] = (
            choice({agent["id"]} if exact else agent["id"]),
            choice(kinds),
        )
        limit_items(task["required_competencies"], agent.get("competencies"))
        tools = agent.get("selectable_tools")
        task["tool_choices"] = (
            {"anyOf": [{"type": "array", "maxItems": 6, "items": choice(tools)}, NULL]}
            if tools
            else dict(NULL)
        )
        if "creation" not in kinds or coordination.get("kind") != "planning":
            # Only the planner attaches a product recipe; others may still ask for a task.
            task["generation"] = dict(NULL)
        variants.append(variant)
    if coordination.get("kind") == "planning" and fields(defs, "ProductSpec"):
        # The planner sets the brief and its acceptance criteria; the Creator designs.
        defs["ProductSpec"]["properties"]["design"] = dict(NULL)
    room = min(12, max(0, coordination.get("remaining_steps", 12)))
    if coordination.get("remaining_depth", 1) <= 0:
        room = 0
    if variants and room:
        defs["TaskProposal"] = {"anyOf": variants}
        output["tasks"]["maxItems"] = room
    else:
        # Keep a valid item type; an empty list is the only accepted answer.
        output["tasks"].update(maxItems=0, items={"type": "string"})


def bind_messages(defs, coordination):
    message = fields(defs, "MessageProposal")
    if not message:
        return
    names = sorted(item["id"] for item in coordination["available_agents"])
    message["recipient"] = {"type": "string", "enum": [*names, "owner"]}
    message["reply_to"] = optional({item["id"] for item in coordination.get("messages") or []})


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
