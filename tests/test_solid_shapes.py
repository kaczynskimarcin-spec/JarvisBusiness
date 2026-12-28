"""Richer bodies: the host's numbers must agree with the file OpenSCAD really makes."""

import io

import numpy as np
import pytest
import trimesh
from PIL import Image
from pydantic import ValidationError

from app.design_geometry import contains, place
from app.product_design import AcceptanceChecks, SolidDesign
from app.product_engine import build_files, plan_production
from app.product_specs import ProductSpec

STAR = [[20, 0], [6, 6], [0, 20], [-6, 6], [-20, 0], [-6, -6], [0, -20], [6, -6]]
TEXT = {
    "title": "Part",
    "description": "A part",
    "sections": [],
    "usage_instructions": "Use it",
    "provenance_notes": [],
}


def body(operation, size=(20, 14, 10), inputs=(), key="part", center=None, **shape):
    return {
        "id": key,
        "operation": operation,
        "size_mm": list(size),
        "inputs": list(inputs),
        "center_mm": center,
        "shape": shape or None,
    }


DOT = body("sphere", (6, 6, 6), key="dot", center=[12, 0, 3])
BAR = body("box", (4, 4, 8), key="bar", center=[-6, 2, 4])
CASES = {
    "rounded": [body("rounded_box", center=[3, 0, 5], radius_mm=3)],
    "egg": [body("ellipsoid", center=[0, 4, 5])],
    "twist": [body("extrude", (1, 1, 30), outline=STAR, smooth=True, twist_deg=60, top_scale=0.7)],
    "flat": [body("extrude", (1, 1, 5), center=[0, 0, 0], outline=STAR)],
    "turned": [body("revolve", outline=[[9, 0], [4, 8], [4, 14], [7, 20]], smooth=True)],
    "cup": [body("revolve", outline=[[0, 0], [9, 0], [12, 20], [10, 20], [7, 2], [0, 2]])],
    "skin": [DOT, BAR, body("hull", inputs=["dot", "bar"])],
    "ring": [DOT, body("ring", inputs=["dot"], count=6)],
    "row": [BAR, body("row", inputs=["bar"], count=3, step_mm=[3, 0, 5])],
}


def spec(nodes, output="part", fits=(), deliverables=("stl", "scad"), **needs):
    return ProductSpec.model_validate(
        {
            "selection": "auto",
            "template": "declarative-product-v1",
            "requirements": {
                "category": "utility_3d",
                "deliverables": list(deliverables),
                **needs,
            },
            "design_brief": {
                "goal": "Check one richer body",
                "customer": "Makers",
                "checks": {"fits": list(fits)},
            },
            "design": {
                "rationale": "One body for one check",
                "solid": {"nodes": nodes, "output": output},
            },
        }
    )


@pytest.mark.parametrize("case", CASES)
def test_host_numbers_match_the_real_file(case):
    import base64

    order = spec(CASES[case])
    bundle = build_files(TEXT, order)
    report = bundle["qa"]["files"]["openscad.stl"]
    assert report["checks"]["watertight"] and report["checks"]["parse"], report
    raw = base64.b64decode(bundle["files"]["openscad.stl"])
    mesh = trimesh.load(io.BytesIO(raw), file_type="stl", force="mesh")
    solid = order.design.solid
    low, high = place(solid.nodes)["part"]
    # A stated box may be wider than a twisted body, but it never cuts the real one.
    assert (low <= mesh.bounds[0] + 0.1).all() and (high >= mesh.bounds[1] - 0.1).all()
    steps = (np.arange(40) + 0.5) / 40
    grid = np.stack(np.meshgrid(steps, steps, steps), axis=-1).reshape(-1, 3)
    inside = contains({node.id: node for node in solid.nodes}, "part", low + grid * (high - low))
    volume = inside.mean() * float(np.prod(high - low))
    assert volume == pytest.approx(float(mesh.volume), rel=0.05)


@pytest.mark.parametrize(
    ("nodes", "message"),
    [
        (
            [body("extrude", outline=[[0, 0], [10, 10], [10, 0], [0, 10]])],
            "without crossing itself",
        ),
        ([body("extrude")], "needs a shape with an outline"),
        ([body("revolve", outline=[[5, 5], [5, 5]])], "a real height"),
        ([DOT, body("ring", inputs=["dot"])], "needs one input"),
    ],
)
def test_an_impossible_body_is_named_before_it_is_built(nodes, message):
    from app.openai_provider import validation_diagnostics

    with pytest.raises(ValidationError, match=message) as failure:
        SolidDesign.model_validate({"nodes": nodes, "output": "part"})
    # Without the rule the one paid repair would be blind.
    assert message in validation_diagnostics(failure.value, SolidDesign)[0]["rule"]


def layered():
    """Overlapping rings of soft skins: this took OpenSCAD alone several minutes."""
    nodes = [body("ellipsoid", (74, 74, 80), key="core", center=[0, 0, 20])]
    for row, height in enumerate((30, 18)):
        ends = [f"tip{row}", f"root{row}"]
        nodes.append(body("ellipsoid", (15, 7, 13), key=ends[0], center=[0, 30, height + 6]))
        nodes.append(body("ellipsoid", (4, 4, 8), key=ends[1], center=[2, 36, height - 8]))
        nodes.append(body("hull", key=f"leaf{row}", inputs=ends))
        nodes.append(body("ring", key=f"ring{row}", inputs=[f"leaf{row}"], count=14))
    nodes.append(body("union", key="all", inputs=["core", "ring0", "ring1"]))
    nodes.append(body("box", (120, 120, 46), key="trim", center=[0, 0, 23]))
    return [*nodes, body("intersection", inputs=["all", "trim"])]


