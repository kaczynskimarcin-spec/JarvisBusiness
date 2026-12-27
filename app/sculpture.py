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


def limbs(sculpture):
    return [line for limb in sculpture.limbs for line in centre_line(limb.line, limb.mirror)]


def body_box(sculpture):
    balls = np.vstack(limbs(sculpture))
    return (balls[:, :3] - balls[:, 3:]).min(axis=0), (balls[:, :3] + balls[:, 3:]).max(axis=0)


def body_contains(sculpture, points):
    inside = np.zeros(len(points), dtype=bool)
    for *middle, radius in np.vstack(limbs(sculpture)):
        inside |= ((points - middle) ** 2).sum(axis=1) <= radius**2
    return inside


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
            {"line": line.round(3).tolist(), "depth_mm": mark.depth_mm}
            for mark in body.marks
            for line in centre_line(mark.line, mark.mirror)
        ],
        **body.model_dump(include={"softness", "surface", "surface_mm", "surface_size_mm"}),
    }, pieces
