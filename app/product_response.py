"""A design-only model response inside a host-owned immutable product envelope."""

import json

from app.agent_schemas import StrictModel
from app.product_design import ProductDesign
from app.product_specs import ProductSpec
from app.role_contracts import ProductOutput, output_contract

POLICY = (
    "\nProduct response binding v1: for this dynamic product the response schema's "
    "generation object contains ONLY design. Return generation={design: <bounded design>}. "
    "Do not repeat or modify requirements, design_brief, acceptance checks, formats or "
    "other envelope fields in the response. The host restores these immutable fields "
    "from the authorized input before production. Existing safety and tool limits apply."
)


class DesignProposal(StrictModel):
    design: ProductDesign


class DesignProductOutput(ProductOutput):
    generation: DesignProposal


def envelope(text):
    context = json.loads(text)
    raw = context.get("generation") or context.get("brief", {}).get("generation")
    spec = ProductSpec.model_validate(raw) if raw else None
    return spec if spec and spec.design_brief else None


def response_contract(role, text):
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
