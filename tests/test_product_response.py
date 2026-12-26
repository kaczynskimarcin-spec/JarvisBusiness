import json

import httpx2
import pytest
from pydantic import ValidationError
from test_execution_path_contracts import response

from app.mock_agents import execute
from app.openai_provider import OpenAIProvider
from app.product_engine import resolve_design
from app.product_response import DesignProductOutput, bind_response, response_contract
from app.product_specs import ProductSpec
from app.quality_gate import quality_passed, record_product_review, review_contract


def test_sdk_design_only_response_restores_owner_envelope_and_rejects_scope_fields():
    owner = ProductSpec.model_validate(
        {
            "selection": "auto",
            "requirements": {
                "category": "utility_3d",
                "deliverables": ["stl", "glb", "png"],
                "render": True,
            },
            "design_brief": {
                "goal": "Original bounded utility solid",
                "customer": "Integration tester",
                "constraints": ["Keep frozen requirements"],
            },
        }
    )
    text = json.dumps({"generation": owner.model_dump(mode="json")})
    value = execute({"role": "product_creator"}, "{}")["result"]
    value["generation"] = {
        "design": {
            "rationale": "A simple original bounded solid",
            "solid": {
                "nodes": [{"id": "box", "operation": "box", "size_mm": [40, 30, 12]}],
                "output": "box",
            },
        }
    }
    calls = []

    def handle(request):
        calls.append(json.loads(request.content))
        return httpx2.Response(200, json=response(value))

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        outcome = OpenAIProvider(api_key="offline", authorized=True, http_client=client).execute(
            {
                "role": "product_creator",
                "instructions": "Use design-only response binding v1",
                "route": {"model": "gpt-6-luna", "max_output_tokens": 8192},
            },
            text,
            "design-binding",
        )
    assert outcome["status"] == "succeeded"
    schema = calls[0]["text"]["format"]["schema"]
    proposal = schema["$defs"]["DesignProposal"]
    assert set(proposal["properties"]) == {"design"} and not proposal["additionalProperties"]
    restored = ProductSpec.model_validate(outcome["result"]["generation"])
    assert (
        restored.requirements == owner.requirements and restored.design_brief == owner.design_brief
    )
    assert resolve_design(owner, restored).design == restored.design
    assert response_contract("product_creator", text) is DesignProductOutput
    for field in ("requirements", "design_brief", "formats", "selection"):
        bad = {**value, "generation": {**value["generation"], field: "tampered"}}
        with pytest.raises(ValidationError):
            bind_response(DesignProductOutput.model_validate(bad), text)


def quality_fixture(criteria=None):
    product = {
        "design_brief": {
            "goal": "Support a compact workshop tool upright",
            "customer": "Workshop user",
            "criteria": criteria or [],
        },
        "design": {"rationale": "Broad base with an original supporting hollow solid"},
    }
    result = {
        "verdict": "pass",
        "issues": [],
        "file_checks": {
            "passed": True,
            "files": {
                "part.stl": {
                    "passed": True,
                    "sha256": "host-hash",
                    "details": {"dimensions_mm": [40, 30, 12]},
                }
            },
        },
    }
    contract = review_contract(product, result["file_checks"]["files"])
    result["requirement_reviews"] = [
        {
            "criterion_id": row["id"],
            "verdict": "pass",
            "explanation": "Inference from actual geometry; physical use remains untested",
            "correction": "",
            "evidence_refs": ["design:rationale", "file:part.stl"],
        }
        for row in contract["criteria"]
    ]
    return product, result


def test_files_alone_do_not_establish_product_suitability():
    product, result = quality_fixture()
    result["requirement_reviews"] = []
    record_product_review(result, product)
    assert not quality_passed(result)
    assert result["product_review"]["evidence_required"]


def test_historical_design_json_is_compared_semantically_with_new_optional_fields():
    from app.design_validation import validate_dynamic_file

    legacy = {
        "rationale": "Original bounded support from an older trusted generator",
        "solid": {"nodes": [{"id": "support", "operation": "box"}], "output": "support"},
    }
    spec = ProductSpec.model_validate(
        {
            "requirements": {"category": "utility_3d", "deliverables": ["stl"]},
            "design_brief": {
                "goal": "Preserve the original utility support",
                "customer": "Workshop user",
            },
            "design": legacy,
        }
    )
    assert validate_dynamic_file("design.json", json.dumps(legacy).encode(), spec.model_dump())[
        "passed"
    ]
    legacy["solid"]["output"] = "fabricated"
    assert not validate_dynamic_file("design.json", json.dumps(legacy).encode(), spec.model_dump())[
        "passed"
    ]


def test_purpose_and_functional_assessment_distinguish_inference_from_vision():
    product, result = quality_fixture()
    record_product_review(result, product)
    assert quality_passed(result)
    checks = {row["id"]: row for row in result["product_review"]["criteria"]}
    assert checks["purpose"]["evidence_status"] == "agent_inference"
    assert checks["aesthetics"]["verdict"] == "unverifiable"


