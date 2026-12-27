"""Functions of a printed part are measured in the finished mesh; no model claim counts."""

import math

import pytest
import trimesh
from pydantic import ValidationError

from app.design_geometry import covered_holes, fit_center, idle_cuts, measure_fits, place
from app.product_design import FunctionalFit, ProductDesign, SolidDesign


def fit(kind, size, *, length=10, play=1.0):
    return FunctionalFit(
        id="use",
        object="a real object",
        kind=kind,
        size_mm=size,
        length_mm=length,
        max_play_mm=play,
    )


def design(center, axis, node=None, nodes=None):
    nodes = nodes or [{"id": "body", "operation": "box"}]
    return ProductDesign.model_validate(
        {
            "rationale": "Only the measured place matters here",
            "solid": {"nodes": nodes, "output": nodes[-1]["id"]},
            "fit_locations": [{"fit": "use", "center_mm": center, "axis": axis, "node": node}],
        }
    )


def block(x, y, z, at=(0, 0, 0)):
    return trimesh.creation.box((x, y, z), trimesh.transformations.translation_matrix(at))


def ring(inner, outer, height, at=(0, 0, 0)):
    return trimesh.creation.annulus(
        inner / 2, outer / 2, height, transform=trimesh.transformations.translation_matrix(at)
    )


def measure(mesh, wanted, center=(0, 0, 0), axis="z"):
    return measure_fits(mesh, design(list(center), axis), [wanted])[0]


def clamp(gap):
    """Two 30 x 30 plates joined at the back, as in the clip of campaign 005."""
    plate = (gap + 3) / 2
    return trimesh.util.concatenate(
        [
            block(30, 30, 3, (0, 0, plate)),
            block(30, 30, 3, (0, 0, -plate)),
            block(30, 3, gap, (0, -13.5, 0)),
        ]
    )


@pytest.mark.parametrize(
    ("mesh", "wanted", "center", "axis"),
    [
        (ring(6.4, 14, 12), fit("through_hole", 6), (0.4, -0.3, 0), "z"),
        (ring(6.4, 14, 12, (5, 7, 9)), fit("through_hole", 6), (5, 7, 9), "z"),
        (clamp(18.5), fit("slot", 18, length=20), (0, 2, 0), "z"),
        (trimesh.creation.cylinder(4.9, 12), fit("peg", 10), (0, 0, 0), "z"),
        (ring(7, 9.8, 12), fit("peg", 10), (0, 0, 0), "z"),  # Campaign 010: a hollow spigot.
        (ring(9, 9.8, 12), fit("peg", 10), (0.3, 0.2, 0), "z"),
        (block(3, 20, 20), fit("tab", 3.2, length=15), (0, 0, 0), "x"),
    ],
)
def test_a_real_function_is_found_even_when_its_centre_is_slightly_off(mesh, wanted, center, axis):
    result = measure(mesh, wanted, center, axis)
    assert result["passed"], result


@pytest.mark.parametrize(
    ("mesh", "wanted", "center", "problem", "measured"),
    [
        (clamp(6.4), fit("slot", 18, length=20), (0, 2, 0), "gap must be 17.9 to 19.1", 6.4),
        (clamp(18.5), fit("slot", 18, length=60), (0, 2, 0), "shorter than 60 mm", 18.5),
        (block(20, 20, 20), fit("slot", 5), (0, 0, 0), "solid material fills", None),
        (block(4, 4, 4), fit("slot", 5), (9, 9, 9), "no wall on both sides", None),
        (ring(5, 14, 12), fit("through_hole", 6), (0, 0, 0), "diameter must be", 5),
        (ring(9, 14, 12), fit("through_hole", 6), (0, 0, 0), "diameter must be", 9),
        (block(20, 20, 20), fit("through_hole", 6), (0, 0, 0), "solid material fills", None),
        (trimesh.creation.cylinder(6, 12), fit("peg", 10), (0, 0, 0), "diameter must be", 12),
        (ring(7, 12, 12), fit("peg", 10), (0, 0, 0), "diameter must be", 12),
        (ring(7, 9.8, 6), fit("peg", 10), (0, 0, 0), "no material along", None),
        (ring(7, 9.8, 12), fit("peg", 10), (0, 0, 20), "no material along", None),
        (block(5, 20, 20), fit("tab", 3.2), (0, 0, 0), None, None),
    ],
)
def test_a_missing_function_is_named_with_its_real_size(mesh, wanted, center, problem, measured):
    result = measure(mesh, wanted, center)
    assert not result["passed"]
    assert problem is None or problem in result["problem"], result
    if measured:
        real = result["measured"].get("gap_mm") or result["measured"].get("diameter_mm")
        assert real == pytest.approx(measured, abs=0.1)


