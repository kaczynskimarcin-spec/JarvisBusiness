"""Host geometry for declarative solids: placement, cuts without effect and measured functions.

The order says which real object a part must take and the design says where. Everything here is
calculated from the design data or from the finished mesh, never from a model's claim.
"""

import math

import numpy as np

from app.solid_shapes import PRIMITIVES, REPEATED, SOFT, body_box, body_contains, moves

SIDES = {"right": (0, 1), "left": (0, -1), "back": (1, 1), "front": (1, -1)}
SIDES |= {"top": (2, 1), "bottom": (2, -1)}
AXES = {"x": 0, "y": 1, "z": 2}
STATIONS = 5
RAYS = 24


def rotation(degrees):
    """The compilers turn a node about X, then Y, then Z."""
    x, y, z = (math.radians(value) for value in degrees)
    about_x = [[1, 0, 0], [0, math.cos(x), -math.sin(x)], [0, math.sin(x), math.cos(x)]]
    about_y = [[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]]
    about_z = [[math.cos(z), -math.sin(z), 0], [math.sin(z), math.cos(z), 0], [0, 0, 1]]
    return np.array(about_z) @ np.array(about_y) @ np.array(about_x)


def primitive_box(node):
    if node.operation in SOFT:
        return body_box(node)
    size = np.array(node.size_mm, dtype=float)
    if node.operation == "sphere":
        half = np.full(3, size[0] / 2)
        return -half, half
    if node.operation in {"cylinder", "cone"}:
        wide = size[0] if node.operation == "cylinder" else max(size[0], size[1])
        size = np.array([wide, wide, size[2]])
    return np.array([-size[0] / 2, -size[1] / 2, 0]), np.array([size[0] / 2, size[1] / 2, size[2]])


def box_corners(low, high):
    share = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)])
    return low + share * (high - low)


def moved_box(low, high, node):
    corners = box_corners(low, high) @ rotation(node.rotation_deg).T
    return corners.min(axis=0) + node.position_mm, corners.max(axis=0) + node.position_mm


def place(nodes):
    """Calculate the position of every attached node; returns each node's from-to box."""
    found = {}
    for node in nodes:
        if node.operation in PRIMITIVES:
            low, high = primitive_box(node)
        elif node.operation in REPEATED:
            corners = box_corners(*found[node.inputs[0]])
            copies = np.vstack([corners @ turn.T + shift for turn, shift in moves(node)])
            low, high = copies.min(axis=0), copies.max(axis=0)
        else:
            parts = [found[key] for key in node.inputs]
            if node.operation == "difference":
                parts = parts[:1]
            lows, highs = np.array([p[0] for p in parts]), np.array([p[1] for p in parts])
            inner = node.operation == "intersection"
            low = lows.max(axis=0) if inner else lows.min(axis=0)
            high = highs.min(axis=0) if inner else highs.max(axis=0)
            high = np.maximum(low, high)
        if node.center_mm is not None and not node.attach:
            middle = np.zeros(3)
            if node.operation in PRIMITIVES:  # A group only joins parts that are already placed.
                middle = node.center_mm - rotation(node.rotation_deg) @ ((low + high) / 2)
            node.position_mm = [round(float(value), 4) + 0.0 for value in middle]
        if node.attach:
            node.position_mm = [0.0, 0.0, 0.0]
            own = moved_box(low, high, node)
            base = found[node.attach.to]
            shift = (base[0] + base[1]) / 2 - (own[0] + own[1]) / 2
            if node.attach.side != "center":
                axis, sign = SIDES[node.attach.side]
                shift[axis] = (
                    base[1][axis] - own[0][axis] if sign > 0 else base[0][axis] - own[1][axis]
                )
            shift = shift + np.array(node.attach.offset_mm)
            node.position_mm = [round(float(value), 4) + 0.0 for value in shift]
        found[node.id] = moved_box(low, high, node)
    return found


def contains(nodes, key, points):
    """Which points lie in the ideal solid of one node."""
    node = nodes[key]
    local = (points - np.array(node.position_mm)) @ rotation(node.rotation_deg)
    if node.operation in SOFT:
        return body_contains(node, local)
    if node.operation in REPEATED:
        copies = [
            contains(nodes, node.inputs[0], (local - shift) @ turn) for turn, shift in moves(node)
        ]
        return np.any(copies, axis=0)
    if node.operation == "hull":
        return in_skin(nodes, node, local)
    if node.operation in PRIMITIVES:
        x, y, z = local.T
        size = node.size_mm
        if node.operation == "sphere":
            return x * x + y * y + z * z <= (size[0] / 2) ** 2
        level = (z >= 0) & (z <= size[2])
        if node.operation == "box":
            return level & (np.abs(x) <= size[0] / 2) & (np.abs(y) <= size[1] / 2)
        radius = size[0] / 2
        if node.operation == "cone":
            radius = radius + (size[1] - size[0]) / 2 * z / size[2]
        return level & (x * x + y * y <= radius**2)
    result = contains(nodes, node.inputs[0], local)
    for other in node.inputs[1:]:
        inside = contains(nodes, other, local)
        if node.operation == "union":
            result = result | inside
        else:
            result = result & (inside if node.operation == "intersection" else ~inside)
    return result


