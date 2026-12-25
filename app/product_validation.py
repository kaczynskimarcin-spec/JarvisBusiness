"""Independent, repeatable validation of actual bytes, never of model claims."""

import hashlib
import io
import json
import math
import xml.etree.ElementTree as ET
import zipfile


def validate_workflow(data):
    if set(data) - {"name", "nodes", "connections", "active", "settings", "pinData"}:
        raise ValueError("Unsupported workflow fields")
    nodes = data["nodes"]
    if data["active"] is not False or len(nodes) != 2 or data.get("pinData"):
        raise ValueError("Only inactive, bounded manual workflows supported")
    if [n["type"] for n in nodes] != ["n8n-nodes-base.manualTrigger", "n8n-nodes-base.set"]:
        raise ValueError("Unsafe node type")
    names = {node["name"] for node in nodes}
    if len(names) != 2 or len({n["id"] for n in nodes}) != 2:
        raise ValueError("Duplicate nodes")
    for node in nodes:
        if set(node) - {"id", "name", "type", "typeVersion", "position", "parameters"}:
            raise ValueError("Credentials and external node fields forbidden")
    expected = {
        nodes[0]["name"]: {"main": [[{"node": nodes[1]["name"], "type": "main", "index": 0}]]}
    }
    if data["connections"] != expected:
        raise ValueError("Broken or cyclic workflow graph")
    if nodes[0]["parameters"] != {} or nodes[0]["typeVersion"] != 1:
        raise ValueError("Invalid manual trigger")
    params = nodes[1]["parameters"]
    if nodes[1]["typeVersion"] != 3.4 or set(params) != {"assignments", "options"}:
        raise ValueError("Invalid Set version or parameters")
    assignments = params["assignments"]["assignments"]
    if not 1 <= len(assignments) <= 12 or params["options"] != {}:
        raise ValueError("Unbounded workflow")
    from app.product_specs import WorkflowField

    for assignment in assignments:
        if set(assignment) != {"id", "name", "value", "type"} or assignment["type"] != "string":
            raise ValueError("Unsafe field assignment")
        WorkflowField(name=assignment["name"], value=assignment["value"])
    if len({a["name"] for a in assignments}) != len(assignments):
        raise ValueError("Duplicate assignments")
    return {"nodes": 2, "acyclic": True, "inactive": True, "external_calls": False}


