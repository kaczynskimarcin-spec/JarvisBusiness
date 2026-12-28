"""Deterministic compilers for declarative products; no eval, shell or user code."""

import io
import json
from html import escape
from pathlib import Path

from app.errors import DomainError
from app.product_sandbox import MESH_LIMIT
from app.solid_shapes import RICH, body_source

PHOTOS = ("photo-1.png", "photo-2.png", "photo-3.png", "photo-4.png")
NATIVE = Path(__file__).with_name("native_design.py").resolve()
SCULPTOR = NATIVE.with_name("native_sculpture.py")
BLENDER = ["--background", "--factory-startup", "--disable-autoexec"]
BLENDER += ["--python-exit-code", "1", "--threads", "2", "--python"]


def outputs(adapter):
    return {
        "design.json",
        *{
            "html": ("original-workbook.html",),
            "pdf": ("workbook.pdf",),
            "svg": ("drawing.svg", "graphic-preview.png"),
            "xlsx": ("workbook.xlsx", "sheet-preview.png"),
            "n8n": ("workflow.n8n.json",),
            "openscad": ("openscad.stl", "design.scad", "openscad-preview.png"),
            "cadquery": (
                "cadquery.stl",
                "cadquery.step",
                "generate-cadquery.py",
                "cadquery-preview.png",
            ),
            "photos": PHOTOS,
            "blender": (
                "blender.stl",
                "blender.glb",
                "product.blend",
                "render.png",
                "generate-blender.py",
            ),
        }[adapter],
    }


def formulae(sheet):
    from openpyxl.utils import get_column_letter

    columns = {
        column.key: get_column_letter(index + 1) for index, column in enumerate(sheet.columns)
    }
    result = {}
    for row in range(2, sheet.rows + 2):
        for column in sheet.columns:
            if column.kind != "calculated":
                continue
            left, right = [f"{columns[key]}{row}" for key in column.operands]
            operator = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/"}[
                column.operation
            ]
            expression = f"ROUND({left}{operator}{right},4)"
            if column.operation == "divide":
                expression = f'IF({right}=0,"",{expression})'
            result[f"{columns[column.key]}{row}"] = f'IF(OR({left}="",{right}=""),"",{expression})'
            result[f"{columns[column.key]}{row}"] = "=" + result[f"{columns[column.key]}{row}"]
    return result


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def sheet_files(spec):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from PIL import Image, ImageDraw

    book = Workbook()
    sheet = book.active
    sheet.title = "Product"
    design = spec.design.sheet
    sheet.append([column.label for column in design.columns])
    for cell in sheet[1]:
        cell.data_type = "s"
        cell.font, cell.fill = (
            Font(color="FFFFFF", bold=True),
            PatternFill("solid", fgColor="14665B"),
        )
    for column, item in enumerate(design.columns, 1):
        letter = get_column_letter(column)
        sheet.column_dimensions[letter].width = 22
        if item.kind == "number":
            rule = DataValidation(
                type="decimal", operator="between", formula1="-1000000000", formula2="1000000000"
            )
            rule.showErrorMessage = True
            sheet.add_data_validation(rule)
            rule.add(f"{letter}2:{letter}{design.rows + 1}")
    for address, formula in formulae(design).items():
        sheet[address] = formula
    for row in range(2, design.rows + 2):
        for index, column in enumerate(design.columns, 1):
            sheet.cell(row, index).number_format = "@" if column.kind == "text" else "0.0000"
    sheet.freeze_panes, sheet.auto_filter.ref = (
        "A2",
        f"A1:{get_column_letter(len(design.columns))}{design.rows + 1}",
    )
    buffer = io.BytesIO()
    book.save(buffer)
    image = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(image)
    draw.text((10, 10), "Workbook column projection; formulas not recalculated", fill="black")
    for index, column in enumerate(design.columns):
        y = 40 + index * 32
        draw.rectangle((10, y, 630, y + 28), outline="#14665b")
        draw.text((18, y + 7), column.label + " [" + column.kind + "]", fill="black")
    return {"workbook.xlsx": buffer.getvalue(), "sheet-preview.png": png(image)}