def test_a_blocked_passage_is_blind_and_a_closed_gap_takes_nothing():
    blind = trimesh.util.concatenate([ring(6.4, 14, 12), block(14, 14, 2, (0, 0, -7))])
    assert "2 open end(s)" in measure(blind, fit("through_hole", 6))["problem"]
    assert measure(blind, fit("blind_hole", 6))["passed"]
    shell = block(10, 10, 5)
    shell.invert()
    closed = trimesh.util.concatenate([block(20, 20, 20), shell])
    assert "closed on every side" in measure(closed, fit("slot", 5, length=8))["problem"]


def test_a_function_without_a_place_is_not_passed():
    silent = design([0, 0, 0], "z").model_copy(update={"fit_locations": []})
    result = measure_fits(block(9, 9, 9), silent, [fit("slot", 5)])[0]
    assert not result["passed"] and "fit_locations" in result["problem"]


def node(key, operation="box", size=(10, 10, 10), at=(0, 0, 0), turn=(0, 0, 0), **more):
    return {
        "id": key,
        "operation": operation,
        "size_mm": list(size),
        "position_mm": list(at),
        "rotation_deg": list(turn),
        **more,
    }


def group(key, operation, *inputs, **more):
    return node(key, operation, inputs=list(inputs), **more)


# The nodes delivered by campaign 005: a gap of 6.4 mm and a bore below its own cradle.
CLIP_005 = [
    node("top_pad", size=(30, 30, 2.4), at=(0, 0, 15.6)),
    node("lower_return", size=(30, 30, 2.4), at=(0, 0, 6.8)),
    node("rear_web", size=(30, 2.4, 18), at=(0, -13.8, 6.6)),
    group("body", "union", "top_pad", "lower_return", "rear_web"),
    node("cradle_block", size=(12, 12, 8), at=(0, 12, 14)),
    node("bore", "cylinder", (6, 6, 12), (0, 9, 10), (0, 90, 0)),
    group("cradle", "difference", "cradle_block", "bore"),
    group("clip", "union", "body", "cradle"),
]


def test_the_cut_of_campaign_005_removed_nothing():
    solid = SolidDesign.model_validate({"nodes": CLIP_005, "output": "clip"})
    (found,) = idle_cuts(solid)
    assert (found["cut"], found["part"]) == ("bore", "cradle_block")
    assert found["cut_range"]["to_mm"][2] < found["part_range"]["from_mm"][2]
    # The same clip described by relations instead of guessed coordinates.
    attached = [dict(item) for item in CLIP_005]
    attached[4]["attach"] = {"to": "top_pad", "side": "top", "offset_mm": [0, 0, -0.5]}
    attached[5] |= {"size_mm": [6, 6, 14], "attach": {"to": "cradle_block", "side": "center"}}
    solid = SolidDesign.model_validate({"nodes": attached, "output": "clip"})
    assert not idle_cuts(solid)
    assert solid.nodes[4].position_mm == [0, 0, 17.5]
    low, high = place(solid.nodes)["bore"]
    assert [(a + b) / 2 for a, b in zip(low, high, strict=True)] == pytest.approx([0, 0, 21.5])
    # Reading a stored design again changes nothing.
    assert SolidDesign.model_validate(solid.model_dump()) == solid


@pytest.mark.parametrize(
    ("side", "expected"),
    [
        ("center", [0, 0, 4]),
        ("top", [0, 0, 10]),
        ("bottom", [0, 0, -2]),
        ("right", [12, 0, 4]),
        ("left", [-12, 0, 4]),
        ("back", [0, 12, 4]),
        ("front", [0, -12, 4]),
    ],
)
def test_sides_are_calculated_from_the_real_boxes(side, expected):
    nodes = [
        node("base", size=(20, 20, 10)),
        node("part", size=(4, 4, 2), attach={"to": "base", "side": side}),
        group("all", "union", "base", "part"),
    ]
    solid = SolidDesign.model_validate({"nodes": nodes, "output": "all"})
    assert solid.nodes[1].position_mm == expected


def measured_design(nodes, fits, places):
    """The ideal union of campaign parts as one mesh is enough to measure a gap between boxes."""
    solid = SolidDesign.model_validate({"nodes": nodes, "output": nodes[-1]["id"]})
    meshes = [
        block(
            *item.size_mm, [(a + b) / 2 for a, b in zip(*place(solid.nodes)[item.id], strict=True)]
        )
        for item in solid.nodes
        if item.operation == "box"
    ]
    value = ProductDesign(rationale="Measured parts of a clip", solid=solid, fit_locations=places)
    return measure_fits(trimesh.util.concatenate(meshes), value, fits)[0]


def test_the_gap_of_campaign_006_says_exactly_what_to_change():
    """Three corrections kept forgetting the thickness of the arms."""
    nodes = [
        node("upper", size=(30, 18, 4), center_mm=[0, 0, 12.7]),
        node("lower", size=(30, 18, 4), center_mm=[0, 0, -12.7]),
        node("web", size=(30, 4, 25), center_mm=[0, 7, 0]),
        group("clip", "union", "upper", "lower", "web"),
    ]
    edge = fit("slot", 25, length=18, play=0.8)
    # The place was given twice, once as a node and once in final coordinates.
    where = [{"fit": "use", "node": "clip", "center_mm": [0, -3, 0], "axis": "z"}]
    result = measured_design(nodes, [edge], where)
    assert result["measured"]["gap_mm"] == 21.4
    assert "make the free gap 4.0 mm larger" in result["problem"]
    nodes[0]["center_mm"][2], nodes[1]["center_mm"][2] = 14.7, -14.7
    assert measured_design(nodes, [edge], where)["passed"]