def validate_file(name, content, spec):
    if spec.get("design_brief"):
        from app.design_validation import validate_dynamic_file

        return validate_dynamic_file(name, content, spec)
    checks = {"nonempty": bool(content), "bounded": len(content) <= 8_000_000}
    detail = {}
    try:
        if not all(checks.values()):
            raise ValueError("Invalid file size")
        suffix = name.rsplit(".", 1)[-1]
        if suffix == "glb":
            from app.product_glb import glb_as_stl

            report = validate_file("glb-geometry.stl", glb_as_stl(content), spec)
            checks.update(self_contained_glb=True, **report["checks"])
            detail = {**report["details"], "source_units": "meters", "source_up_axis": "Y"}
        elif suffix == "stl":
            import trimesh

            mesh = trimesh.load(io.BytesIO(content), file_type="stl", force="mesh", process=True)
            w, d, h, t = (
                spec["dimensions"][key] for key in ("width_mm", "depth_mm", "height_mm", "wall_mm")
            )
            expected_volume = w * d * h - (w - 2 * t) * (d - 2 * t) * (h - t)
            checks.update(
                watertight=bool(mesh.is_watertight),
                winding=bool(mesh.is_winding_consistent),
                positive_volume=bool(math.isfinite(mesh.volume) and mesh.volume > 0),
                dimensions=all(
                    abs(float(a) - b) <= 0.1 for a, b in zip(mesh.extents, (w, d, h), strict=True)
                ),
                volume=abs(float(mesh.volume) - expected_volume) <= expected_volume * 0.01,
                triangle_limit=len(mesh.faces) <= 20000,
            )
            detail = {
                "triangles": len(mesh.faces),
                "volume_mm3": float(mesh.volume),
                "dimensions_mm": mesh.extents.tolist(),
                "units": "mm",
            }
        elif suffix == "xlsx":
            from openpyxl import load_workbook

            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                checks["no_macros_or_links"] = not any(
                    "vba" in n.lower() or "externallinks/" in n.lower() for n in archive.namelist()
                )
            book = load_workbook(io.BytesIO(content), data_only=False)
            sheet = book["Expenses"]
            n = spec["worksheet_rows"]
            checks["layout"] = sheet.max_row == n + 2 and sheet.freeze_panes == "A2"
            checks["formulae"] = (
                all(
                    sheet.cell(i, 5).value == f'=IF(C{i}="","",ROUND(C{i}*(1+D{i}),2))'
                    for i in range(2, n + 2)
                )
                and sheet.cell(n + 2, 5).value == f"=SUM(E2:E{n + 1})"
            )
            checks["validation"] = len(sheet.data_validations.dataValidation) == 2
            checks["no_injected_formulae"] = all(
                cell.data_type != "f" or (cell.column == 5 and cell.row >= 2)
                for row in sheet
                for cell in row
            )
            detail = {
                "sheets": book.sheetnames,
                "input_rows": n,
                "formula_engine": "Excel/LibreOffice; openpyxl does not calculate",
                "reference_case": {"net": 100, "tax_fraction": 0.23, "gross": 123.0},
            }
            book.close()
        elif suffix == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(content), strict=True)
            checks.update(
                readable=bool(reader.pages),
                text=bool(reader.pages[0].extract_text()),
                no_active_content=all(
                    k not in reader.trailer["/Root"]
                    for k in ("/OpenAction", "/AA", "/Names", "/AcroForm")
                ),
            )
            detail = {"pages": len(reader.pages)}
        elif suffix == "svg":
            if b"<!" in content:
                raise ValueError("XML entities/DTD forbidden")
            root = ET.fromstring(content)
            allowed = {"svg", "rect", "line", "text", "g"}
            checks["safe_elements"] = all(
                e.tag.rsplit("}", 1)[-1] in allowed
                and not any(
                    k.lower().startswith("on") or "href" in k.lower() or "url(" in v.lower()
                    for k, v in e.attrib.items()
                )
                for e in root.iter()
            )
            checks["dimensions"] = root.attrib["viewBox"] == "0 0 640 480"
        elif name == "workflow.n8n.json":
            detail = validate_workflow(json.loads(content))
        elif name == "dimensions.json":
            checks["dimensions_manifest"] = json.loads(content) == spec["dimensions"]
        elif suffix == "png":
            from PIL import Image

            with Image.open(io.BytesIO(content)) as im:
                im.verify()
            with Image.open(io.BytesIO(content)) as im:
                checks["render_dimensions"] = im.size == (640, 480)
                checks["not_blank"] = (
                    len(im.convert("RGB").resize((64, 48)).getcolors(3072) or []) > 20
                )
        elif suffix in {"py", "scad", "blend", "step", "json", "html"}:
            # Source files are downloadable only; never execute downloaded content.
            if suffix == "blend":
                checks["blender_header"] = content.startswith(b"BLENDER") or content.startswith(
                    b"\x28\xb5\x2f\xfd"
                )
            elif suffix == "step":
                checks["step_header"] = b"ISO-10303-21" in content[:100]
            elif suffix == "html":
                checks["no_active_content"] = b"<script" not in content.lower()
        else:
            raise ValueError("Unsupported file format")
        checks["parse"] = True
    except Exception:
        checks["parse"] = False
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "details": detail,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
    }


def validate_bundle(files, spec):
    reports = {name: validate_file(name, content, spec) for name, content in files.items()}
    from app.product_adapters import ADAPTERS

    if spec.get("design_brief"):
        expected = set().union(*(set(ADAPTERS[name].design_outputs) for name in spec["formats"]))
    else:
        expected = set().union(*(set(ADAPTERS[f].outputs) for f in spec["formats"]))
    complete = set(files) == expected
    return {
        "passed": complete and bool(reports) and all(r["passed"] for r in reports.values()),
        "complete": complete,
        "files": reports,
        "scope": "deterministic_file_validation",
        "limitations": [
            "Physical print fit, human usability and market demand require review.",
            "n8n static validation is not execution in a published workflow.",
            "Source validity is supported by its generated/validated outputs.",
        ],
    }
