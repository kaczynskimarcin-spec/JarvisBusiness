"""Deterministic, free product recipes, run before queue finalization in a bounded child."""

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from html import escape
from pathlib import Path

from app.errors import DomainError
from app.product_specs import ProductSpec
from app.product_validation import validate_bundle

MEDIA = {
    "html": "text/html",
    "stl": "model/stl",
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
NATIVE = Path(__file__).with_name("native_products.py").resolve()


@lru_cache(maxsize=1)
def capabilities():
    from importlib.metadata import PackageNotFoundError, version

    data = {}
    for key, package in [("xlsx", "openpyxl"), ("pdf", "reportlab"), ("cadquery", "cadquery")]:
        try:
            data[key] = {"available": True, "version": version(package)}
        except PackageNotFoundError:
            data[key] = {"available": False, "reason": "dependency_not_installed"}
    for name in ("blender", "openscad"):
        executable = shutil.which(name)
        data[name] = {
            "available": bool(executable),
            "reason": None if executable else "executable_not_installed",
        }
        if executable:
            try:
                result = subprocess.run(
                    [executable, "--version"],
                    capture_output=True,
                    timeout=5,
                    env={"PATH": os.environ.get("PATH", ""), "QT_QPA_PLATFORM": "offscreen"},
                )
                data[name]["version"] = (
                    (result.stdout + result.stderr).decode(errors="replace").strip()[:100]
                )
            except (OSError, subprocess.TimeoutExpired):
                data[name] = {"available": False, "reason": "executable_probe_failed"}
    for name in ("svg", "n8n", "html"):
        data[name] = {"available": True, "version": "recipe-v1"}
    return data


def _run(args, directory, timeout=70):
    # No inherited API keys, DB URLs, proxy credentials, startup scripts or user libraries.
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(directory),
        "TMPDIR": str(directory),
        "QT_QPA_PLATFORM": "offscreen",
        "OPENBLAS_NUM_THREADS": "2",
        "OMP_NUM_THREADS": "2",
    }
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "C:\\Windows")
    try:
        with (directory / "native.log").open("wb") as log:
            completed = subprocess.run(
                args,
                cwd=directory,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
            )
        if completed.returncode != 0:
            raise DomainError("product_tool_failed", 422)
    except (OSError, subprocess.TimeoutExpired):
        raise DomainError("product_tool_unavailable_or_timeout", 422) from None


def _xlsx(spec, title):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    book = Workbook()
    sheet = book.active
    sheet.title = "Expenses"
    sheet.append(["Date", "Description", "Net amount", "Tax fraction", "Gross amount"])
    n = spec.worksheet_rows
    for row in range(2, n + 2):
        sheet.cell(row, 5, f'=IF(C{row}="","",ROUND(C{row}*(1+D{row}),2))')
        for col in (3, 5):
            sheet.cell(row, col).number_format = "#,##0.00"
        sheet.cell(row, 4).number_format = "0%"
    sheet.cell(n + 2, 2, "Total")
    sheet.cell(n + 2, 5, f"=SUM(E2:E{n + 1})")
    for col, maximum in [("C", "10000000"), ("D", "1")]:
        validation = DataValidation(
            type="decimal", operator="between", formula1="0", formula2=maximum
        )
        validation.showErrorMessage = True
        validation.errorTitle, validation.error = (
            "Invalid input",
            "Enter a value within the permitted range.",
        )
        sheet.add_data_validation(validation)
        validation.add(f"{col}2:{col}{n + 1}")
    sheet.freeze_panes, sheet.auto_filter.ref = "A2", f"A1:E{n + 1}"
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="14665B")
    for col in "ABCDE":
        sheet.column_dimensions[col].width = 28 if col == "B" else 20
    instructions = book.create_sheet("Instructions")
    for value in [
        title,
        "Original expense tracker; no example sales or costs are asserted.",
        "Enter date, description, net amount and a tax fraction between 0 and 1.",
        "Gross = ROUND(net * (1 + tax), 2). Total sums gross amounts.",
        "Open in Excel or LibreOffice to recalculate; openpyxl does not evaluate formulas.",
        "Reference check: net 100, tax 0.23 => gross 123.00. Not tax advice.",
    ]:
        cell = instructions.cell(instructions.max_row + 1, 1, value)
        cell.data_type = "s"  # Never interpret a title as a spreadsheet formula.
    instructions.column_dimensions["A"].width = 110
    target = io.BytesIO()
    book.save(target)
    return target.getvalue()


def _pdf(product):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(escape(product["title"]), styles["Title"]),
        Paragraph(escape(product["description"]), styles["BodyText"]),
    ]
    for section in product["sections"]:
        elements += [
            Spacer(1, 16),
            Paragraph(escape(section["heading"]), styles["Heading2"]),
            Paragraph(escape(section["body"]), styles["BodyText"]),
        ]
    elements += [
        Spacer(1, 16),
        Paragraph(escape(product["usage_instructions"]), styles["BodyText"]),
    ]
    SimpleDocTemplate(buffer, title=product["title"]).build(elements)
    return buffer.getvalue()


