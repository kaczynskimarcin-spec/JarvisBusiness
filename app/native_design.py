"""Trusted CAD interpreter. Input is validated declarative data, never Python source."""

import json
import math
import sys
from pathlib import Path


def cadquery_design(design):
    import cadquery as cq

    solids = {}
    for node in design["nodes"]:
        op, size = node["operation"], node["size_mm"]
        if op == "box":
            shape = cq.Workplane("XY").box(*size, centered=(True, True, False))
        elif op == "cylinder":
            shape = cq.Workplane("XY").cylinder(size[2], size[0] / 2, centered=(True, True, False))
        elif op == "sphere":
            shape = cq.Workplane("XY").sphere(size[0] / 2)
        elif op == "cone":
            shape = (
                cq.Workplane("XY").cylinder(size[2], size[0] / 2, centered=(True, True, False))
                if size[0] == size[1]
                else cq.Workplane("XY").newObject(
                    [cq.Solid.makeCone(size[0] / 2, size[1] / 2, size[2])]
                )
            )
        else:
            shape = solids[node["inputs"][0]]
            for key in node["inputs"][1:]:
                shape = {
                    "union": shape.union,
                    "difference": shape.cut,
                    "intersection": shape.intersect,
                }[op](solids[key])
        for axis, angle in zip(
            ((1, 0, 0), (0, 1, 0), (0, 0, 1)), node["rotation_deg"], strict=True
        ):
            shape = shape.rotate((0, 0, 0), axis, angle)
        solids[node["id"]] = shape.translate(tuple(node["position_mm"]))
    shape = solids[design["output"]]
    if not shape.val().isValid() or shape.val().Volume() <= 0:
        raise ValueError("Invalid resulting solid")
    cq.exporters.export(shape, "cadquery.stl", tolerance=0.1, angularTolerance=0.2)
    cq.exporters.export(shape, "cadquery.step")


def load_part(path):
    """The finished file itself is presented, so a picture can never show another shape."""
    import bpy

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    if bpy.app.version >= (4, 0, 0):
        bpy.ops.wm.stl_import(filepath=str(Path(path).resolve()))
    else:
        bpy.ops.import_mesh.stl(filepath=str(Path(path).resolve()))
    part = bpy.context.object
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=0.0001)
    bpy.ops.object.mode_set(mode="OBJECT")
    part.name = "Original product"
    return part


def surface(name, color, roughness):
    import bpy

    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    return material


def studio(part):
    """A light table with three soft lamps, all scaled to the part."""
    import bpy
    from mathutils import Vector

    points = [part.matrix_world @ Vector(corner) for corner in part.bound_box]
    center = sum(points, Vector()) / len(points)
    reach = max((point - center).length for point in points)
    if not math.isfinite(reach) or reach <= 0 or reach > 2000:
        raise ValueError("Invalid render bounds")
    if hasattr(part.data, "use_auto_smooth"):  # Round faces look round, edges stay crisp.
        bpy.ops.object.shade_smooth()
        part.data.use_auto_smooth = True
        part.data.auto_smooth_angle = math.radians(30)
    part.data.materials.clear()
    part.data.materials.append(surface("Printed plastic", (0.62, 0.33, 0.17), 0.5))
    bpy.ops.mesh.primitive_plane_add(
        size=reach * 60, location=(center.x, center.y, min(point.z for point in points))
    )
    bpy.context.object.data.materials.append(surface("Table", (0.85, 0.85, 0.83), 0.7))
    for way, power, size in (
        ((-1, -1, 1.5), 110, 2.5),
        ((1.5, -0.6, 0.8), 40, 3),
        ((0.3, 1.5, 1.2), 55, 2),
    ):
        bpy.ops.object.light_add(type="AREA", location=center + Vector(way) * reach * 3)
        lamp = bpy.context.object
        lamp.data.energy, lamp.data.size = power * reach * reach, reach * size
        lamp.rotation_euler = (center - lamp.location).to_track_quat("-Z", "Y").to_euler()
    scene = bpy.context.scene
    scene.unit_settings.system, scene.unit_settings.scale_length = "METRIC", 0.001
    scene.render.engine, scene.view_settings.view_transform = "CYCLES", "Filmic"
    scene.view_settings.look = "High Contrast"
    scene.cycles.device, scene.cycles.samples = "CPU", 20
    scene.cycles.use_denoising, scene.cycles.max_bounces = False, 3
    scene.render.threads_mode, scene.render.threads = "FIXED", 2
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.world.use_nodes = True
    sky = scene.world.node_tree.nodes["Background"].inputs
    sky[0].default_value, sky[1].default_value = (0.9, 0.95, 1, 1), 0.4
    return center, reach


