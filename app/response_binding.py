"""Bind a role's response schema to the values the host supplied in this very request.

Every rule here mirrors a host check that runs after the paid call. The checks stay in place;
the schema only stops a strict response from choosing something the host would then reject.
"""

from app.solid_shapes import RICH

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


def bind_response(schema, context):
    defs = schema.get("$defs", {})
    coordination = context.get("coordination") or {}
    bind_step(schema, defs, coordination)
    if coordination.get("visual_review_available") is False:
        bind_unavailable_vision(defs)
    bind_fit_locations(defs, context.get("generation") or {})
    bind_kept(defs, context)
    if "review_contract" in (context.get("product") or {}):
        bind_quality(schema, defs, context)
    if (context.get("learning_analysis") or {}).get("lesson_recipients"):
        bind_learning(defs, context["learning_analysis"])
    prune(schema)


def bind_step(schema, defs, coordination):
    """Each process step may fill only its own fields; the rest stays empty and costs nothing."""
    output, step = schema.get("properties", {}), coordination.get("step")
    if "selected_niche" in output:
        names = {item["niche"] for item in coordination.get("candidates", [])}
        output["selected_niche"] = optional(names if step == "compare_candidates" else ())
        finding = fields(defs, "Finding")
        compared = step == "compare_candidates" and names
        finding["purchase"] = {"$ref": "#/$defs/PurchaseCase"} if compared else dict(NULL)
        if compared:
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
    fields(defs, "DesignBrief")["allowed_adapters"]["maxItems"] = 0  # The host picks the tools.
    needs["preferred_adapters"]["maxItems"] = 0
    production = coordination.get("production") or {}
    if production.get("deliverables"):
        known = set(needs["deliverables"]["items"]["enum"])
        needs["deliverables"]["items"] = choice(known & set(production["deliverables"]))
        needs["category"] = choice(production["categories"])


def bind_fit_locations(defs, order):
    """The Creator names one place for every ordered function, and only for those."""
    if node := fields(defs, "SolidNode"):
        node.pop("position_mm", None)  # Calculated by the host from attach or center_mm.
        required = defs["SolidNode"].get("required", [])
        defs["SolidNode"]["required"] = [key for key in required if key != "position_mm"]
    design, place = fields(defs, "ProductDesign"), fields(defs, "FitLocation")
    if not design or not place:
        return
    bind_solid(defs, design, order.get("requirements") or {})
    checks = (order.get("design_brief") or {}).get("checks") or {}
    wanted = {item["id"] for item in checks.get("fits") or [] if item["kind"] != "stand"}
    design["fit_locations"].update(minItems=len(wanted), maxItems=len(wanted))
    if wanted:
        place["fit"] = choice(wanted)


def bind_kept(defs, context):
    """A revision may leave out what stays; the host takes it from the previous version."""
    from app.product_response import FORMS, previous_solid

    if not (proposal := fields(defs, "DesignProposal")):
        return
    before = previous_solid(context)
    shape = (before or {}).get("sculpture") or {}
    names = {item.get("name") for part in FORMS for item in shape.get(part, [])} - {None, ""}
    limit_items(proposal["keep_forms"], names)
    if before and (solid := fields(defs, "SolidDesign")):
        solid["nodes"].pop("minItems", None)
        if body := fields(defs, "Sculpture"):
            body["limbs"].pop("minItems", None)


def bind_solid(defs, design, needs):
    """A part is ordered: an answer without a body once cost a call and made nothing."""
    if needs.get("category") != "utility_3d":
        return
    design["solid"] = {"$ref": "#/$defs/SolidDesign"}
    design["sheet"] = dict(NULL)
    design["drawing"]["maxItems"] = design["workflow_stages"]["maxItems"] = 0
    design["preferred_adapters"]["maxItems"] = 0
    design["concepts"]["maxItems"] = 2
    exact = "step" in (needs.get("deliverables") or [])
    if concept := fields(defs, "ProductConcept"):
        # The host picks the tool; a concept is about the form and how it is built.
        concept["adapters"]["maxItems"] = 0
        ways = {"plain_bodies"} if exact else {"plain_bodies", "curved_bodies", "sculpture"}
        concept["construction"] = choice(ways)
    if exact:  # The exact exchange format has no compiler for the richer bodies.
        node = fields(defs, "SolidNode")
        node["operation"] = choice(set(node["operation"]["enum"]) - RICH)
        node["shape"] = dict(NULL)
        fields(defs, "SolidDesign")["sculpture"] = dict(NULL)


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
    found.update(
        item["job_id"] for item in analysis.get("production", {}).get("recent_versions", [])
    )
    for report in analysis.get("campaign_reviews", []):
        found.update(item["id"] for item in report.get("source_jobs", []))
    return found


def bind_learning(defs, analysis):
    lesson, sources = fields(defs, "Lesson"), lesson_sources(analysis)
    if not lesson:
        return
    limit_items(lesson["target_agents"], set(analysis["lesson_recipients"]))
    if sources:
        # Providers bound the total enum size; a shorter list only narrows the choice.
        lesson["source_job_ids"]["items"] = choice(sorted(sources)[:200])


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
