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


def blender_design(design):
    import bpy
    from mathutils import Matrix, Vector

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    objects = {}
    for node in design["nodes"]:
        op, size = node["operation"], node["size_mm"]
        if op == "box":
            bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, size[2] / 2))
            obj = bpy.context.object
            obj.dimensions = size
        elif op == "sphere":
            bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=size[0] / 2)
            obj = bpy.context.object
        elif op in {"cylinder", "cone"}:
            bpy.ops.mesh.primitive_cone_add(
                vertices=32,
                radius1=size[0] / 2,
                radius2=size[1 if op == "cone" else 0] / 2,
                depth=size[2],
                location=(0, 0, size[2] / 2),
            )
            obj = bpy.context.object
        else:
            source = objects[node["inputs"][0]]
            obj = source.copy()
            obj.data = source.data.copy()
            bpy.context.collection.objects.link(obj)
            for key in node["inputs"][1:]:
                bpy.context.view_layer.objects.active = obj
                modifier = obj.modifiers.new("Bounded CSG", "BOOLEAN")
                modifier.operation = {
                    "union": "UNION",
                    "difference": "DIFFERENCE",
                    "intersection": "INTERSECT",
                }[op]
                modifier.solver = "EXACT"
                modifier.object = objects[key]
                bpy.ops.object.modifier_apply(modifier=modifier.name)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        obj.rotation_euler = [math.radians(angle) for angle in node["rotation_deg"]]
        obj.location = node["position_mm"]
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        obj.name = node["id"]
        objects[node["id"]] = obj
    final = objects[design["output"]]
    for obj in objects.values():
        obj.hide_render = obj != final
    bpy.ops.object.select_all(action="DESELECT")
    final.select_set(True)
    bpy.context.view_layer.objects.active = final
    if bpy.app.version >= (4, 0, 0):
        bpy.ops.wm.stl_export(
            filepath=str(Path("blender.stl").resolve()), export_selected_objects=True
        )
    else:
        bpy.ops.export_mesh.stl(filepath=str(Path("blender.stl").resolve()), use_selection=True)
    points = [final.matrix_world @ Vector(corner) for corner in final.bound_box]
    center = sum(points, Vector()) / len(points)
    scale = max((point - center).length for point in points) * 2
    if not math.isfinite(scale) or scale <= 0 or scale > 2000:
        raise ValueError("Invalid render bounds")
    material = bpy.data.materials.new("Original product")
    material.diffuse_color = (0.08, 0.6, 0.48, 1)
    final.data.materials.append(material)
    original = final.matrix_world.copy()
    try:
        final.matrix_world = Matrix.Scale(0.001, 4) @ original
        bpy.ops.export_scene.gltf(
            filepath=str(Path("blender.glb").resolve()),
            export_format="GLB",
            use_selection=True,
            export_animations=False,
            export_cameras=False,
            export_lights=False,
        )
    finally:
        final.matrix_world = original
    bpy.ops.object.camera_add(location=center + Vector((1.2, -1.6, 1.4)) * scale)
    camera = bpy.context.object
    camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.type, camera.data.ortho_scale = "ORTHO", scale * 1.6
    scene = bpy.context.scene
    scene.camera = camera
    scene.unit_settings.system, scene.unit_settings.scale_length = "METRIC", 0.001
    scene.render.engine = "CYCLES"
    scene.cycles.device, scene.cycles.samples, scene.cycles.use_denoising = "CPU", 12, False
    scene.render.threads_mode, scene.render.threads = "FIXED", 2
    scene.render.resolution_x, scene.render.resolution_y = 640, 480
    scene.render.resolution_percentage = 100
    scene.world.color = (0.15, 0.15, 0.15)
    bpy.ops.object.light_add(type="AREA", location=center + Vector((0, -1, 2)) * scale)
    lamp = bpy.context.object
    lamp.data.energy, lamp.data.size = 50000, scale
    lamp.rotation_euler = (center - lamp.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.image_settings.file_format, scene.render.filepath = (
        "PNG",
        str(Path("render.png").resolve()),
    )
    bpy.ops.wm.save_as_mainfile(filepath=str(Path("tray.blend").resolve()), compress=True)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    kind, path = args
    design = json.loads(Path(path).read_text())
    design = design.get("solid") or design
    {"cadquery": cadquery_design, "blender": blender_design}[kind](design)
