"""Trusted recipe entry point, invoked in an empty temporary working directory."""

import json
import math
import sys
from pathlib import Path


def cadquery_tray(data):
    import cadquery as cq

    w, d, h, t = (data[key] for key in ("width_mm", "depth_mm", "height_mm", "wall_mm"))
    outer = cq.Workplane("XY").box(w, d, h, centered=(True, True, False))
    cavity = (
        cq.Workplane("XY")
        .workplane(offset=t)
        .box(w - 2 * t, d - 2 * t, h, centered=(True, True, False))
    )
    model = outer.cut(cavity)
    if not model.val().isValid() or model.val().Volume() <= 0:
        raise ValueError("Invalid CAD solid")
    cq.exporters.export(model, "cadquery.stl", tolerance=0.05, angularTolerance=0.1)
    cq.exporters.export(model, "cadquery.step")


def blender_tray(data):
    import bmesh
    import bpy
    from mathutils import Matrix, Vector

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    w, d, h, t = (data[key] for key in ("width_mm", "depth_mm", "height_mm", "wall_mm"))
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 0.001
    # One closed manifold mesh, eight top/bottom outer/inner corners.
    rings = [
        (-w / 2, -d / 2, w / 2, d / 2, 0),
        (-w / 2, -d / 2, w / 2, d / 2, h),
        (-w / 2 + t, -d / 2 + t, w / 2 - t, d / 2 - t, h),
        (-w / 2 + t, -d / 2 + t, w / 2 - t, d / 2 - t, t),
    ]
    vertices = []
    for x0, y0, x1, y1, z in rings:
        vertices += [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]
    faces = [(3, 2, 1, 0), (12, 13, 14, 15)]
    for lower, upper in [(0, 4), (4, 8), (8, 12)]:
        for i in range(4):
            n = (i + 1) % 4
            faces.append((lower + i, lower + n, upper + n, upper + i))
    mesh = bpy.data.meshes.new("Utility tray")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Utility tray (mm)", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    # Recalculate coherent outside normals, including the inner cavity.
    editable = bmesh.new()
    editable.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(editable, faces=list(editable.faces))
    editable.to_mesh(mesh)
    editable.free()
    if bpy.app.version >= (4, 0, 0):
        bpy.ops.wm.stl_export(
            filepath=str(Path("blender.stl").resolve()), export_selected_objects=True
        )
    else:
        bpy.ops.export_mesh.stl(filepath=str(Path("blender.stl").resolve()), use_selection=True)
    material = bpy.data.materials.new("Teal polymer")
    material.diffuse_color = (0.05, 0.55, 0.47, 1)
    obj.data.materials.append(material)
    # glTF uses meters regardless of Blender's UI unit display; STL stays in mm.
    original = obj.matrix_world.copy()
    try:
        obj.matrix_world = Matrix.Scale(0.001, 4) @ original
        bpy.ops.export_scene.gltf(
            filepath=str(Path("blender.glb").resolve()),
            export_format="GLB",
            use_selection=True,
            export_animations=False,
            export_cameras=False,
            export_lights=False,
        )
    finally:
        obj.matrix_world = original
    scale = max(w, d, h)
    bpy.ops.object.camera_add(location=(scale * 1.15, -scale * 1.5, scale * 1.3))
    camera = bpy.context.object
    camera.rotation_euler = (
        (Vector((0, 0, h / 3)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    )
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = scale * 1.7
    scene = bpy.context.scene
    scene.camera = camera
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 12
    scene.cycles.use_denoising = False  # Debian CPU build does not ship OpenImageDenoise.
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 2
    scene.render.resolution_x, scene.render.resolution_y = 640, 480
    scene.render.resolution_percentage = 100
    scene.world.color = (0.12, 0.12, 0.12)
    for location, power in [((0, -scale, scale * 2), 50000), ((scale, scale, scale), 30000)]:
        bpy.ops.object.light_add(type="AREA", location=location)
        lamp = bpy.context.object
        lamp.data.energy = power
        lamp.data.size = scale
        lamp.rotation_euler = (
            (Vector((0, 0, h / 2)) - lamp.location).to_track_quat("-Z", "Y").to_euler()
        )
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(Path("render.png").resolve())
    bpy.ops.wm.save_as_mainfile(filepath=str(Path("tray.blend").resolve()), compress=True)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    # Blender consumes its own arguments before --.
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    kind, input_file = args
    dimensions = json.loads(Path(input_file).read_text())
    if not all(math.isfinite(float(value)) for value in dimensions.values()):
        raise ValueError("Nonfinite dimension")
    {"cadquery": cadquery_tray, "blender": blender_tray}[kind](dimensions)
