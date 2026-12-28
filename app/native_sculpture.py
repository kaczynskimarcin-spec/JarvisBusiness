"""Trusted Blender script: carries out a host-made plan of numbers, never model source."""

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector, noise

FACES = 130000  # The host checks files of up to 150000 triangles.


def add_mesh(points, faces):
    data = bpy.data.meshes.new("Body")
    data.from_pydata(points.tolist(), [], faces.tolist())
    body = bpy.data.objects.new("Body", data)
    bpy.context.collection.objects.link(body)
    return body


def change(body, kind, **settings):
    bpy.context.view_layer.objects.active = body
    step = body.modifiers.new("Step", kind)
    for name, value in settings.items():
        setattr(step, name, value)
    bpy.ops.object.modifier_apply(modifier=step.name)


def read(body, name):
    values = np.empty(len(body.data.vertices) * 3)
    body.data.vertices.foreach_get(name, values)
    return values.reshape(-1, 3)


def push(body, distance):
    points = read(body, "co") + read(body, "normal") * distance[:, None]
    body.data.vertices.foreach_set("co", points.ravel())
    body.data.update()


def balls(lines):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1)
    ball = bpy.context.object
    unit = read(ball, "co")
    faces = np.array([face.vertices for face in ball.data.polygons])
    bpy.data.objects.remove(ball)
    every = np.vstack(lines)
    thin, flat = every[:, 4:7], every[:, 7]
    pressed = (unit @ thin.T).T * (flat - 1)[:, None]
    unit = unit[None] + pressed[:, :, None] * thin[:, None]
    points = (unit * every[:, None, 3:4] + every[:, None, :3]).reshape(-1, 3)
    first = np.arange(len(every))[:, None, None] * unit.shape[1]
    return points, (faces[None] + first).reshape(-1, 3)


def pattern(kind, points, size):
    """Height of the surface between about -1 and 1."""
    if kind == "scales":
        middle = (points[:, :2].min(axis=0) + points[:, :2].max(axis=0)) / 2
        x, y = (points[:, :2] - middle).T
        around = max(6, round(2 * math.pi * np.hypot(x, y).mean() / size))
        row = np.floor(points[:, 2] / size)
        across = (np.arctan2(y, x) / (2 * math.pi) * around + row % 2 / 2) % 1 - 0.5
        up = points[:, 2] / size - row
        return 1 - 2 * np.clip(up + 2 * across**2, 0, 1)
    stretch = {"rough": 1, "hair": 5, "wood": 12}[kind]
    places = points / [size, size, size * stretch]
    height = np.array(
        [
            noise.noise(place) + noise.noise(place * 2.1) / 2
            for place in map(Vector, places.tolist())
        ]
    )
    return 1 - 4 * np.abs(height) if kind == "wood" else height * 1.5


def sculpt(plan):
    points, faces = balls(plan["limbs"])
    extent = float(np.ptp(points, axis=0).max())
    fine = min(max(extent / 300, 0.25), 2.0)
    body = add_mesh(points, faces)
    # Melting works on a coarse skin, chiselling on a fine one.
    change(body, "REMESH", mode="VOXEL", voxel_size=max(extent / 100, 0.6))
    if plan["softness"] > 0:
        change(body, "SMOOTH", factor=0.5, iterations=max(1, round(plan["softness"] * 30)))
    change(body, "REMESH", mode="VOXEL", voxel_size=fine)
    change(body, "SMOOTH", factor=0.5, iterations=12)
    calm = np.ones(len(body.data.vertices))  # A surface never hides a chiselled detail.
    # Every stroke is measured on the untouched skin, so a pupil lands on its raised eye.
    points = read(body, "co")
    skins = [
        [np.array(body.closest_point_on_mesh(Vector(place[:3]))[1]) for place in mark["line"]]
        for mark in plan["marks"]
    ]
    for mark, places in zip(plan["marks"], skins, strict=True):
        near = np.full(len(calm), 9.0)
        for skin, (*_, radius) in zip(places, mark["line"], strict=True):
            some = np.flatnonzero((np.abs(points - skin) < 3 * radius).all(axis=1))
            away = np.linalg.norm(points[some] - skin, axis=1) / radius
            near[some] = np.minimum(near[some], away)
        slope = 1 / (1 + near**10) if mark["crisp"] else np.exp(-1.5 * near**2)
        push(body, mark["depth_mm"] * slope)
        calm = np.minimum(calm, np.clip((near - 1) / 2, 0, 1))
    if plan["surface"] != "none":
        height = pattern(plan["surface"], read(body, "co"), plan["surface_size_mm"])
        push(body, height * calm * plan["surface_mm"])
    change(body, "REMESH", mode="VOXEL", voxel_size=fine)  # Deep marks may fold the skin.
    change(body, "DECIMATE", ratio=min(1, FACES / (2 * len(body.data.polygons))))
    return body


def load(path):
    bpy.ops.object.select_all(action="DESELECT")
    if bpy.app.version >= (4, 0, 0):
        bpy.ops.wm.stl_import(filepath=str(Path(path).resolve()))
    else:
        bpy.ops.import_mesh.stl(filepath=str(Path(path).resolve()))
    return bpy.context.object


def make(step, plan):
    if "piece" in step:
        return load(step["piece"])
    if step["operation"] == "sculpture":
        body = sculpt(plan)
    else:
        body, *others = [make(child, plan) for child in step["inputs"]]
        for other in others:
            change(
                body,
                "BOOLEAN",
                operation={"intersection": "INTERSECT"}.get(
                    step["operation"], step["operation"].upper()
                ),
                solver="EXACT",
                object=other,
            )
            bpy.data.objects.remove(other)
    move = Matrix.Translation(step["position_mm"])
    for axis, degrees in zip("ZYX", reversed(step["rotation_deg"]), strict=True):
        move = move @ Matrix.Rotation(math.radians(degrees), 4, axis)
    body.data.transform(move)
    return body


if __name__ == "__main__":
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    order = json.loads(Path(sys.argv[-1]).read_text())
    part = make(order["tree"], order)
    change(part, "TRIANGULATE")
    bpy.ops.object.select_all(action="DESELECT")
    part.select_set(True)
    target = str(Path("sculpted.stl").resolve())
    if bpy.app.version >= (4, 0, 0):
        bpy.ops.wm.stl_export(filepath=target, export_selected_objects=True)
    else:
        bpy.ops.export_mesh.stl(filepath=target, use_selection=True)