def picture(name, center, reach, way, size, part=None):
    import bpy
    from mathutils import Vector

    bpy.ops.object.camera_add(location=center + Vector(way).normalized() * reach * 5.2)
    camera, scene = bpy.context.object, bpy.context.scene
    camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens, camera.data.clip_end = 70, reach * 100
    scene.camera = camera
    scene.render.resolution_x, scene.render.resolution_y = size
    if part:  # The whole part fills the picture, with a little air around it.
        bpy.context.view_layer.update()
        seen = [
            axis
            for corner in list(part.data.vertices)[::20]
            for axis in part.matrix_world @ corner.co
        ]
        place, _ = camera.camera_fit_coords(bpy.context.evaluated_depsgraph_get(), seen)
        camera.location = place + (place - center) * 0.12
    scene.render.filepath = str(Path(name).resolve())
    bpy.ops.render.render(write_still=True)


def product_photos(path):
    from mathutils import Vector

    part = load_part(path)
    center, reach = studio(part)
    picture("photo-1.png", center, reach, (1.1, -1.7, 1.1), (800, 600), part)
    picture("photo-2.png", center, reach, (-1.6, 1.2, 0.7), (800, 600), part)
    picture("photo-3.png", center, reach, (0, -1, 0.12), (800, 600), part)
    focus = Path("focus.json")
    if focus.is_file():
        near = json.loads(focus.read_text())
        way = (near["way"][0] + 0.25, near["way"][1], near["way"][2] + 0.15)
        near = Vector(near["at"]), max(near["reach"], reach / 5), way
    else:  # Without a sculpture the upper part from the front.
        near = center + Vector((0, 0, reach * 0.3)), reach / 2, (0.5, -1, 0.35)
    picture("photo-4.png", *near, (800, 600))


def blender_files(path):
    import bpy
    from mathutils import Matrix

    part = load_part(path)
    part.select_set(True)
    if bpy.app.version >= (4, 0, 0):
        bpy.ops.wm.stl_export(
            filepath=str(Path("blender.stl").resolve()), export_selected_objects=True
        )
    else:
        bpy.ops.export_mesh.stl(filepath=str(Path("blender.stl").resolve()), use_selection=True)
    original = part.matrix_world.copy()
    try:
        # glTF uses meters; the STL stays in mm.
        part.matrix_world = Matrix.Scale(0.001, 4) @ original
        bpy.ops.export_scene.gltf(
            filepath=str(Path("blender.glb").resolve()),
            export_format="GLB",
            use_selection=True,
            export_animations=False,
            export_cameras=False,
            export_lights=False,
            export_normals=False,  # Flat ones triple the file; viewers make the same themselves.
        )
    finally:
        part.matrix_world = original
    center, reach = studio(part)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path("tray.blend").resolve()), compress=True)
    picture("render.png", center, reach, (1.1, -1.7, 1.1), (640, 480))


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    kind, path = args
    if kind == "cadquery":
        design = json.loads(Path(path).read_text())
        cadquery_design(design.get("solid") or design)
    else:
        {"blender": blender_files, "photos": product_photos}[kind](path)