def in_skin(nodes, node, points):
    """Inside the convex skin around the inputs, from points sampled in each of them."""
    from scipy.spatial import ConvexHull

    steps = np.linspace(0, 1, 13)
    grid = np.stack(np.meshgrid(steps, steps, steps), axis=-1).reshape(-1, 3)
    boxes, found = place(list(nodes.values())), []
    for key in node.inputs:
        low, high = boxes[key]
        sample = low + grid * (high - low)
        found.append(sample[contains(nodes, key, sample)])
    found = np.vstack(found)
    if len(found) < 4:
        return np.zeros(len(points), dtype=bool)
    walls = ConvexHull(found, qhull_options="QJ").equations
    return (points @ walls[:, :3].T + walls[:, 3] <= 1e-6).all(axis=1)


def within(nodes, key, wanted):
    """Whether one node is, or is built from, another."""
    return key == wanted or any(within(nodes, child, wanted) for child in nodes[key].inputs)


def described(design):
    """A stored design for its next correction: real from-to ranges instead of raw positions."""
    from app.product_design import SolidDesign

    if not (design or {}).get("solid"):
        return design
    solid = SolidDesign.model_validate(design["solid"])
    boxes = place(solid.nodes)
    nodes = [
        {**node.model_dump(exclude={"position_mm"}), "real_range": bounds(boxes[node.id])}
        for node in solid.nodes
    ]
    return {**design, "solid": {**design["solid"], "nodes": nodes}}


def bounds(box):
    return {"from_mm": np.round(box[0], 2).tolist(), "to_mm": np.round(box[1], 2).tolist()}


def idle_cuts(solid):
    """Subtractions that miss their part: the hole they were meant to make does not exist."""
    nodes = {node.id: node for node in solid.nodes}
    boxes = place(solid.nodes)
    result = []
    for node in solid.nodes:
        if node.operation != "difference":
            continue
        base = node.inputs[0]
        for cut in node.inputs[1:]:
            low = np.maximum(boxes[base][0], boxes[cut][0])
            high = np.minimum(boxes[base][1], boxes[cut][1])
            hits = 0
            if (high > low).all():
                steps = (np.arange(20) + 0.5) / 20
                grid = np.stack(np.meshgrid(steps, steps, steps), axis=-1).reshape(-1, 3)
                points = low + grid * (high - low)
                hits = int((contains(nodes, base, points) & contains(nodes, cut, points)).sum())
            if hits < 5:
                result.append(
                    {
                        "cut": cut,
                        "part": base,
                        "problem": f"{cut} removes nothing from {base}: move it into the part",
                        "cut_range": bounds(boxes[cut]),
                        "part_range": bounds(boxes[base]),
                    }
                )
    return result


def covered_holes(mesh, solid, widest=12):
    """Small round holes whose mouth a later part covers: no screw or pin can go in there."""
    nodes, probe, result = {node.id: node for node in solid.nodes}, Probe(mesh), []
    tools = {
        key for node in solid.nodes if node.operation == "difference" for key in node.inputs[1:]
    }
    for node in solid.nodes:
        moved = output_matrix(nodes, solid.output, node.id)
        shaped = node.operation == "difference" and moved
        if not shaped or any(within(nodes, tool, node.id) for tool in tools):
            continue
        for cut in (nodes[key] for key in node.inputs[1:]):
            if cut.operation != "cylinder" or cut.size_mm[0] > widest:
                continue
            turn = rotation(cut.rotation_deg)
            line = cut.position_mm + np.outer(np.linspace(0, cut.size_mm[2], 101), turn[:, 2])
            inside = np.flatnonzero(contains(nodes, node.inputs[0], line))
            if not len(inside):
                continue
            # Only an end that leaves its part was meant to be open; a blind hole stays closed.
            for last, tip, sign in ((inside[0], 0, -1), (inside[-1], 100, 1)):
                if last == tip:
                    continue
                own = rotation(node.rotation_deg)
                mouth = moved[0] @ (own @ line[last] + node.position_mm) + moved[1]
                way = moved[0] @ own @ turn[:, 2] * sign
                start = mouth - way * 0.5  # A body that touches the mouth must not be missed.
                room = 0.0 if probe.solid(start) else max(0.0, probe.wall(start, way) - 0.5)
                if room < max(3.0, cut.size_mm[0]):
                    result.append(
                        {
                            "hole": cut.id,
                            "mouth_mm": np.round(mouth, 2).tolist(),
                            "free_space_mm": round(room, 2),
                            "problem": "another body covers this end of the hole: move the hole "
                            "or the body, so that a screw or pin can go in",
                        }
                    )
    return result


