"""Planning and execution over registered, free, host-owned production adapters."""

import base64
import hashlib
import itertools
import json
import time
from pathlib import Path

from app.capabilities import fingerprint, load_config
from app.errors import DomainError
from app.product_adapters import ADAPTERS
from app.product_sandbox import BUNDLE_LIMIT, FILE_LIMIT, ProductSandbox
from app.product_specs import ProductSpec
from app.product_validation import validate_bundle
from app.solid_shapes import RICH

ENGINE_VERSION = "product-engine-v1"
DEFAULT_DELIVERABLE = {
    "utility_3d": "stl",
    "template": "xlsx",
    "document": "pdf",
    "graphic": "svg",
    "automation": "n8n",
}


def engine_fingerprint():
    directory = Path(__file__).parent
    names = (
        "product_engine.py",
        "product_adapters.py",
        "product_recipes.py",
        "native_products.py",
        "product_specs.py",
        "product_sandbox.py",
        "product_validation.py",
        "product_glb.py",
        "product_storage.py",
        "product_design.py",
        "dynamic_products.py",
        "native_design.py",
        "design_validation.py",
        "design_geometry.py",
        "solid_shapes.py",
    )
    catalog = load_config("capabilities.json")
    return fingerprint(
        {
            "version": ENGINE_VERSION,
            "policy": catalog["production"],
            "formats": catalog["tools"]["product.build"]["formats"],
            "adapters": [a.describe() for a in ADAPTERS.values()],
            "sources": {
                name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in names
            },
        }
    )


def capabilities():
    allowed = load_config("capabilities.json")["tools"]["product.build"]["formats"]
    result = {}
    for name, adapter in ADAPTERS.items():
        probe = adapter.probe()
        result[name] = {
            **probe,
            "enabled": name in allowed,
            "available": probe["available"] and name in allowed,
            "adapter": adapter.describe(),
            "reason": probe["reason"] if name in allowed else "adapter_disabled_by_policy",
        }
    return result


def production_options():
    return [
        {
            "id": name,
            "available": info["available"],
            "missing": info["missing"],
            "deliverables": info["adapter"]["deliverables"],
            "editable": info["adapter"]["editable"],
            "declarative_design": info["adapter"]["declarative_design"],
            "design_outputs": info["adapter"]["design_outputs"],
            "limitations": "Bounded data compiler; no arbitrary code or remote tool execution",
        }
        for name, info in capabilities().items()
    ]


def plan_production(spec):
    spec = ProductSpec.model_validate(spec)
    available = capabilities()
    policy = load_config("capabilities.json")["production"]
    needed = set(spec.requirements.deliverables) if spec.requirements else set()
    if spec.requirements:
        category = spec.requirements.category
        if not needed:
            needed.add(DEFAULT_DELIVERABLE[category])
        if spec.requirements.render:
            needed.add("png")
    else:
        category = "bundle"

    def covers(names):
        adapters = [ADAPTERS[name] for name in names]
        outputs = set().union(*(set(a.deliverables) for a in adapters))
        if spec.design_brief:
            outputs |= {
                filename.rsplit(".", 1)[-1]
                for name in names
                for filename in ADAPTERS[name].design_outputs
            }
            if (
                spec.requirements
                and spec.requirements.render
                and category == "utility_3d"
                and not {"blender", "photos"} & set(names)
            ):
                return False
        return needed <= outputs and (
            not spec.requirements
            or not spec.requirements.editable
            or any(a.editable for a in adapters)
        )

    if spec.selection == "auto":
        candidates = sorted(
            name
            for name, info in available.items()
            if info["available"] and design_supports(spec, name)
        )
        selected_concept = (
            next(
                (item for item in spec.design.concepts if item.id == spec.design.selected_concept),
                None,
            )
            if spec.design
            else None
        )
        preferred = (spec.design.preferred_adapters if spec.design else []) or (
            (selected_concept and selected_concept.adapters) or spec.requirements.preferred_adapters
        )
        order = policy["priorities"][category]
        ranked = []
        for count in range(1, min(len(candidates), spec.requirements.max_adapters) + 1):
            for names in itertools.combinations(candidates, count):
                if covers(names):
                    priority = sum(
                        (preferred.index(name) if name in preferred else len(preferred) + 1) * 100
                        + (order.index(name) if name in order else 50)
                        for name in names
                    )
                    ranked.append((count, priority, names))
        if not ranked:
            raise DomainError("product_requirements_unavailable", 422)
        selected = list(min(ranked)[2])
    else:
        selected = list(spec.formats)
        if any(
            name not in available
            or not available[name]["available"]
            or not design_supports(spec, name)
            for name in selected
        ):
            raise DomainError("product_tool_unavailable", 422)
        if not covers(selected):
            raise DomainError("product_deliverables_not_covered", 422)
    resolved = spec.model_copy(update={"formats": selected, "selection": "explicit"})
    plan = {
        "engine_version": ENGINE_VERSION,
        "engine_hash": engine_fingerprint(),
        "requested": spec.model_dump(mode="json"),
        "resolved": resolved.model_dump(mode="json"),
        "selection": {
            "mode": spec.selection,
            "policy_version": policy["version"],
            "required_deliverables": sorted(needed),
            "adapters": selected,
            "reason": "available dependencies, required outputs, preferences, smallest adapter set",
        },
        "dependencies": {name: available[name] for name in selected},
    }
    return {**plan, "id": fingerprint(plan)}


