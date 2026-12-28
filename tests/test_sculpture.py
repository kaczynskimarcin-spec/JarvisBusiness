"""A sculpted body: soft limbs made by Blender, exact openings and the host's own numbers."""

import base64
import io
import json

import pytest
import trimesh
from pydantic import ValidationError

from app.design_geometry import contains, place
from app.dynamic_products import compiled
from app.product_design import SolidDesign
from app.product_engine import build_files
from app.product_sandbox import ProductSandbox
from app.product_specs import ProductSpec
from app.response_binding import bind_solid

TEXT = {
    "title": "Part",
    "description": "A part",
    "sections": [],
    "usage_instructions": "Use it",
    "provenance_notes": [],
}
BODY = {
    "limbs": [
        {"line": [[0, 0, 8, 12], [0, 0, 22, 9], [0, 0, 34, 6]]},
        {"line": [[8, 0, 20, 4], [18, 0, 30, 3]], "mirror": True},
    ],
    "marks": [{"line": [[4, -9, 22, 2]], "depth_mm": -1, "mirror": True}],
    "surface": "rough",
    "surface_mm": 0.3,
}
NODES = [
    {"id": "body", "operation": "sculpture"},
    {"id": "under", "operation": "box", "size_mm": [90, 90, 20], "center_mm": [0, 0, -10]},
    {"id": "hole", "operation": "cylinder", "size_mm": [8.4, 8.4, 20], "center_mm": [0, 0, 34]},
    {"id": "part", "operation": "difference", "inputs": ["body", "under", "hole"]},
]
FITS = [
    {"id": "up", "object": "flat desk", "kind": "stand", "size_mm": 12},
    {"id": "pen", "object": "8 mm pen", "kind": "blind_hole", "size_mm": 8},
]


def test_a_sculpture_is_one_printable_body_with_an_exact_opening():
    order = ProductSpec.model_validate(
        {
            "selection": "auto",
            "template": "declarative-product-v1",
            "requirements": {"category": "utility_3d", "deliverables": ["stl", "scad"]},
            "design_brief": {
                "goal": "Check one sculpted body",
                "customer": "Makers",
                "checks": {"fits": [{**fit, "length_mm": 8, "max_play_mm": 1} for fit in FITS]},
            },
            "design": {
                "rationale": "One sculpted body for one check",
                "solid": {"sculpture": BODY, "nodes": NODES, "output": "part"},
                "fit_locations": [{"fit": "pen", "node": "hole", "axis": "z"}],
            },
        }
    )
    bundle = build_files(TEXT, order)
    report = bundle["qa"]["files"]["openscad.stl"]
    assert bundle["qa"]["passed"], report
    assert report["checks"]["one_piece"] and report["checks"]["watertight"]
    pen = report["details"]["functional_fits"][1]
    assert pen["measured"]["diameter_mm"] == pytest.approx(8.4, abs=0.1)
    assert b'import("openscad.stl")' in base64.b64decode(bundle["files"]["design.scad"])
    # The host judges places and cuts by its own numbers, so they must match the real file.
    raw = base64.b64decode(bundle["files"]["openscad.stl"])
    mesh = trimesh.load(io.BytesIO(raw), file_type="stl", force="mesh")
    solid = order.design.solid
    low, high = place(solid.nodes)["part"]
    assert (low <= mesh.bounds[0] + 1).all() and (high >= mesh.bounds[1] - 1).all()
    sample = (mesh.triangles_center - 2 * mesh.face_normals)[::20]  # Just below the skin.
    assert contains({node.id: node for node in solid.nodes}, "part", sample).mean() > 0.9


@pytest.mark.parametrize(
    ("sculpture", "nodes", "message"),
    [
        (None, NODES, "exactly one node"),
        (BODY, [{"id": "part", "operation": "box"}], "exactly one node"),
        (BODY, [NODES[0], {**NODES[0], "id": "part"}], "exactly one node"),
        (BODY, [NODES[0], {"id": "part", "operation": "hull", "inputs": ["body"]}], "only be"),
        (BODY, [NODES[0], {"id": "part", "operation": "box"}], "must contain its sculpture"),
    ],
)
def test_a_sculpture_in_a_wrong_place_is_named_in_plain_words(sculpture, nodes, message):
    with pytest.raises(ValidationError, match=message):
        SolidDesign.model_validate({"sculpture": sculpture, "nodes": nodes, "output": "part"})


def test_an_exact_step_order_offers_no_sculpture():
    schema = SolidDesign.model_json_schema()
    defs = {**schema["$defs"], "SolidDesign": schema}
    design = {key: {} for key in ("drawing", "workflow_stages", "preferred_adapters", "concepts")}
    bind_solid(defs, design, {"category": "utility_3d", "deliverables": ["step"]})
    assert schema["properties"]["sculpture"] == {"type": "null"}
    assert "sculpture" not in json.dumps(defs["SolidNode"]["properties"]["operation"])


@pytest.mark.parametrize("exact", [False, True])
def test_a_concept_names_how_its_form_is_made_and_no_tool(exact):
    from app.agent_schemas import evidence_bound_schema
    from app.product_response import response_contract

    needs = {"category": "utility_3d", "deliverables": ["step" if exact else "stl"]}
    brief = {"goal": "A small original part", "customer": "Makers", "checks": {"fits": []}}
    text = json.dumps({"generation": {"requirements": needs, "design_brief": brief}})
    schema = evidence_bound_schema(
        response_contract("product_creator", text).model_json_schema(), text
    )
    concept = schema["$defs"]["ProductConcept"]["properties"]
    assert concept["adapters"]["maxItems"] == 0
    assert ("sculpture" in concept["construction"]["enum"]) is not exact


def test_a_sculpture_joins_closed_even_where_faces_meet_exactly():
    """Coinciding faces of the exact parts used to leave an open file."""
    nodes = [
        NODES[0],
        {"id": "room", "operation": "box", "size_mm": [90, 30, 90], "center_mm": [0, -10, 45]},
        {"id": "kept", "operation": "intersection", "inputs": ["body", "room"]},
        {"id": "foot", "operation": "box", "size_mm": [60, 60, 3], "center_mm": [0, 0, 1.5]},
        {"id": "all", "operation": "union", "inputs": ["kept", "foot"]},
        {"id": "slot", "operation": "box", "size_mm": [90, 10, 90], "center_mm": [0, 10, 48]},
        {"id": "part", "operation": "difference", "inputs": ["all", "slot"]},
    ]
    solid = SolidDesign.model_validate({"sculpture": BODY, "nodes": nodes, "output": "part"})
    with ProductSandbox() as sandbox:
        mesh = trimesh.load(io.BytesIO(compiled(solid, sandbox)), file_type="stl")
        blender = [item for item in sandbox.commands if item["tool"] == "blender"]
    assert mesh.is_watertight and mesh.body_count == 1
    assert len(blender) == 1  # The body alone; the slower way was not needed.


def test_a_reference_picture_must_name_what_was_searched():
    from app.public_research import names

    assert names("File:Crouching Cat Figurine MET DT226229.jpg", "cat figurine")
    assert names("File:Eagle bookends.jpg", "cat bookend")
    assert not names("File:Woman sitting at a desk (AM 79406-2).jpg", "wooden cat bookend")
    assert not names("File:Cathedral education.jpg", "cat figurine")