def output_matrix(nodes, output, key):
    """How a node's own frame is moved by the groups between it and the finished part."""
    if output == key:
        return np.eye(3), np.zeros(3)
    node = nodes[output]
    for child in node.inputs:
        found = output_matrix(nodes, child, key)
        if found:
            turn = rotation(node.rotation_deg)
            return turn @ found[0], turn @ found[1] + node.position_mm
    return None


def fit_centers(solid, location):
    """The stated place, then its usual misreadings; only the file decides whether one is right."""
    result = [fit_center(solid, location)]
    if location.node and any(location.center_mm):
        for other in ({"center_mm": [0, 0, 0]}, {"node": None}):
            result.append(fit_center(solid, location.model_copy(update=other)))
    return result


def fit_center(solid, location):
    center = np.array(location.center_mm, dtype=float)
    if not location.node:
        return center
    boxes = place(solid.nodes)
    box = boxes[location.node]
    nodes = {node.id: node for node in solid.nodes}
    for node in solid.nodes:
        if node.operation == "difference" and any(
            within(nodes, key, location.node) for key in node.inputs[1:]
        ):
            # A cut usually reaches out of its part; the function is only where both meet.
            low = np.maximum(box[0], boxes[node.inputs[0]][0])
            high = np.minimum(box[1], boxes[node.inputs[0]][1])
            box = (low, high) if (high > low).all() else box
    center = center + (box[0] + box[1]) / 2
    # The box already contains the node's own move; only the groups around it are added.
    for node in solid.nodes:
        if location.node in node.inputs:
            found = output_matrix(nodes, solid.output, node.id)
            if found:
                own = rotation(node.rotation_deg) @ center + node.position_mm
                return found[0] @ own + found[1]
    return center


class Probe:
    """Distances from a point to the walls of the finished mesh, without any ray library."""

    def __init__(self, mesh):
        triangles = np.asarray(mesh.triangles, dtype=float)
        self.origin = triangles[:, 0]
        self.first, self.second = triangles[:, 1] - self.origin, triangles[:, 2] - self.origin

    def hits(self, point, direction):
        p = np.cross(direction, self.second)
        det = np.einsum("ij,ij->i", self.first, p)
        usable = np.abs(det) > 1e-12
        inverse = np.where(usable, 1 / np.where(usable, det, 1), 0)
        offset = point - self.origin
        u = np.einsum("ij,ij->i", offset, p) * inverse
        q = np.cross(offset, self.first)
        v = (q @ direction) * inverse
        distance = np.einsum("ij,ij->i", self.second, q) * inverse
        inside = usable & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (distance > 1e-6)
        found = np.sort(distance[inside])
        # Two triangles sharing the crossed edge are one wall.
        return found[np.insert(np.diff(found) > 1e-5, 0, True)] if len(found) else found

    def wall(self, point, direction):
        found = self.hits(point, direction)
        return float(found[0]) if len(found) else math.inf

    def skin(self, point, direction, inside):
        """To the wall around an opening, or to the outer face of a part that may be hollow."""
        if inside:
            return self.wall(point, direction)
        found = self.hits(point, direction)
        first = 0 if self.solid(point) else 1  # From a bore the ray enters its wall first.
        return float(found[first]) if len(found) > first else math.inf

    def solid(self, point):
        # Skew directions avoid walls and edges parallel to the axes.
        votes = [
            len(self.hits(point, np.array(way) / np.linalg.norm(way))) % 2
            for way in ((0.5377, 0.3151, 0.7821), (-0.4413, 0.8127, 0.3809), (0.713, -0.52, 0.47))
        ]
        return sum(votes) >= 2


def across(axis):
    return [np.eye(3)[index] for index in range(3) if index != axis]


def number(value):
    return round(float(value), 2) if math.isfinite(value) else None