def drawing_files(spec):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(image)
    elements = ['<rect width="640" height="480" fill="#ffffff"/>']
    for item in spec.design.drawing:
        x, y = item.x, item.y
        x1, y1 = min(640, x + item.width), min(480, y + item.height)
        if item.kind in {"rectangle", "ellipse"}:
            getattr(draw, item.kind)((x, y, x1, y1), fill=item.color)
            if item.kind == "rectangle":
                elements.append(
                    f'<rect x="{x}" y="{y}" width="{x1 - x}" height="{y1 - y}" '
                    f'fill="{item.color}"/>'
                )
            else:
                elements.append(
                    f'<ellipse cx="{(x + x1) / 2}" cy="{(y + y1) / 2}" '
                    f'rx="{(x1 - x) / 2}" ry="{(y1 - y) / 2}" fill="{item.color}"/>'
                )
        elif item.kind == "line":
            draw.line((x, y, x1, y1), fill=item.color, width=2)
            elements.append(
                f'<line x1="{x}" y1="{y}" x2="{x1}" y2="{y1}" '
                f'stroke="{item.color}" stroke-width="2"/>'
            )
        else:
            draw.text((x, y), item.text, fill=item.color)
            elements.append(
                f'<text x="{x}" y="{y + 10}" fill="{item.color}" '
                f'font-size="10">{escape(item.text)}</text>'
            )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480">'
        + "".join(elements)
        + "</svg>"
    )
    return {"drawing.svg": svg.encode(), "graphic-preview.png": png(image)}


def workflow_files(spec, title):
    stages = spec.design.workflow_stages
    nodes = [
        {
            "id": "manual",
            "name": "Manual start",
            "type": "n8n-nodes-base.manualTrigger",
            "typeVersion": 1,
            "position": [0, 0],
            "parameters": {},
        }
    ]
    connections = {}
    for index, stage in enumerate(stages, 1):
        name = f"Record {index}"
        connections[nodes[-1]["name"]] = {"main": [[{"node": name, "type": "main", "index": 0}]]}
        nodes.append(
            {
                "id": f"record-{index}",
                "name": name,
                "type": "n8n-nodes-base.set",
                "typeVersion": 3.4,
                "position": [index * 200, 0],
                "parameters": {
                    "assignments": {
                        "assignments": [
                            {
                                "id": f"field-{i}",
                                "name": item.name,
                                "value": item.value,
                                "type": "string",
                            }
                            for i, item in enumerate(stage.fields)
                        ]
                    },
                    "options": {},
                },
            }
        )
    return {
        "workflow.n8n.json": json.dumps(
            {
                "name": title[:100],
                "active": False,
                "settings": {"executionOrder": "v1"},
                "nodes": nodes,
                "connections": connections,
            },
            indent=2,
        ).encode()
    }


def scad(design):
    if design.sculpture:
        return (
            b"// Sculpted in Blender and cut exactly; keep openscad.stl next to this file. "
            b'Units: mm.\nimport("openscad.stl");'
        )
    return csg(design.nodes, design.output)


def csg(nodes, output):
    modules = []
    for node in nodes:
        if node.operation == "box":
            w, d, h = node.size_mm
            body = f"translate([-{w / 2},-{d / 2},0]) cube([{w},{d},{h}]);"
        elif node.operation == "sphere":
            body = f"sphere(d={node.size_mm[0]},$fn=32);"
        elif node.operation == "cylinder":
            body = f"cylinder(d={node.size_mm[0]},h={node.size_mm[2]},$fn=32);"
        elif node.operation == "cone":
            body = (
                f"cylinder(d1={node.size_mm[0]},d2={node.size_mm[1]},h={node.size_mm[2]},$fn=32);"
            )
        elif node.operation in RICH:
            body = body_source(node)
        else:
            body = (
                node.operation + "(){" + "".join("node_" + key + "();" for key in node.inputs) + "}"
            )
        modules.append(
            f"module node_{node.id}(){{translate({json.dumps(node.position_mm)}) "
            f"rotate({json.dumps(node.rotation_deg)}){{{body}}}}}"
        )
    return (
        "// Trusted declarative CSG compiler. Units: mm.\n"
        + "\n".join(modules)
        + f"\nnode_{output}();"
    ).encode()


