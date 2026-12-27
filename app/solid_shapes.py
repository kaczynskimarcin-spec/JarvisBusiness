"""Richer bodies for original forms: outlines, soft solids, skins and repeated parts.

Each body has one OpenSCAD text and one matching set of numbers for the host's own geometry.
The model supplies only bounded data; the host cleans the outlines and writes the source.
"""

import math

import numpy as np

SOFT = {"rounded_box", "ellipsoid", "extrude", "revolve"}
PRIMITIVES = {"box", "cylinder", "cone", "sphere"} | SOFT
REPEATED = {"ring", "row"}
RICH = SOFT | REPEATED | {"hull"}  # Only the OpenSCAD compiler builds these.
ROUND = 40


def smoothed(points, closed):
    """Two rounds of corner cutting; an open curve keeps its two ends."""
    points = np.array(points, dtype=float)
    for _ in range(2):
        after = np.roll(points, -1, axis=0) if closed else points[1:]
        before = points if closed else points[:-1]
        cut = np.stack([before * 0.75 + after * 0.25, before * 0.25 + after * 0.75], axis=1)
        cut = cut.reshape(-1, 2)
        points = cut if closed else np.vstack([points[:1], cut, points[-1:]])
    return points


def outline(node):
    """The real polygon: a revolved half profile is closed to its axis by the host."""
    shape = node.shape
    points = np.array(shape.outline, dtype=float)
    if shape.smooth:
        points = smoothed(points, node.operation == "extrude")
    if node.operation == "revolve":
        points = np.vstack([[0, points[0][1]], points, [0, points[-1][1]]])
        points = points[np.insert(np.any(np.diff(points, axis=0) != 0, axis=1), 0, True)]
    return points


def crosses(points):
    """Whether two edges of a closed outline touch, which would not be one solid."""
    count = len(points)

    def side(a, b, c):
        return np.sign((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))

    for i in range(count):
        a, b = points[i], points[(i + 1) % count]
        for j in range(i + 2, count):
            if (j + 1) % count == i:
                continue
            c, d = points[j], points[(j + 1) % count]
            if side(a, b, c) != side(a, b, d) and side(c, d, a) != side(c, d, b):
                return True
    return False


def check(node):
    """Rules a body must meet before anything is built; the texts go back to the Creator."""
    shape, op = node.shape, node.operation
    if op in REPEATED and (len(node.inputs) != 1 or not shape or shape.count < 2):
        raise ValueError(f"{op} repeats exactly one input and needs shape.count of at least 2")
    if op == "row" and not any(shape.step_mm):
        raise ValueError("row needs shape.step_mm, the move from one copy to the next")
    if op not in {"extrude", "revolve"}:
        return
    if not shape or len(shape.outline) < (3 if op == "extrude" else 2):
        raise ValueError(f"{op} needs shape.outline with enough points")
    points = np.array(shape.outline, dtype=float)
    if op == "revolve":
        if (points[:, 0] < 0).any() or (np.diff(points[:, 1]) < 0).any():
            raise ValueError(
                "A revolve outline lists [radius, height] from the bottom to the top: "
                "no negative radius and no point lower than the one before it"
            )
        if points[-1][1] - points[0][1] < 0.2 or points[:, 0].max() < 0.2:
            raise ValueError("A revolve outline needs a real height and radius")
    elif crosses(points):
        raise ValueError("An extrude outline must be listed around its edge without crossing")


def corner(node):
    """Rounding never exceeds what the box can take."""
    asked = node.shape.radius_mm if node.shape else 1
    return max(0.05, min(asked, min(node.size_mm[:2]) / 2 - 0.01, node.size_mm[2] / 2))


def body_box(node):
    """The from-to box of a rich primitive in its own frame."""
    size = np.array(node.size_mm, dtype=float)
    if node.operation == "ellipsoid":
        return -size / 2, size / 2
    if node.operation == "rounded_box":
        return np.array([-size[0] / 2, -size[1] / 2, 0]), np.array(
            [size[0] / 2, size[1] / 2, size[2]]
        )
    points = outline(node)
    if node.operation == "revolve":
        wide = points[:, 0].max()
        return np.array([-wide, -wide, points[0][1]]), np.array([wide, wide, points[-1][1]])
    largest = max(1, node.shape.top_scale)
    low, high = points.min(axis=0), points.max(axis=0)
    if node.shape.twist_deg:
        reach = np.linalg.norm(points, axis=1).max() * largest
        low, high = np.array([-reach, -reach]), np.array([reach, reach])
    else:
        low = np.minimum(low, low * node.shape.top_scale)
        high = np.maximum(high, high * node.shape.top_scale)
    return np.array([*low, 0]), np.array([*high, size[2]])