SOLID_FILES = {"stl", "glb", "step", "blend", "scad"}


def check_ordered_functions(spec):
    """A printed part without a measurable function once passed every check and held nothing."""
    needs = spec.requirements
    solid = needs and (needs.category == "utility_3d" or SOLID_FILES & set(needs.deliverables))
    if solid and spec.design_brief and not spec.design_brief.checks.fits:
        raise DomainError("product_functions_required", 422)
    checks = spec.design_brief.checks if spec.design_brief else None
    if solid and checks and checks.max_extents_mm:
        for fit in checks.fits:
            # An opening needs at least the two thinnest printable walls around it.
            walls = 2.4 if fit.kind in {"through_hole", "blind_hole", "slot"} else 0
            if fit.size_mm + walls > max(checks.max_extents_mm):
                raise DomainError("product_order_contradictory", 422)


def check_proposed_product(spec, *, visual_review):
    """Reject a model's product brief that no available tool or check could ever satisfy."""
    brief = spec.design_brief
    if not brief:
        plan_production(spec)
        return
    if any(
        item.required
        and (
            item.verification == "physical" or (item.verification == "visual" and not visual_review)
        )
        for item in brief.criteria
    ) or (brief.checks.visual_criteria and not visual_review):
        raise DomainError("product_criterion_unverifiable", 422)
    available = capabilities()
    names = [
        name
        for name, info in available.items()
        if info["available"]
        and ADAPTERS[name].design_builder
        and (not brief.allowed_adapters or name in brief.allowed_adapters)
        and (spec.selection == "auto" or name in spec.formats)
    ]
    needed = set(spec.requirements.deliverables) or {
        DEFAULT_DELIVERABLE[spec.requirements.category]
    }
    if spec.requirements.render:
        needed.add("png")
    outputs = {
        filename.rsplit(".", 1)[-1] for name in names for filename in ADAPTERS[name].design_outputs
    }
    if not needed <= outputs:
        raise DomainError("product_requirements_unavailable", 422)


def design_supports(spec, name):
    if not spec.design_brief:
        return name != "photos"
    allowed = spec.design_brief.allowed_adapters
    if allowed and name not in allowed:
        return False
    if spec.design is None:
        return False
    adapter = ADAPTERS[name]
    if name == "cadquery" and spec.design.solid:
        if any(node.operation in RICH for node in spec.design.solid.nodes):
            return False
    return bool(
        adapter.design_builder
        and (not adapter.design_component or getattr(spec.design, adapter.design_component, None))
    )


def resolve_design(envelope, proposal):
    """The model may change implementation, never the owner's goal or acceptance tests."""
    owner = ProductSpec.model_validate(envelope)
    candidate = ProductSpec.model_validate(proposal) if proposal else None
    if not owner.design_brief:
        return owner
    if candidate is None or candidate.design is None:
        raise DomainError("dynamic_design_required", 422)
    if candidate.design_brief != owner.design_brief or candidate.requirements != owner.requirements:
        raise DomainError("product_design_scope_changed", 403)
    selected = next(
        (
            item
            for item in candidate.design.concepts
            if item.id == candidate.design.selected_concept
        ),
        None,
    )
    if selected:
        available = capabilities()
        for name in selected.adapters:
            if (
                name not in available
                or not available[name]["available"]
                or not design_supports(candidate, name)
            ):
                raise DomainError("product_concept_technology_unavailable", 422)
    return owner.model_copy(update={"design": candidate.design})


def validate_plan(plan):
    if plan["engine_version"] != ENGINE_VERSION or plan["engine_hash"] != engine_fingerprint():
        raise DomainError("product_engine_changed", 403)
    if plan["id"] != fingerprint({key: value for key, value in plan.items() if key != "id"}):
        raise DomainError("product_plan_changed", 403)
    spec = ProductSpec.model_validate(plan["resolved"])
    available = capabilities()
    for name in spec.formats:
        if not available[name]["available"] or available[name] != plan["dependencies"][name]:
            raise DomainError("product_dependency_changed", 403)
    return spec