def sculpted(steps, sandbox):
    sandbox.write("plan.json", json.dumps(steps).encode())
    sandbox.run("blender", [*BLENDER, str(SCULPTOR), "--", "plan.json"], timeout=300)
    return sandbox.read("sculpted.stl")


def joined(nodes, output, sandbox, sculpture=None):
    """OpenSCAD or Blender makes every single body; Manifold joins them in seconds."""
    import manifold3d as manifold
    import numpy as np
    import trimesh

    from app.design_geometry import rotation
    from app.solid_shapes import PRIMITIVES, REPEATED, moves

    def moved(body, turn, shift):
        return body.transform(np.column_stack([turn, shift]))

    def closed(data):
        mesh = trimesh.load(io.BytesIO(data), file_type="stl")
        mesh.merge_vertices()
        body = manifold.Manifold(manifold.Mesh(mesh.vertices.astype("f4"), mesh.faces.astype("u4")))
        if body.status() != manifold.Error.NoError:
            raise ValueError("body_not_closed")
        return body

    kinds, made = manifold.OpType, {}
    joins = {"union": kinds.Add, "difference": kinds.Subtract, "intersection": kinds.Intersect}
    for node in nodes:
        parts = [made[key] for key in node.inputs]
        if node.operation == "sculpture":
            body = closed(sculpted(sculpture, sandbox))
        elif node.operation in PRIMITIVES:  # Its own source already places it.
            sandbox.write("body.scad", csg([node], node.id))
            sandbox.run("openscad", ["-o", "body.stl", "body.scad"], timeout=60)
            made[node.id] = closed(sandbox.read("body.stl"))
            continue
        elif node.operation in REPEATED:
            copies = [moved(parts[0], turn, shift) for turn, shift in moves(node)]
            body = manifold.Manifold.batch_boolean(copies, kinds.Add)
        elif node.operation == "hull":
            body = manifold.Manifold.batch_hull(parts)
        else:
            body = manifold.Manifold.batch_boolean(parts, joins[node.operation])
        made[node.id] = moved(body, rotation(node.rotation_deg), node.position_mm)
    result = made[output].to_mesh()
    data = trimesh.Trimesh(result.vert_properties[:, :3], result.tri_verts).export(file_type="stl")
    if not trimesh.load(io.BytesIO(data), file_type="stl").is_watertight:
        raise ValueError("mesh_not_closed")
    return data


def solid_mesh(nodes, output, sandbox):
    from app.design_geometry import within

    by_id = {node.id: node for node in nodes}
    used = [node for node in nodes if within(by_id, output, node.id)]
    try:
        return joined(used, output, sandbox)
    except Exception:  # The slow exact way still makes what the fast one cannot.
        sandbox.write("body.scad", csg(used, output))
        sandbox.run("openscad", ["-o", "body.stl", "body.scad"], timeout=600)
        return sandbox.read("body.stl")


def compiled(solid, sandbox):
    """The finished mesh: exact pieces from OpenSCAD and, when ordered, a sculpture around them."""
    if not solid.sculpture:
        return solid_mesh(solid.nodes, solid.output, sandbox)
    from app.design_geometry import within
    from app.sculpture import plan

    steps, pieces = plan(solid)
    alone = {"operation": "sculpture", "position_mm": [0, 0, 0], "rotation_deg": [0, 0, 0]}
    by_id = {node.id: node for node in solid.nodes}
    used = [node for node in solid.nodes if within(by_id, solid.output, node.id)]
    try:
        return joined(used, solid.output, sandbox, {**steps, "tree": alone})
    except Exception:  # Blender's own joining is less exact, but it takes any body.
        pass
    for number, key in enumerate(pieces, 1):
        sandbox.write(f"piece-{number}.stl", solid_mesh(solid.nodes, key, sandbox))
    return sculpted(steps, sandbox)


def close_up(solid):
    """Where the last photograph looks: the details of a sculpture, in the finished part."""
    from app.design_geometry import output_matrix, rotation
    from app.sculpture import details

    found = details(solid.sculpture) if solid.sculpture else None
    node = next((node for node in solid.nodes if node.operation == "sculpture"), None)
    moved = found and output_matrix({item.id: item for item in solid.nodes}, solid.output, node.id)
    if not moved:
        return None
    turn = moved[0] @ rotation(node.rotation_deg)
    return {
        "at": (turn @ found["at"] + moved[0] @ node.position_mm + moved[1]).tolist(),
        "way": (turn @ found["way"]).tolist(),
        "reach": found["reach"],
    }


