"""Host side of a sculpted body: soft limbs, chiselled marks and a surface, all as numbers.

The model gives a few points per line. Here they become dense centre lines, numbers for the
host's own geometry and one plan that the trusted Blender script carries out.
"""

import numpy as np


def centre_line(points, mirrored):
    """A soft curve through [x, y, z, radius], sampled closely enough to look like one limb."""
    points = np.array(points, dtype=float)
    points[:, 3] = np.clip(points[:, 3], 0.5, 200)
    if len(points) > 1:
        ends = np.vstack([2 * points[0] - points[1], points, 2 * points[-1] - points[-2]])
        curve = [points[:1]]
        for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:], strict=False):
            reach = np.linalg.norm(c[:3] - b[:3]) / max(0.3 * min(b[3], c[3]), 0.3)
            t = np.linspace(0, 1, int(np.clip(reach, 2, 40)) + 1)[1:, None]
            curve.append(
                0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2)
                + 0.5 * (3 * b - a - 3 * c + d) * t**3
            )
        points = np.vstack(curve)
        points[:, 3] = np.maximum(points[:, 3], 0.5)
    return [points, points * [-1, 1, 1, 1]] if mirrored else [points]


def unit(way, otherwise):
    way = np.array(way, dtype=float)
    size = np.linalg.norm(way)
    return way / size if size > 1e-6 else np.array(otherwise, dtype=float)


def limbs(sculpture):
    """Every ball as [x, y, z, radius, thin direction x, y, z, share of the radius left there]."""
    rows = []
    for limb in sculpture.limbs:
        for side, line in enumerate(centre_line(limb.line, limb.mirror)):
            thin = unit(limb.flat_along, (0, 1, 0)) * ([-1, 1, 1] if side else 1)
            rows.append(np.hstack([line, np.tile([*thin, limb.flat], (len(line), 1))]))
    return rows


def body_box(sculpture):
    balls = np.vstack(limbs(sculpture))
    middle, thin, flat = balls[:, :3], balls[:, 4:7], balls[:, 7:]
    reach = balls[:, 3:4] * np.sqrt(1 - (1 - flat**2) * thin**2)
    return (middle - reach).min(axis=0), (middle + reach).max(axis=0)


def body_contains(sculpture, points):
    inside = np.zeros(len(points), dtype=bool)
    for ball in np.vstack(limbs(sculpture)):
        away, thin = points - ball[:3], ball[4:7]
        away = away + np.outer(away @ thin, thin) * (1 / ball[7] - 1)
        inside |= (away**2).sum(axis=1) <= ball[3] ** 2
    return inside


BROW = [[-0.56, 0.02], [-0.36, 0.34], [0, 0.48], [0.36, 0.34], [0.56, 0.02]]
CLOSED = [[-0.5, 0.12], [-0.28, -0.1], [0, -0.18], [0.28, -0.1], [0.5, 0.12]]
MOUTH = [[-0.5, 0.14], [-0.4, -0.04], [-0.2, -0.1], [0, 0.06], [0.2, -0.1], [0.4, -0.04]]
MOUTH += [[0.5, 0.14]]
# Strokes in units of the feature's size: points [right, up], reach, depth, crisp.
FEATURES = {
    # A dark round eye with its glint: in one colour only a real shadow reads as a look.
    "eye_open": [
        (BROW, 0.12, 0.1, False),
        ([[0, 0]], 0.4, -0.24, True),
        ([[-0.14, 0.15]], 0.12, 0.2, True),
    ],
    "eye_closed": [(CLOSED, 0.09, -0.16, True)],
    "nose": [
        ([[0, 0]], 0.6, 0.12, False),
        ([[-0.24, 0.12], [0, 0.08], [0.24, 0.12]], 0.24, 0.19, True),
        ([[0, 0], [0, -0.14]], 0.2, 0.19, True),
    ],
    "smile": [(MOUTH, 0.05, -0.12, True)],
}


def sides(feature):
    yield np.array(feature.at_mm, dtype=float), unit(feature.facing, (0, -1, 0))
    if feature.mirror:
        flip = np.array([-1, 1, 1])
        yield feature.at_mm * flip, unit(feature.facing, (0, -1, 0)) * flip


def chiselled(feature):
    """The strokes of a ready detail; no line gets finer than a nozzle can print."""
    for at, way in sides(feature):
        up = unit(np.array([0, 0, 1]) - way[2] * way, (0, 1, 0))
        right = np.cross(up, way)
        for points, reach, depth, crisp in FEATURES[feature.kind]:
            line = [
                [*(at + feature.size_mm * (x * right + y * up)), max(0.6, feature.size_mm * reach)]
                for x, y in points
            ]
            deep = np.sign(depth) * np.clip(abs(depth) * feature.size_mm, 0.8, 6)
            yield {
                "line": centre_line(line, False)[0].round(3).tolist(),
                "depth_mm": float(deep),
                "crisp": crisp,
            }


def details(sculpture):
    """The place worth a close look: the features, otherwise the chisel strokes."""
    spots = [spot for feature in sculpture.features for spot in sides(feature)]
    if spots:
        places, way = np.array([at for at, _ in spots]), sum(way for _, way in spots)
        wide = max(feature.size_mm for feature in sculpture.features)
    elif sculpture.marks:
        lines = [line for mark in sculpture.marks for line in centre_line(mark.line, mark.mirror)]
        places, way, wide = np.vstack(lines)[:, :3], np.zeros(3), 5
    else:
        return None
    middle = (places.min(axis=0) + places.max(axis=0)) / 2
    reach = np.linalg.norm(np.ptp(places, axis=0)) / 2 + wide
    # Half as wide again: a face is judged with its forehead and chin.
    return {"at": middle, "way": unit(way, (0.3, -1, 0.2)), "reach": float(reach) * 1.5}


def check(solid):
    """Plain sentences only: others never reach the model."""
    places = {node.id for node in solid.nodes if node.operation == "sculpture"}
    if bool(places) != bool(solid.sculpture):
        raise ValueError("A sculpture needs its limbs and exactly one node that places it")
    if not places:
        return
    if len(places) > 1:
        raise ValueError("A sculpture needs its limbs and exactly one node that places it")
    for node in solid.nodes:
        if places & set(node.inputs):
            if node.operation not in {"union", "difference", "intersection"}:
                raise ValueError("A sculpture can only be joined or cut or intersected")
            places.add(node.id)
    if solid.output not in places:
        raise ValueError("The finished part must contain its sculpture")


def plan(solid):
    """What Blender does, and the exact pieces that OpenSCAD makes for it first."""
    nodes, pieces = {node.id: node for node in solid.nodes}, []

    def uses(key):
        node = nodes[key]
        return node.operation == "sculpture" or any(uses(child) for child in node.inputs)

    def step(key):
        node = nodes[key]
        if not uses(key):
            pieces.append(key)
            return {"piece": f"piece-{len(pieces)}.stl"}
        return {
            "operation": node.operation,
            "inputs": [step(child) for child in node.inputs],
            "position_mm": node.position_mm,
            "rotation_deg": node.rotation_deg,
        }

    body = solid.sculpture
    return {
        "tree": step(solid.output),
        "limbs": [line.round(3).tolist() for line in limbs(body)],
        "marks": [
            {"line": line.round(3).tolist(), "depth_mm": mark.depth_mm, "crisp": mark.crisp}
            for mark in body.marks
            for line in centre_line(mark.line, mark.mirror)
        ]
        + [stroke for feature in body.features for stroke in chiselled(feature)],
        **body.model_dump(include={"softness", "surface", "surface_mm", "surface_size_mm"}),
    }, pieces