def in_polygon(points, x, y):
    inside = np.zeros(len(x), dtype=bool)
    for (x1, y1), (x2, y2) in zip(points, np.roll(points, -1, axis=0), strict=True):
        if y1 != y2:
            inside ^= ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
    return inside


def body_contains(node, local):
    x, y, z = local.T
    size = np.array(node.size_mm, dtype=float)
    if node.operation == "ellipsoid":
        return ((local / (size / 2)) ** 2).sum(axis=1) <= 1
    if node.operation == "rounded_box":
        r = corner(node)
        over = np.stack(
            [np.abs(x) - (size[0] / 2 - r), np.abs(y) - (size[1] / 2 - r), z - (size[2] - r)]
        )
        return (z >= 0) & ((np.maximum(over, 0) ** 2).sum(axis=0) <= r * r)
    points = outline(node)
    if node.operation == "revolve":
        return in_polygon(points, np.hypot(x, y), z)
    share = np.clip(z / size[2], 0, 1)
    # OpenSCAD turns the top by -twist and scales it evenly along the height.
    turn = np.radians(node.shape.twist_deg) * share
    scale = 1 + (node.shape.top_scale - 1) * share
    flat_x = (np.cos(turn) * x - np.sin(turn) * y) / scale
    flat_y = (np.sin(turn) * x + np.cos(turn) * y) / scale
    return (z >= 0) & (z <= size[2]) & in_polygon(points, flat_x, flat_y)


def moves(node):
    """Turn and shift of every copy made by a ring or a row."""
    for index in range(node.shape.count):
        angle = 2 * math.pi * index / node.shape.count if node.operation == "ring" else 0
        turn = np.array(
            [[math.cos(angle), -math.sin(angle), 0], [math.sin(angle), math.cos(angle), 0]]
            + [[0, 0, 1]]
        )
        shift = np.array(node.shape.step_mm, dtype=float) * index
        yield turn, shift if node.operation == "row" else np.zeros(3)


def numbers(points):
    return "[" + ",".join(f"[{x:.4f},{y:.4f}]" for x, y in points) + "]"


def body_source(node):
    """OpenSCAD text of one rich body or group in its own frame."""
    w, d, h = node.size_mm
    op, shape = node.operation, node.shape
    if op == "ellipsoid":
        return f"scale([{w},{d},{h}]) sphere(d=1,$fn={ROUND});"
    if op == "rounded_box":
        r = corner(node)
        x, y = w / 2 - r, d / 2 - r
        return (
            f"hull() for(x=[-{x:.4f},{x:.4f}],y=[-{y:.4f},{y:.4f}]) translate([x,y,0]) {{"
            f"cylinder(r={r:.4f},h={h - r:.4f},$fn=32);"
            # The profile keeps its true top; a plain sphere would end slightly below it.
            f"translate([0,0,{h - r:.4f}]) rotate_extrude($fn=32) intersection() {{"
            f"circle(r={r:.4f},$fn=32); square({r:.4f});}}}}"
        )
    if op == "extrude":
        slices = max(1, math.ceil(abs(shape.twist_deg) / 5))
        return (
            f"linear_extrude(height={h},twist={shape.twist_deg},slices={slices},"
            f"scale={shape.top_scale}) polygon({numbers(outline(node))});"
        )
    if op == "revolve":
        return f"rotate_extrude($fn={ROUND}) polygon({numbers(outline(node))});"
    inputs = "".join("node_" + key + "();" for key in node.inputs)
    if op == "hull":
        return "hull(){" + inputs + "}"
    if op == "ring":
        return f"for(i=[0:{shape.count - 1}]) rotate([0,0,i*{360 / shape.count:.6f}]) {{{inputs}}}"
    x, y, z = shape.step_mm
    return f"for(i=[0:{shape.count - 1}]) translate([i*{x},i*{y},i*{z}]) {{{inputs}}}"