def mesh_preview(data):
    import trimesh
    from PIL import Image, ImageDraw

    mesh = trimesh.load(io.BytesIO(data), file_type="stl", force="mesh", process=True)
    if len(mesh.faces) > MESH_LIMIT:
        raise DomainError("design_mesh_complexity_exceeded", 422)
    image = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(image)
    draw.text((8, 8), "Actual STL projections: XY / XZ; not a photorealistic render", fill="black")
    for offset, axes in ((0, (0, 1)), (320, (0, 2))):
        points = mesh.vertices[:, axes]
        low, high = points.min(axis=0), points.max(axis=0)
        scale = 280 / max(float((high - low).max()), 0.001)
        points = (points - low) * scale
        for face in mesh.faces:
            coords = [
                (offset + 18 + float(points[index][0]), 440 - float(points[index][1]))
                for index in face
            ]
            draw.polygon(coords, outline="#14665b")
    return png(image)


def with_ordered_text(product, spec):
    """Ordered wording that the Creator left out is printed by the host, never paid for twice."""
    written = [product["title"], product["description"], product["usage_instructions"]]
    written += [section[key] for section in product["sections"] for key in ("heading", "body")]
    words = " ".join(" ".join(written).split())
    ordered = spec.design_brief.checks.required_text
    if missing := [text for text in ordered if " ".join(text.split()) not in words]:
        details = {"heading": "Product details", "body": " · ".join(missing)}
        return {**product, "sections": [*product["sections"], details]}
    return product


def build(adapter, product, spec, sandbox):
    if spec.design is None:
        raise DomainError("dynamic_design_required", 422)
    design = spec.design.model_dump(mode="json")
    common = {"design.json": json.dumps(design, sort_keys=True).encode()}
    if adapter == "xlsx":
        produced = sheet_files(spec)
    elif adapter == "svg":
        produced = drawing_files(spec)
    elif adapter == "n8n":
        produced = workflow_files(spec, product["title"])
    elif adapter in {"html", "pdf"}:
        from app.product_recipes import _pdf
        from app.tools import build_product

        product = with_ordered_text(product, spec)
        produced = (
            {"workbook.pdf": _pdf(product)}
            if adapter == "pdf"
            else {"original-workbook.html": build_product(product)[0].encode()}
        )
    else:
        sandbox.write("design.json", common["design.json"])
        if adapter != "cadquery":  # The part is built once; every tool then presents this file.
            source = scad(spec.design.solid)
            sandbox.write("design.scad", source)
            key = spec.design.solid.model_dump_json()
            if key not in sandbox.shared:
                sandbox.shared[key] = compiled(spec.design.solid, sandbox)
            sandbox.write("openscad.stl", sandbox.shared[key])
        if adapter == "openscad":
            produced = {"design.scad": source, "openscad.stl": sandbox.read("openscad.stl")}
        else:
            args = (
                [*BLENDER, str(NATIVE), "--", adapter, "openscad.stl"]
                if adapter != "cadquery"
                else ["-I", str(NATIVE), "cadquery", "design.json"]
            )
            if adapter == "photos" and (focus := close_up(spec.design.solid)):
                sandbox.write("focus.json", json.dumps(focus).encode())
            sandbox.run("cadquery" if adapter == "cadquery" else "blender", args, timeout=600)
            names = {
                "blender": ("blender.stl", "blender.glb", "render.png"),
                "photos": PHOTOS,
                "cadquery": ("cadquery.stl", "cadquery.step"),
            }[adapter]
            produced = {name: sandbox.read(name) for name in names}
            if adapter == "blender":
                produced["product.blend"] = sandbox.read("tray.blend")
            if adapter != "photos":
                produced["generate-" + adapter + ".py"] = NATIVE.read_bytes()
        if adapter in {"openscad", "cadquery"}:
            produced[adapter + "-preview.png"] = mesh_preview(produced[adapter + ".stl"])
    return {**produced, **common}