def receipt_integrity(files, spec, receipt, *, plan=None):
    if not receipt or not plan or receipt.get("engine_version") != ENGINE_VERSION:
        return False
    expected = receipt.get("files", {})
    return (
        set(expected) == set(files)
        and plan.get("id")
        == fingerprint({key: value for key, value in plan.items() if key != "id"})
        and receipt.get("plan_id") == plan.get("id")
        and receipt.get("engine_hash") == plan.get("engine_hash")
        and plan.get("resolved") == spec
        and [row["adapter"] for row in receipt.get("adapters", [])] == spec["formats"]
        and all(
            expected[name] == {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
            for name, data in files.items()
        )
    )


def build_files(product, spec, *, plan=None):
    plan = plan or plan_production(spec)
    spec = validate_plan(plan)
    files, measurements, shared = {}, [], {}
    for name in spec.formats:
        adapter = ADAPTERS[name]
        started = time.monotonic()
        try:
            with ProductSandbox(shared) as sandbox:
                if spec.design_brief:
                    produced = adapter.design_builder(product, spec, sandbox)
                else:
                    produced = adapter.builder(product, spec, sandbox)
                commands = list(sandbox.commands)
            expected = set(adapter.design_outputs) if spec.design_brief else set(adapter.outputs)
            if set(produced) != expected:
                raise DomainError("product_adapter_output_mismatch", 422)
            for filename, content in produced.items():
                if (
                    not isinstance(content, bytes)
                    or not content
                    or len(content) > FILE_LIMIT
                    or Path(filename).name != filename
                    or (filename in files and files[filename] != content)
                ):
                    raise DomainError("invalid_product_output", 422)
                files[filename] = content
            if sum(map(len, files.values())) > BUNDLE_LIMIT:
                raise DomainError("product_bundle_size_exceeded", 422)
        except DomainError:
            raise
        except Exception:
            raise DomainError("product_adapter_failed_" + name, 422) from None
        measurements.append(
            {
                "adapter": name,
                "version": adapter.version,
                "seconds": round(time.monotonic() - started, 3),
                "commands": commands,
            }
        )
    qa = validate_bundle(files, spec.model_dump(mode="json"))
    receipt = {
        "engine_version": ENGINE_VERSION,
        "engine_hash": plan["engine_hash"],
        "plan_id": plan["id"],
        "adapters": measurements,
        "files": {
            name: {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
            for name, data in files.items()
        },
        "validation": "technical_only",
        "external_calls": False,
    }
    return {
        "files": {name: base64.b64encode(data).decode() for name, data in files.items()},
        "qa": qa,
        "spec": spec.model_dump(mode="json"),
        "plan": plan,
        "receipt": receipt,
        "tools": plan["dependencies"],
        "recipe_version": "declarative-v1" if spec.design_brief else "1",
    }


def prepare_product(outcome, snapshot, text):
    from app.product_response import reviews_order

    if (
        outcome["status"] != "succeeded"
        or snapshot["role"] != "product_creator"
        or snapshot.get("evaluation")
        or reviews_order(snapshot["role"], text)
    ):
        return outcome
    if (
        "product.build" not in snapshot["allowed_tools"]
        or "tools:invoke" not in snapshot["permissions"]
    ):
        raise DomainError("product_tool_forbidden", 403)
    context = json.loads(text)
    plan = snapshot.get("production_plan")
    requested = (
        context.get("generation")
        or context.get("brief", {}).get("generation")
        or outcome["result"].get("generation")
    )
    owned = context.get("generation") or context.get("brief", {}).get("generation")
    if requested and not owned:
        check_proposed_product(
            ProductSpec.model_validate(requested),
            visual_review=context.get("coordination", {}).get("visual_review_available", True),
        )
    if requested or plan:
        if requested and ProductSpec.model_validate(requested).design_brief:
            requested = resolve_design(requested, outcome["result"].get("generation"))
        plan = plan or plan_production(requested)
        spec = validate_plan(plan)
        outcome["result"]["generation"] = spec.model_dump(mode="json")
        outcome["result"]["usage_instructions"] += (
            "\nGenerated by trusted local adapters. STL units: mm. "
            "Sources are included for reproduction; only execute after review. "
            "Excel formulas require Excel/LibreOffice recalculation. n8n stays inactive. "
            "Physical fit, visual quality and business value remain unverified. "
            "No publication authorized."
        )
        outcome["product_bundle"] = build_files(outcome["result"], spec, plan=plan)
    return outcome