def test_a_rich_form_is_joined_without_the_slow_way():
    bundle = build_files(TEXT, spec(layered()))
    commands = bundle["receipt"]["adapters"][0]["commands"]
    assert bundle["qa"]["passed"] and len(commands) == 6  # Only the single bodies.


def test_the_slow_way_still_makes_what_the_fast_one_cannot(monkeypatch):
    def broken(*args):
        raise ValueError("body_not_closed")

    monkeypatch.setattr("app.dynamic_products.joined", broken)
    assert build_files(TEXT, spec(CASES["skin"]))["qa"]["passed"]


def test_ordered_text_the_creator_forgot_is_printed_by_the_host():
    from app.dynamic_products import with_ordered_text

    order = spec(CASES["ring"])
    order.design_brief.checks.required_text = ["A part", "Fits a 50 mm pot", "Print upright"]
    section = with_ordered_text(TEXT, order)["sections"][-1]
    assert section["body"] == "Fits a 50 mm pot · Print upright"
    assert with_ordered_text(TEXT, spec(CASES["ring"])) is TEXT


@pytest.mark.real_photos
def test_a_figure_must_stand_and_gets_photos_of_the_finished_file():
    import base64

    stand = {
        "id": "up",
        "object": "flat desk",
        "kind": "stand",
        "size_mm": 10,
        "length_mm": 1,
        "max_play_mm": 1,
    }
    foot = body("cylinder", (16, 16, 4), key="foot", center=[0, 0, 2])

    def figure(shift):
        head = body("ellipsoid", (20, 20, 24), key="head", center=[shift, 0, 14])
        return [foot, head, body("union", inputs=["foot", "head"])]

    bundle = build_files(TEXT, spec(figure(0), fits=[stand], render=True))
    assert bundle["spec"]["formats"] == ["openscad", "photos"] and bundle["qa"]["passed"]
    for name in (f"photo-{number}.png" for number in range(1, 5)):
        with Image.open(io.BytesIO(base64.b64decode(bundle["files"][name]))) as image:
            assert image.size == (800, 600)
    tools = [item["tool"] for row in bundle["receipt"]["adapters"] for item in row["commands"]]
    assert tools == ["openscad", "openscad", "blender"]  # Each body is made once.
    leaning = build_files(TEXT, spec(figure(9), fits=[stand]))["qa"]["files"]["openscad.stl"]
    assert not leaning["checks"]["functional_fits"]
    assert "tips over" in leaning["details"]["functional_fits"][0]["problem"]


@pytest.mark.parametrize(("wall", "printable"), [(0.6, False), (2, True)])
def test_walls_too_thin_to_print_are_measured_in_the_file(wall, printable):
    hole = body("box", (30 - 2 * wall, 30 - 2 * wall, 20), key="hole", center=[0, 0, 10 + wall])
    nodes = [body("box", (30, 30, 20), key="block", center=[0, 0, 10]), hole]
    nodes.append(body("difference", inputs=["block", "hole"]))
    report = build_files(TEXT, spec(nodes))["qa"]["files"]["openscad.stl"]
    assert report["checks"]["walls_printable"] is printable
    if not printable:
        assert report["details"]["thin_walls"]["thinnest_mm"] == pytest.approx(wall, abs=0.01)


def test_exact_step_files_take_only_simple_bodies():
    from app.errors import DomainError

    assert (
        "cadquery"
        in plan_production(spec([BAR], "bar", deliverables=["step"]))["resolved"]["formats"]
    )
    with pytest.raises(DomainError, match="product_requirements_unavailable"):
        plan_production(spec(CASES["egg"], deliverables=["step"]))


def test_blank_lines_do_not_void_an_order():
    assert AcceptanceChecks(required_text=["", " ", "Title"]).required_text == ["Title"]


def test_the_schema_itself_bounds_a_revision_note():
    """Three campaigns lost a paid answer to a limit the model was never shown."""
    from app.product_design import ProductDesign

    notes = ProductDesign.model_json_schema()["properties"]["revision_notes"]["items"]
    assert (notes["minLength"], notes["maxLength"]) == (1, 400)


def test_an_ordered_part_cannot_be_answered_without_a_body():
    from app.agent_schemas import structured_schema
    from app.product_response import DesignProductOutput
    from app.response_binding import bind_response

    for deliverables, richer in ((["stl", "scad"], True), (["step"], False)):
        order = spec([BAR], "bar", deliverables=deliverables).model_dump(mode="json")
        schema = structured_schema(DesignProductOutput.model_json_schema())
        bind_response(schema, {"generation": order})
        defs = schema["$defs"]
        assert defs["ProductDesign"]["properties"]["solid"] == {"$ref": "#/$defs/SolidDesign"}
        assert "SheetDesign" not in defs
        operations = defs["SolidNode"]["properties"]["operation"]["enum"]
        assert ("ellipsoid" in operations) is richer