def change(real, wanted, what):
    if not math.isfinite(real):
        return ""
    word = "larger" if wanted > real else "smaller"
    return f": it is {real:.1f} mm, so make {what} {abs(wanted - real):.1f} mm {word}"


def measure_round(probe, center, axis, fit, inside):
    """A round object passes or sits inside (hole), or the part itself is round (peg)."""
    along, (u, v) = np.eye(3)[axis], across(axis)
    angles = np.arange(RAYS) * 2 * math.pi / RAYS
    ways = [math.cos(angle) * u + math.sin(angle) * v for angle in angles]
    for _ in range(4):  # The stated centre may be slightly off; use the real middle.
        for way in (u, v):
            ahead, behind = probe.skin(center, way, inside), probe.skin(center, -way, inside)
            if math.isfinite(ahead) and math.isfinite(behind):
                center = center + way * (ahead - behind) / 2
    slack = 0.1 + 0.005 * fit.size_mm
    low, high = fit.size_mm - slack, fit.size_mm + fit.max_play_mm + slack
    if not inside:
        low, high = fit.size_mm - fit.max_play_mm - slack, fit.size_mm + slack
    widths, held, solid = [], [], []
    for station in np.linspace(-0.49, 0.49, STATIONS) * fit.length_mm:
        point = center + along * station
        distances = np.array([probe.skin(point, way, inside) for way in ways]) * 2
        solid.append(probe.solid(point) if inside else math.isfinite(distances.min()))
        widths.append(distances.min())
        near = (distances <= high) & (inside | (distances >= low))
        held.append(round(float(near.mean()), 2))
    ends = [
        all(
            # A solid end is left once; a bore is open or its closed tip is entered and left.
            len(probe.hits(center + way * fit.size_mm * 0.4 * share, sign * along))
            <= (0 if inside else 2)
            for way in ways[::6]
            for share in (0, 1)
        )
        for sign in (1, -1)
    ]
    measured = {
        "center_mm": np.round(center, 2).tolist(),
        "diameter_mm": None,
        "walls_around": None,
        "open_ends": sum(ends),
    }
    if any(solid) if inside else not all(solid):
        del measured["diameter_mm"], measured["walls_around"], measured["open_ends"]
    if inside and any(solid):
        return measured, "solid material fills the place: the opening does not exist there"
    if not inside and not all(solid):
        return measured, "there is no material along the whole length at this place"
    middle = STATIONS // 2
    measured["diameter_mm"], measured["walls_around"] = number(widths[middle]), held[middle]
    sized = [low <= width <= high for width in widths]
    gripped = [share >= (0.45 if inside else 0.95) for share in held]
    if not sized[middle]:
        return measured, f"the diameter must be {low:.1f} to {high:.1f} mm" + change(
            widths[middle], (low + high) / 2, "the round opening or end"
        )
    if not gripped[middle]:
        return measured, "the walls surround too little of the object to hold it"
    if not all(sized) or not all(gripped):
        return measured, f"the right diameter is shorter than {fit.length_mm:g} mm"
    needed = 2 if fit.kind == "through_hole" else 1
    if sum(ends) < needed:
        return measured, f"{needed} open end(s) needed so that the object can go in"
    return measured, None