@pytest.mark.parametrize("mode", ["missing", "fabricated", "duplicate", "defect"])
def test_quality_requires_independent_evidence_and_actionable_defects(mode):
    product, result = quality_fixture()
    row = result["requirement_reviews"][0]
    if mode == "missing":
        row["evidence_refs"] = []
    elif mode == "fabricated":
        row["evidence_refs"] = ["file:invented.stl", "design:rationale"]
    elif mode == "duplicate":
        result["requirement_reviews"].append(dict(row))
    else:
        row["verdict"] = "fail"
        row["correction"] = "Widen base; compare actual dimensions after rebuilding"
    record_product_review(result, product)
    assert not quality_passed(result)
    assert result["product_review"]["evidence_required"] is (mode != "defect")


def test_required_physical_tests_cannot_be_waived_by_an_agent():
    product, result = quality_fixture(
        [
            {
                "id": "load_test",
                "dimension": "functionality",
                "requirement": "Support a 2 kg load",
                "verification": "physical",
                "required": True,
            }
        ]
    )
    record_product_review(result, product)
    assert not quality_passed(result)
    assert result["product_review"]["criteria"][0]["verdict"] == "unverifiable"


@pytest.mark.parametrize("mode", ["missing_evidence", "unchanged", "different_technology"])
def test_revision_controller_stops_unproductive_loops_but_allows_new_technology(monkeypatch, mode):
    import uuid
    from types import SimpleNamespace

    from app import collaboration

    parent_id, child_id = uuid.uuid4(), uuid.uuid4()
    creator = SimpleNamespace(kind="creation", specification={})
    quality = SimpleNamespace(revision=0)
    workflow = SimpleNamespace(brief={}, max_steps=10)
    design = {"solid": {"nodes": [{"operation": "box"}]}}
    parent = SimpleNamespace(
        job_id=None, manifest={"generation": {"design": design, "formats": ["openscad"]}}
    )
    child = SimpleNamespace(
        job_id=None,
        manifest={
            "generation": {
                "design": design,
                "formats": ["cadquery" if mode == "different_technology" else "openscad"],
            },
            "lineage": {"parent_artifact_id": str(parent_id)},
        },
    )
    session = SimpleNamespace(get=lambda cls, key: {parent_id: parent, child_id: child}[key])
    reasons = []
    monkeypatch.setattr(collaboration, "dependencies", lambda *args: [(None, creator)])
    monkeypatch.setattr(
        collaboration,
        "task_result",
        lambda session, task: (
            {"artifact_id": str(child_id)}
            if task is creator
            else {"product_review": {"evidence_required": mode == "missing_evidence"}}
        ),
    )
    monkeypatch.setattr(collaboration, "tasks_for", lambda *args: [creator, quality])
    monkeypatch.setattr(
        collaboration, "escalate", lambda session, workflow, reason: reasons.append(reason)
    )

    def create(*args, **kwargs):
        raise ValueError("revision_admitted")

    monkeypatch.setattr(collaboration, "create_internal", create)
    if mode == "different_technology":
        with pytest.raises(ValueError, match="revision_admitted"):
            collaboration.revise_product(session, workflow, quality)
        assert not reasons
    else:
        collaboration.revise_product(session, workflow, quality)
        assert reasons == [
            "product_evidence_required"
            if mode == "missing_evidence"
            else "product_revision_no_progress"
        ]


def test_concept_selection_requires_distinct_alternatives_and_a_real_technology(monkeypatch):
    from app.product_design import ProductDesign

    raw = {
        "rationale": "Compare stability and material use before building a selected prototype",
        "solid": {
            "nodes": [{"id": "base", "operation": "cone", "size_mm": [30, 20, 12]}],
            "output": "base",
        },
        "concepts": [
            {
                "id": key,
                "approach": "Tapered original utility support",
                "adapters": ["cadquery"],
                "tradeoff": "Stability versus material use",
                "test": "Check measured volume and dimensions",
            }
            for key in ["taper", "shell"]
        ],
        "selected_concept": "taper",
    }
    design = ProductDesign.model_validate(raw)
    with pytest.raises(ValidationError):
        ProductDesign.model_validate({**raw, "selected_concept": "missing"})
    with pytest.raises(ValidationError):
        ProductDesign.model_validate({**raw, "concepts": [raw["concepts"][0]] * 2})
    owner = ProductSpec.model_validate(
        {
            "requirements": {"category": "utility_3d", "deliverables": ["stl"]},
            "design_brief": {
                "goal": "Build the bounded original support",
                "customer": "Workshop user",
            },
        }
    )
    monkeypatch.setattr(
        "app.product_engine.capabilities", lambda: {"cadquery": {"available": False}}
    )
    from app.errors import DomainError

    with pytest.raises(DomainError, match="product_concept_technology_unavailable"):
        resolve_design(owner, owner.model_copy(update={"design": design}))