def build_files(product, spec):
    from app.tools import build_product

    files = {}
    used = {}
    available = capabilities()
    for format_name in spec.formats:
        if not available[format_name]["available"]:
            raise DomainError("product_tool_unavailable_" + format_name, 422)
        used[format_name] = available[format_name]
    html, _ = build_product(product)
    if "html" in spec.formats:
        files["original-workbook.html"] = html.encode()
    if "xlsx" in spec.formats:
        files["expense-tracker.xlsx"] = _xlsx(spec, product["title"])
    if "pdf" in spec.formats:
        files["workbook.pdf"] = _pdf(product)
    dims = spec.dimensions.model_dump()
    w, d, h, t = (dims[key] for key in ("width_mm", "depth_mm", "height_mm", "wall_mm"))
    if "svg" in spec.formats:
        files["tray-drawing.svg"] = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480" '
            'width="640" height="480">'
            '<rect width="640" height="480" fill="#101b28"/>'
            f'<text x="35" y="45" fill="#eeeeee" font-size="20">{escape(product["title"])}</text>'
            '<rect x="80" y="100" width="480" height="260" rx="8" fill="none" '
            'stroke="#56d9ba" stroke-width="4"/>'
            '<rect x="96" y="116" width="448" height="228" fill="none" stroke="#56d9ba"/>'
            f'<text x="80" y="405" fill="#eeeeee">{w} x {d} x {h} mm; wall {t} mm</text>'
            '<text x="80" y="435" fill="#aaaaaa">Schematic only; '
            "STL dimensions are authoritative.</text></svg>"
        ).encode()
    if "n8n" in spec.formats:
        fields = [
            {"id": f"field-{i}", "name": f.name, "value": f.value, "type": "string"}
            for i, f in enumerate(spec.workflow_fields)
        ]
        workflow = {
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
                    "parameters": {"assignments": {"assignments": fields}, "options": {}},
                },
            ],
            "connections": {
                "Manual start": {"main": [[{"node": "Product record", "type": "main", "index": 0}]]}
            },
        }
        files["workflow.n8n.json"] = json.dumps(workflow, indent=2).encode()
    native_formats = set(spec.formats) & {"blender", "cadquery", "openscad"}
    if native_formats:
        with tempfile.TemporaryDirectory(prefix="jarvis-product-") as temporary:
            directory = Path(temporary)
            (directory / "dimensions.json").write_text(json.dumps(dims), encoding="utf-8")
            scad = (
                f"// Original utility tray. Units: mm.\nw={w}; d={d}; h={h}; t={t};\n"
                "difference(){translate([-w/2,-d/2,0]) cube([w,d,h]);"
                "translate([-w/2+t,-d/2+t,t]) cube([w-2*t,d-2*t,h]);}\n"
            )
            for kind in sorted(native_formats):
                if kind == "openscad":
                    (directory / "tray.scad").write_text(scad, encoding="utf-8")
                    _run([shutil.which("openscad"), "-o", "openscad.stl", "tray.scad"], directory)
                    names = ["tray.scad", "openscad.stl"]
                else:
                    args = (
                        [
                            shutil.which("blender"),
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
                        else [sys.executable, str(NATIVE), "cadquery", "dimensions.json"]
                    )
                    _run(args, directory)
                    names = (
                        ["blender.stl", "tray.blend", "render.png"]
                        if kind == "blender"
                        else ["cadquery.stl", "cadquery.step"]
                    )
                    # Ship trusted source and inputs for reproduction.
                    files["generate-" + kind + ".py"] = NATIVE.read_bytes()
                for name in names:
                    file = directory / name
                    if not file.is_file() or file.stat().st_size > 8_000_000:
                        raise DomainError("product_file_size_exceeded", 422)
                    files[name] = file.read_bytes()
            files["dimensions.json"] = json.dumps(dims, indent=2).encode()
    if sum(map(len, files.values())) > 16_000_000:
        raise DomainError("product_bundle_size_exceeded", 422)
    qa = validate_bundle(files, spec.model_dump())
    return {
        "files": {name: base64.b64encode(content).decode() for name, content in files.items()},
        "qa": qa,
        "spec": spec.model_dump(),
        "tools": used,
        "recipe_version": "1",
    }


def prepare_product(outcome, snapshot, text):
    if (
        outcome["status"] != "succeeded"
        or snapshot["role"] != "product_creator"
        or snapshot.get("evaluation")
    ):
        return outcome
    if (
        "product.build" not in snapshot["allowed_tools"]
        or "tools:invoke" not in snapshot["permissions"]
    ):
        raise DomainError("product_tool_forbidden", 403)
    context = json.loads(text)
    requested = (
        context.get("generation")
        or context.get("brief", {}).get("generation")
        or outcome["result"].get("generation")
    )
    if requested:
        spec = ProductSpec.model_validate(requested)
        instructions = {
            "html": "Open original-workbook.html locally or print it.",
            "blender": "Open tray.blend in Blender. Reproduce: blender --background "
            "--factory-startup --python generate-blender.py -- blender dimensions.json.",
            "cadquery": "Install the manifest's CadQuery version, then run: "
            "python generate-cadquery.py cadquery dimensions.json. STEP is editable CAD.",
            "openscad": "Edit tray.scad in OpenSCAD; export with: "
            "openscad -o openscad.stl tray.scad.",
            "xlsx": "Open expense-tracker.xlsx in Excel/LibreOffice; enter net amounts and tax "
            "fractions in C/D. E and the total recalculate there, not in openpyxl.",
            "pdf": "Review workbook.pdf, then print or share only after publication approval.",
            "svg": "Open tray-drawing.svg as a schematic. It is not a CAD drawing to scale.",
            "n8n": "Import workflow.n8n.json into a private n8n instance. It remains inactive; "
            "review the two manual/literal nodes before any owner-authorized use.",
        }
        outcome["result"]["usage_instructions"] = (
            "\n".join(instructions[name] for name in spec.formats)
            + "\nSTL units are mm. Physical fit and usability remain unverified. "
            "No publication authorized."
        )
        outcome["result"]["generation"] = spec.model_dump()
        outcome["product_bundle"] = build_files(outcome["result"], spec)
    return outcome
