"""A design-only model response inside a host-owned immutable product envelope."""

import json

from pydantic import Field

from app.agent_schemas import StrictModel
from app.product_design import ProductDesign
from app.product_specs import ProductSpec
from app.role_contracts import ProductOutput, output_contract

POLICY = (
    "\nProduct response binding v1: for this dynamic product the response schema's "
    "generation object contains ONLY design. Return generation={design: <bounded design>}. "
    "In a revision return only what changes and name in keep_forms what stays. "
    "Do not repeat or modify requirements, design_brief, acceptance checks, formats or "
    "other envelope fields in the response. The host restores these immutable fields "
    "from the authorized input before production. Existing safety and tool limits apply."
)


QUESTIONS_POLICY = (
    "\nOrder review v1: this step comes before any design. Return only questions: at most three "
    "that would change the geometry or make the order impossible, contradictory or unmeasurable. "
    "Each needs your own concrete proposal with numbers. Return an empty list when the order is "
    "clear. Do not design, and do not ask about demand, prices or publication."
)


class OrderQuestion(StrictModel):
    question: str = Field(min_length=10, max_length=300)
    proposal: str = Field(min_length=5, max_length=300)


class OrderQuestions(StrictModel):
    questions: list[OrderQuestion] = Field(default_factory=list, max_length=3)


class DesignProposal(StrictModel):
    design: ProductDesign
    # A revision: named limbs, marks and features of the previous sculpture that stay as they are.
    keep_forms: list[str] = Field(default_factory=list, max_length=56)


FORMS = ("limbs", "marks", "features")


def previous_solid(context):
    design = (context.get("previous_product") or {}).get("design") or {}
    return design.get("solid") if isinstance(design, dict) else None


def completed(answer, text):
    """A revision names only its changes; the host puts the untouched rest of the part back."""
    try:
        data, before = json.loads(answer), previous_solid(json.loads(text))
        solid = data["generation"]["design"]["solid"]
        if not before or not solid:
            return answer
        old = {node["id"]: node for node in before["nodes"]}
        nodes = {node["id"]: node for node in solid["nodes"]}
        ordered, waiting = [], set()

        def add(key):
            """Parts before what uses them; a part that was not returned is the previous one."""
            node = nodes.get(key) or old.get(key)
            if not node or key in waiting:
                return
            waiting.add(key)
            attached = (node.get("attach") or {}).get("to")
            for other in [*node["inputs"], *([attached] if attached else [])]:
                add(other)
            ordered.append({k: v for k, v in node.items() if k != "real_range"})

        places = [item["node"] for item in data["generation"]["design"]["fit_locations"]]
        for key in [*nodes, *filter(None, places), solid["output"]]:
            add(key)
        solid["nodes"] = ordered
        shape, earlier = solid.get("sculpture"), before.get("sculpture")
        if earlier and any(node["operation"] == "sculpture" for node in ordered):
            keep = set(data["generation"].get("keep_forms") or [])
            if not shape:
                solid["sculpture"] = earlier
            else:
                for part in FORMS:
                    new = {item["name"] for item in shape[part]}
                    kept = [x for x in earlier.get(part, []) if x["name"] in keep - new]
                    shape[part] = kept + shape[part]
                shape["limbs"] = shape["limbs"] or earlier["limbs"]
        return json.dumps(data)
    except (AttributeError, KeyError, TypeError, ValueError):
        return answer  # The contract check that follows names what is wrong.


class DesignProductOutput(ProductOutput):
    generation: DesignProposal


def envelope(text):
    context = json.loads(text)
    raw = context.get("generation") or context.get("brief", {}).get("generation")
    spec = ProductSpec.model_validate(raw) if raw else None
    return spec if spec and spec.design_brief else None


def reviews_order(role, text):
    """The Creator's one question round makes no product."""
    if role != "product_creator":
        return False
    coordination = json.loads(text).get("coordination") or {}
    return coordination.get("step") == "review_order"


def response_contract(role, text):
    if reviews_order(role, text):
        return OrderQuestions
    if role == "product_creator" and envelope(text) is not None:
        return DesignProductOutput
    return output_contract(role)


def bind_response(output, text):
    if isinstance(output, DesignProductOutput):
        result = output.model_dump(mode="json")
        owner = envelope(text)
        result["generation"] = {
            **owner.model_dump(mode="json"),
            "design": result["generation"]["design"],
        }
        return ProductOutput.model_validate(result).model_dump(mode="json")
    return output.model_dump(mode="json")
