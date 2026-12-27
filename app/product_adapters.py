"""Host-owned production bindings. Registration never imports model-supplied code."""

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace
from html import escape
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from app.product_recipes import _pdf, _xlsx

NATIVE = Path(__file__).with_name("native_products.py").resolve()

MEDIA = {
    "html": "text/html",
    "stl": "model/stl",
    "glb": "model/gltf-binary",
    "blend": "application/x-blender",
    "step": "model/step",
    "scad": "text/plain",
    "py": "text/plain",
    "png": "image/png",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "svg": "image/svg+xml",
    "json": "application/json",
}


@dataclass(frozen=True)
class ProductionAdapter:
    id: str
    deliverables: tuple[str, ...]
    outputs: tuple[str, ...]
    builder: Callable
    packages: tuple[str, ...] = ()
    executable: str | None = None
    editable: bool = True
    version: str = "1"
    design_builder: Callable | None = None
    design_outputs: tuple[str, ...] = ()
    design_component: str | None = None

    def probe(self):
        dependencies, missing = {}, []
        for package in self.packages:
            try:
                dependencies[package] = version(package)
            except PackageNotFoundError:
                missing.append(package)
        if self.executable and not shutil.which(self.executable):
            missing.append(self.executable)
        return {
            "available": not missing,
            "version": dependencies.get(self.packages[0])
            if self.packages and not self.executable
            else None
            if self.executable
            else "builtin-recipe-v1",
            "adapter_version": self.version,
            "dependencies": dependencies,
            "missing": missing,
            "reason": "dependency_not_installed" if missing else None,
            "verification": "dependency_detection_only; execution_not_verified",
        }

    def describe(self):
        return {
            "id": self.id,
            "version": self.version,
            "deliverables": list(self.deliverables),
            "outputs": list(self.outputs),
            "editable": self.editable,
            "declarative_design": self.design_builder is not None,
            "design_outputs": list(self.design_outputs),
            "design_component": self.design_component,
        }


ADAPTERS: dict[str, ProductionAdapter] = {}


def register_adapter(adapter):
    if adapter.id in ADAPTERS:
        raise ValueError("Duplicate production adapter")
    ADAPTERS[adapter.id] = adapter


def html_files(product, spec, sandbox):
    from app.tools import build_product

    content, _ = build_product(product)
    return {"original-workbook.html": content.encode()}


def svg_files(product, spec, sandbox):
    dims = spec.dimensions
    content = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480" width="640" height="480">'
        '<rect width="640" height="480" fill="#101b28"/>'
        f'<text x="35" y="45" fill="#eeeeee" font-size="20">{escape(product["title"])}</text>'
        '<rect x="80" y="100" width="480" height="260" rx="8" fill="none" '
        'stroke="#56d9ba" stroke-width="4"/>'
        '<rect x="96" y="116" width="448" height="228" fill="none" stroke="#56d9ba"/>'
        f'<text x="80" y="405" fill="#eeeeee">{dims.width_mm} x {dims.depth_mm} x '
        f"{dims.height_mm} mm; wall {dims.wall_mm} mm</text>"
        '<text x="80" y="435" fill="#aaaaaa">Schematic only; '
        "STL dimensions are authoritative.</text></svg>"
    )
    return {"tray-drawing.svg": content.encode()}


def workflow_files(product, spec, sandbox):
    assignments = [
        {"id": f"field-{i}", "name": f.name, "value": f.value, "type": "string"}
        for i, f in enumerate(spec.workflow_fields)
    ]
    data = {
        "name": product["title"][:100],
        "active": False,
        "settings": {"executionOrder": "v1"},
        "nodes": [
            {
                "id": "manual",
                "name": "Manual start",
                "type": "n8n-nodes-base.manualTrigger",
                "typeVersion": 1,
                "position": [0, 0],
                "parameters": {},
            },
            {
                "id": "fields",
                "name": "Product record",
                "type": "n8n-nodes-base.set",
                "typeVersion": 3.4,
                "position": [240, 0],
                "parameters": {"assignments": {"assignments": assignments}, "options": {}},
            },
        ],
        "connections": {
            "Manual start": {"main": [[{"node": "Product record", "type": "main", "index": 0}]]}
        },
    }
    return {"workflow.n8n.json": json.dumps(data, indent=2).encode()}