def measure_flat(probe, center, axis, fit, inside):
    """A flat object sits between two walls (slot), or the part itself is that flat (tab)."""
    over = np.eye(3)[axis]
    ahead, behind = probe.wall(center, over), probe.wall(center, -over)
    if math.isfinite(ahead) and math.isfinite(behind):
        center = center + over * (ahead - behind) / 2
    low, high = fit.size_mm - 0.1, fit.size_mm + fit.max_play_mm + 0.1
    if not inside:
        low, high = fit.size_mm - fit.max_play_mm - 0.1, fit.size_mm + 0.1
    lines = []
    for way in across(axis):
        gaps = []
        for station in np.linspace(-0.49, 0.49, STATIONS) * fit.length_mm:
            point = center + way * station
            gap = probe.wall(point, over) + probe.wall(point, -over)
            gaps.append(gap if probe.solid(point) != inside else math.nan)
        lines.append(gaps)
    middle = lines[0][STATIONS // 2]
    fitting = [sum(low <= gap <= high for gap in gaps) for gaps in lines]
    entries = sum(
        not len(probe.hits(center, sign * way)) for way in across(axis) for sign in (1, -1)
    )
    name = "gap_mm" if inside else "thickness_mm"
    measured = {
        "center_mm": np.round(center, 2).tolist(),
        name: None if math.isnan(middle) else number(middle),
        "fitting_length_share": max(fitting) / STATIONS,
    }
    if math.isnan(middle):
        return measured, (
            "solid material fills the place: the gap does not exist there"
            if inside
            else "there is no material at this place"
        )
    if not math.isfinite(middle):
        return measured, "there is no wall on both sides of this place"
    if not low <= middle <= high:
        return measured, f"{name[:-3]} must be {low:.1f} to {high:.1f} mm" + change(
            middle, (low + high) / 2, "the free gap" if inside else "the material"
        )
    if max(fitting) < STATIONS:
        return measured, f"the right {name[:-3]} is shorter than {fit.length_mm:g} mm"
    if inside and not entries:
        return measured, "the gap is closed on every side: the object cannot go in"
    return measured, None


def thin_walls(mesh, limit=1.0):
    """Where the finished part is too thin to print well, sampled evenly over its surface."""
    chance = np.random.default_rng(0)  # The same file always gets the same answer.
    faces = chance.choice(len(mesh.faces), 200, p=mesh.area_faces / mesh.area_faces.sum())
    a, b = np.sqrt(chance.random(200)), chance.random(200)
    share = np.stack([1 - a, a * (1 - b), a * b], axis=1)
    points = np.einsum("ij,ijk->ik", share, mesh.triangles[faces])
    probe, inward = Probe(mesh), -mesh.face_normals[faces]
    depth = np.array([probe.wall(p, way) for p, way in zip(points, inward, strict=True)])
    thin = depth < limit
    if thin.mean() <= 0.05:  # Tips and sharp edges are always thin somewhere.
        return None
    return {
        "problem": f"walls thinner than {limit:g} mm on {thin.mean():.0%} of the surface",
        "thinnest_mm": round(float(depth.min()), 2),
        "examples_mm": np.round(points[thin][:3], 1).tolist(),
    }


def measure_stand(mesh, fit):
    """The finished part stands by itself: its weight lies well inside a flat, wide base."""
    from scipy.spatial import ConvexHull

    floor = float(mesh.bounds[0][2])
    flat = (mesh.face_normals[:, 2] < -0.99) & (
        np.abs(mesh.triangles[:, :, 2] - floor).max(axis=1) < 0.05
    )
    measured = {"flat_base_mm2": round(float(mesh.area_faces[flat].sum()), 1)}
    if measured["flat_base_mm2"] < 4:
        return measured, "there is no flat face at the lowest point: cut the bottom flat"
    points = mesh.triangles[flat][:, :, :2].reshape(-1, 2)
    hull = ConvexHull(points)
    outward, offsets = hull.equations[:, :2], hull.equations[:, 2]
    spread = points[hull.vertices] @ outward.T
    width = float((spread.max(axis=0) - spread.min(axis=0)).min())
    margin = float(-(outward @ mesh.center_mass[:2] + offsets).max())
    height = float(mesh.center_mass[2]) - floor
    tilt = math.degrees(math.atan2(margin, max(height, 0.01)))
    measured.update(base_width_mm=round(width, 2), tips_over_at_deg=round(tilt, 1))
    if width < fit.size_mm - 0.1:
        return measured, "the base is too narrow" + change(width, fit.size_mm, "the base")
    if tilt < 8:
        return measured, (
            f"it tips over at {tilt:.0f} degrees: widen the base or move the weight above its "
            "middle, until it stands up to at least 8 degrees"
        )
    return measured, None


def measure_fits(mesh, design, fits):
    """Every ordered function at the place the design names for it, measured in the file."""
    probe, rows = Probe(mesh), []
    places = {item.fit: item for item in design.fit_locations}
    for fit in fits:
        row = {
            "id": fit.id,
            "object": fit.object,
            "ordered": f"{fit.kind} for {fit.size_mm:g} mm, play up to {fit.max_play_mm:g} mm, "
            f"length {fit.length_mm:g} mm",
        }
        location = places.get(fit.id)
        if fit.kind == "stand":
            row["ordered"] = f"stands on a flat base at least {fit.size_mm:g} mm wide"
            row["measured"], problem = measure_stand(mesh, fit)
        elif not location:
            problem = "design.fit_locations does not say where this function is"
        else:
            measure = (
                measure_round if fit.kind in {"through_hole", "blind_hole", "peg"} else measure_flat
            )
            found = [
                measure(
                    probe,
                    center,
                    AXES[location.axis],
                    fit,
                    fit.kind in {"through_hole", "blind_hole", "slot"},
                )
                for center in fit_centers(design.solid, location)
            ]
            row["measured"], problem = next((item for item in found if not item[1]), found[0])
        rows.append({**row, "passed": problem is None, **({"problem": problem} if problem else {})})
    return rows