@pytest.mark.parametrize("turn", [(0, 0, 0), (90, 0, 0), (0, 90, 0), (30, 40, 50)])
@pytest.mark.parametrize("shape", ["box", "cylinder", "cone", "sphere"])
def test_a_body_stands_where_its_middle_was_ordered(shape, turn):
    size = (8, 8, 8) if shape != "box" else (4, 6, 8)
    nodes = [node("part", shape, size, turn=turn, center_mm=[3, -2, 11])]
    solid = SolidDesign.model_validate({"nodes": nodes, "output": "part"})
    if shape != "cone" or turn != (30, 40, 50):  # A tilted cone's box is not symmetric.
        low, high = place(solid.nodes)["part"]
        assert (low + high) / 2 == pytest.approx([3, -2, 11], abs=1e-3)
    assert SolidDesign.model_validate(solid.model_dump()) == solid


def test_a_place_named_by_its_node_follows_the_groups_around_it():
    """The cut reaches out of the plate; its function is only inside the plate."""
    nodes = [
        node("plate", size=(40, 20, 6)),
        node("hole", "cylinder", (6, 6, 20), (10, 0, -2)),
        group("cut", "difference", "plate", "hole", at=(0, 0, 5)),
        node("foot", size=(40, 20, 6)),
        group("all", "union", "cut", "foot", turn=(0, 0, 90)),
    ]
    value = design([0, 0, 0], "z", "hole", nodes)
    assert fit_center(value.solid, value.fit_locations[0]) == pytest.approx([0, 10, 8])


@pytest.mark.parametrize("target", ["missing", "all", "part"])
def test_an_impossible_attachment_is_refused(target):
    nodes = [
        node("base"),
        node("part", attach={"to": target, "side": "top"}),
        group("all", "union", "base", "part"),
    ]
    with pytest.raises(ValidationError):
        SolidDesign.model_validate({"nodes": nodes, "output": "all"})


def test_ideal_shapes_know_their_inside():
    import numpy as np

    from app.design_geometry import contains

    for name, size, volume in (
        ("cone", (10, 4, 6), math.pi * 6 / 12 * (100 + 40 + 16)),
        ("sphere", (10, 10, 10), math.pi * 1000 / 6),
        ("cylinder", (10, 10, 6), math.pi * 25 * 6),
    ):
        solid = SolidDesign.model_validate(
            {"nodes": [node("shape", name, size, turn=(90, 0, 0))], "output": "shape"}
        )
        low, high = place(solid.nodes)["shape"]
        points = low + np.random.default_rng(1).random((40000, 3)) * (high - low)
        share = contains({"shape": solid.nodes[0]}, "shape", points).mean()
        assert share * np.prod(high - low) == pytest.approx(volume, rel=0.03)


@pytest.mark.parametrize(("gap", "covered"), [(0, True), (2, True), (30, False), (None, False)])
def test_a_screw_hole_behind_another_body_is_reported(gap, covered):
    """Campaign 011: a cradle 2 mm in front of the plate hid the lower screw hole."""
    nodes = [
        {"id": "plate", "operation": "box", "size_mm": [55, 6, 95], "center_mm": [0, 0, 0]},
        {
            "id": "hole",
            "operation": "cylinder",
            "size_mm": [4.5, 4.5, 10],
            "center_mm": [0, 0, -22.5],
            "rotation_deg": [90, 0, 0],
        },
        {"id": "drilled", "operation": "difference", "inputs": ["plate", "hole"]},
    ]
    mesh = trimesh.util.concatenate(
        [block(25, 6, 95, (-15, 0, 0)), block(25, 6, 95, (15, 0, 0))]  # Open at x = 0.
        + ([] if gap is None else [block(60, 24, 46, (0, -15 - gap, 0))])
    )
    found = covered_holes(mesh, SolidDesign.model_validate({"nodes": nodes, "output": "drilled"}))
    assert [item["hole"] for item in found] == (["hole"] if covered else [])


def test_a_blind_hole_is_not_a_covered_one():
    nodes = [
        {"id": "plate", "operation": "box", "size_mm": [30, 30, 10], "center_mm": [0, 0, 5]},
        {"id": "hole", "operation": "cylinder", "size_mm": [6, 6, 8], "center_mm": [0, 0, 8]},
        {"id": "part", "operation": "difference", "inputs": ["plate", "hole"]},
    ]
    mesh = trimesh.util.concatenate([ring(6, 30, 6, (0, 0, 7)), block(30, 30, 4, (0, 0, 2))])
    solid = SolidDesign.model_validate({"nodes": nodes, "output": "part"})
    assert covered_holes(mesh, solid) == []