def native_files(kind, spec, sandbox):
    dimensions = json.dumps(spec.dimensions.model_dump()).encode()
    sandbox.write("dimensions.json", dimensions)
    if kind == "openscad":
        d = spec.dimensions
        source = (
            f"// Original utility tray. Units: mm.\nw={d.width_mm}; d={d.depth_mm}; "
            f"h={d.height_mm}; t={d.wall_mm};\n"
            "difference(){translate([-w/2,-d/2,0]) cube([w,d,h]);"
            "translate([-w/2+t,-d/2+t,t]) cube([w-2*t,d-2*t,h]);}\n"
        ).encode()
        sandbox.write("tray.scad", source)
        sandbox.run(kind, ["-o", "openscad.stl", "tray.scad"])
        return {
            "tray.scad": source,
            "openscad.stl": sandbox.read("openscad.stl"),
            "dimensions.json": dimensions,
        }
    args = (
        [
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--threads",
            "2",
            "--python",
            str(NATIVE),
            "--",
            "blender",
            "dimensions.json",
        ]
        if kind == "blender"
        else ["-I", str(NATIVE), "cadquery", "dimensions.json"]
    )
    sandbox.run(kind, args)
    names = (
        ("blender.stl", "blender.glb", "tray.blend", "render.png")
        if kind == "blender"
        else ("cadquery.stl", "cadquery.step")
    )
    return {
        **{name: sandbox.read(name) for name in names},
        "generate-" + kind + ".py": NATIVE.read_bytes(),
        "dimensions.json": dimensions,
    }


for adapter in (
    ProductionAdapter("html", ("html",), ("original-workbook.html",), html_files),
    ProductionAdapter(
        "xlsx",
        ("xlsx",),
        ("expense-tracker.xlsx",),
        lambda p, s, w: {"expense-tracker.xlsx": _xlsx(s, p["title"])},
        packages=("openpyxl", "Pillow"),
    ),
    ProductionAdapter(
        "pdf",
        ("pdf",),
        ("workbook.pdf",),
        lambda p, s, w: {"workbook.pdf": _pdf(p)},
        packages=("reportlab", "pypdf"),
        editable=False,
    ),
    ProductionAdapter("svg", ("svg",), ("tray-drawing.svg",), svg_files, packages=("Pillow",)),
    ProductionAdapter("n8n", ("n8n",), ("workflow.n8n.json",), workflow_files),
    ProductionAdapter(
        "openscad",
        ("stl", "scad"),
        ("openscad.stl", "tray.scad", "dimensions.json"),
        lambda p, s, w: native_files("openscad", s, w),
        packages=("trimesh", "Pillow"),
        executable="openscad",
    ),
    ProductionAdapter(
        "cadquery",
        ("stl", "step"),
        ("cadquery.stl", "cadquery.step", "generate-cadquery.py", "dimensions.json"),
        lambda p, s, w: native_files("cadquery", s, w),
        packages=("cadquery", "trimesh", "Pillow"),
    ),
    ProductionAdapter(
        "blender",
        ("stl", "glb", "blend", "png"),
        (
            "blender.stl",
            "blender.glb",
            "tray.blend",
            "render.png",
            "generate-blender.py",
            "dimensions.json",
        ),
        lambda p, s, w: native_files("blender", s, w),
        packages=("trimesh", "Pillow"),
        executable="blender",
        version="3",
    ),
    # Pictures of the finished part; only for described designs, never a product by itself.
    ProductionAdapter(
        "photos",
        ("png",),
        (),
        lambda p, s, w: {},
        packages=("trimesh", "Pillow"),
        executable="blender",
        editable=False,
    ),
):
    from app.dynamic_products import build as build_design
    from app.dynamic_products import outputs as design_outputs

    component = {
        "xlsx": "sheet",
        "svg": "drawing",
        "n8n": "workflow_stages",
        "openscad": "solid",
        "cadquery": "solid",
        "blender": "solid",
        "photos": "solid",
    }.get(adapter.id)
    adapter = replace(
        adapter,
        design_builder=lambda p, s, w, adapter_id=adapter.id: build_design(adapter_id, p, s, w),
        design_outputs=tuple(sorted(design_outputs(adapter.id))),
        design_component=component,
    )
    register_adapter(adapter)
