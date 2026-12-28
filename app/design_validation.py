"""Independent checks of persisted dynamic files against the frozen design brief."""

import hashlib
import io
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from html import unescape

from app.design_geometry import covered_holes, idle_cuts, measure_fits, thin_walls
from app.product_sandbox import MESH_LIMIT
from app.product_specs import ProductSpec


def solid_pieces(mesh):
    """Bounds of every separate piece; the nearest gap tells the Creator what to move."""
    # An enclosed cavity is a shell with negative volume, not another piece.
    parts = [part for part in mesh.split(only_watertight=False) if part.volume > 0]
    boxes = [[[round(float(v), 2) for v in corner] for corner in part.bounds] for part in parts]
    pieces = []
    if len(boxes) == 1:
        return 1, pieces
    for index, (low, high) in enumerate(boxes[:8]):
        gaps = [
            [round(max(0.0, a - d, c - b), 2) for a, b, c, d in zip(low, high, *other, strict=True)]
            for position, other in enumerate(boxes)
            if position != index
        ]
        pieces.append({"from_mm": low, "to_mm": high, "gap_to_nearest_mm": min(gaps, key=sum)})
    return len(boxes), pieces


def validate_dynamic_file(name, content, raw):
    checks = {"nonempty": bool(content), "bounded": len(content) <= 8_000_000}
    details, text = {}, ""
    try:
        if not all(checks.values()):
            raise ValueError("Invalid file size")
        spec = ProductSpec.model_validate(raw)
        acceptance = spec.design_brief.checks
        suffix = name.rsplit(".", 1)[-1]
        if suffix == "glb":
            from app.product_glb import glb_as_stl

            report = validate_dynamic_file("glb-geometry.stl", glb_as_stl(content), raw)
            checks.update(self_contained_glb=True, **report["checks"])
            details = {**report["details"], "source_units": "meters", "source_up_axis": "Y"}
        elif suffix == "stl":
            import trimesh

            mesh = trimesh.load(io.BytesIO(content), file_type="stl", force="mesh", process=True)
            extents = [float(value) for value in mesh.extents]
            checks.update(
                finite=all(math.isfinite(value) for value in extents),
                nondegenerate=all(value > 0 for value in extents),
                bounded_extent=max(extents) <= 2000,
                complexity=len(mesh.faces) <= MESH_LIMIT,
                positive_volume=bool(
                    math.isfinite(mesh.volume) and mesh.volume > acceptance.min_volume_mm3
                ),
            )
            if acceptance.watertight:
                checks.update(
                    watertight=bool(mesh.is_watertight), winding=bool(mesh.is_winding_consistent)
                )
            # An order limits the size of the part, not the way the Creator turns it.
            if acceptance.min_extents_mm:
                checks["minimum_extents"] = all(
                    a + 0.1 >= b
                    for a, b in zip(sorted(extents), sorted(acceptance.min_extents_mm), strict=True)
                )
            if acceptance.max_extents_mm:
                checks["maximum_extents"] = all(
                    a <= b + 0.1
                    for a, b in zip(sorted(extents), sorted(acceptance.max_extents_mm), strict=True)
                )
            details = {
                "dimensions_mm": extents,
                "volume_mm3": float(mesh.volume),
                "triangles": len(mesh.faces),
            }
            if checks["complexity"]:
                count, pieces = solid_pieces(mesh)
                checks["one_piece"] = count == 1
                if count != 1:
                    details.update(piece_count=count, separate_pieces=pieces)
                if spec.design and spec.design.solid:
                    idle = idle_cuts(spec.design.solid)
                    checks["cuts_remove_material"] = not idle
                    if idle:
                        details["cuts_without_effect"] = idle
                    covered = covered_holes(mesh, spec.design.solid)
                    checks["holes_reachable"] = not covered
                    if covered:
                        details["covered_holes"] = covered
                    thin = thin_walls(mesh)
                    checks["walls_printable"] = thin is None
                    if thin:
                        details["thin_walls"] = thin
                    if acceptance.fits:
                        measured = measure_fits(mesh, spec.design, acceptance.fits)
                        checks["functional_fits"] = all(item["passed"] for item in measured)
                        details["functional_fits"] = measured
        elif suffix == "xlsx":
            from openpyxl import load_workbook

            from app.dynamic_products import formulae

            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                checks["no_macros_or_links"] = not any(
                    "vba" in key.lower() or "externallinks/" in key.lower()
                    for key in archive.namelist()
                )
            book = load_workbook(io.BytesIO(content), data_only=False)
            try:
                sheet = book["Product"]
                expected = formulae(spec.design.sheet)
                checks["headers"] = [cell.value for cell in sheet[1]] == [
                    item.label for item in spec.design.sheet.columns
                ]
                checks["rows"] = sheet.max_row == spec.design.sheet.rows + 1
                actual = {
                    cell.coordinate: cell.value
                    for row in sheet
                    for cell in row
                    if cell.data_type == "f"
                }
                checks["exact_safe_formulas"] = actual == expected
                text = " ".join(
                    str(cell.value) for row in sheet for cell in row if cell.value is not None
                )
                cases = acceptance.sheet_reference_cases
                if cases:
                    checks["reference_cases"] = all(
                        check_sheet_case(spec.design.sheet, case) for case in cases
                    )
                details = {
                    "reference_cases_checked": len(cases),
                    "numeric_verification": "independent_decimal_DSL_cases"
                    if cases
                    else "formula_structure_only",
                    "formula_engine": "Excel/LibreOffice required; recalculation not performed",
                    "reference_operations": [item.operation for item in spec.design.sheet.columns],
                }
            finally:
                book.close()
        elif suffix == "svg":
            if b"<!" in content:
                raise ValueError("DTD forbidden")
            root = ET.fromstring(content)
            checks["safe_elements"] = all(
                element.tag.rsplit("}", 1)[-1] in {"svg", "rect", "ellipse", "line", "text"}
                and not any(
                    key.lower().startswith("on") or "href" in key.lower() or "url(" in value.lower()
                    for key, value in element.attrib.items()
                )
                for element in root.iter()
            )
            checks["canvas"] = root.attrib.get("viewBox") == "0 0 640 480"
            checks["elements"] = len(list(root)) == len(spec.design.drawing) + 1
            text = " ".join(root.itertext())
        elif suffix == "png":
            from PIL import Image

            with Image.open(io.BytesIO(content)) as image:
                image.verify()
            with Image.open(io.BytesIO(content)) as image:
                expected_size = (800, 600) if name.startswith("photo-") else (640, 480)
                checks["dimensions"] = image.size == expected_size
                checks["not_blank"] = (
                    len(image.convert("RGB").resize((64, 48)).getcolors(3072) or []) > 1
                )
        elif suffix == "pdf":
            from pypdf import PdfReader

            document = PdfReader(io.BytesIO(content), strict=True)
            checks["pages"] = 1 <= len(document.pages) <= 100
            checks["no_active_content"] = not any(
                key in document.trailer["/Root"]
                for key in ("/OpenAction", "/AA", "/Names", "/AcroForm")
            )
            text = " ".join(page.extract_text() or "" for page in document.pages)
        elif suffix == "html":
            checks["no_active_content"] = not any(
                token in content.lower()
                for token in (b"<script", b"<iframe", b"javascript:", b"src=")
            )
            text = unescape(re.sub(r"<[^>]+>", " ", content.decode("utf-8")))
        elif name == "design.json":
            from app.product_design import ProductDesign

            checks["design_matches"] = ProductDesign.model_validate_json(content) == spec.design
        elif name == "workflow.n8n.json":
            from app.dynamic_products import workflow_files

            data = json.loads(content)
            expected = json.loads(workflow_files(spec, data["name"])[name])
            checks["exact_inactive_graph"] = data == expected and data["active"] is False
        elif suffix == "step":
            checks["step_header"] = b"ISO-10303-21" in content[:100]
        elif suffix == "blend":
            checks["blender_header"] = content.startswith((b"BLENDER", b"\x28\xb5\x2f\xfd"))
        elif suffix == "scad":
            from app.dynamic_products import scad

            checks["trusted_compiler"] = content == scad(spec.design.solid)
        elif suffix == "py":
            from app.dynamic_products import NATIVE

            checks["trusted_interpreter"] = content == NATIVE.read_bytes()
        else:
            raise ValueError("Unsupported dynamic output")
        if suffix in {"pdf", "html", "xlsx", "svg"}:
            # A page breaks a sentence into lines; the words are what was ordered.
            words = " ".join(text.split())
            checks["required_text"] = all(
                " ".join(value.split()) in words for value in acceptance.required_text
            )
        checks["parse"] = True
    except Exception:
        checks["parse"] = False
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "details": details,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
    }


def check_sheet_case(sheet, case):
    """Independent arithmetic over typed operations, not Excel/Python expressions."""
    values = {
        item.key: Decimal(str(item.value)) if item.value is not None else None
        for item in case.inputs
    }
    input_keys = {column.key for column in sheet.columns if column.kind == "number"}
    if set(values) - input_keys:
        return False
    values = sheet_values(sheet, values)
    calculated = {column.key for column in sheet.columns if column.kind == "calculated"}
    return all(
        item.key in calculated
        and values.get(item.key) == (Decimal(str(item.value)) if item.value is not None else None)
        for item in case.expected
    )


def sheet_values(sheet, inputs):
    values = dict(inputs)
    for column in sheet.columns:
        if column.kind != "calculated":
            continue
        left, right = [values.get(key) for key in column.operands]
        if left is None or right is None or (column.operation == "divide" and right == 0):
            values[column.key] = None
        else:
            result = {
                "add": lambda left=left, right=right: left + right,
                "subtract": lambda left=left, right=right: left - right,
                "multiply": lambda left=left, right=right: left * right,
                "divide": lambda left=left, right=right: left / right,
            }[column.operation]()
            values[column.key] = result.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return values
