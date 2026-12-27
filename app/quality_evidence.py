"""What is actually inside the stored product files, for a reviewer who cannot open them."""

import io
import json
import re
import xml.etree.ElementTree as ET
from html import unescape

EXCERPT = 800


def file_contents(files, spec):
    """Bounded facts read from the stored bytes, never from the Creator's description."""
    result = {}
    for item in files:
        suffix = item.name.rsplit(".", 1)[-1]
        try:
            if suffix == "xlsx":
                result[item.name] = workbook(item.content, spec)
            elif suffix == "html":
                text = re.sub(r"<style.*?</style>|<[^>]+>", " ", item.content.decode(), flags=re.S)
                result[item.name] = {"text": excerpt(unescape(text))}
            elif suffix == "scad":
                result[item.name] = {"source": excerpt(item.content.decode())}
            elif suffix == "pdf":
                from pypdf import PdfReader

                pages = PdfReader(io.BytesIO(item.content)).pages
                text = " ".join(page.extract_text() or "" for page in pages)
                result[item.name] = {"pages": len(pages), "text": excerpt(text)}
            elif suffix == "svg":
                text = " ".join(ET.fromstring(item.content).itertext())
                result[item.name] = {"text": excerpt(text)}
            elif item.name == "workflow.n8n.json":
                graph = json.loads(item.content)
                result[item.name] = {
                    "active": graph["active"],
                    "nodes": [[node["name"], node["type"]] for node in graph["nodes"]],
                }
        except Exception:  # A broken file is already a failed deterministic check.
            result[item.name] = {"unreadable": True}
    return result


def excerpt(text):
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT else text[:EXCERPT] + " [shortened by the host]"


def workbook(content, spec):
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(content), data_only=False)
    try:
        value = {
            "sheets": [
                {
                    "name": sheet.title,
                    "headers": [cell.value for cell in sheet[1]],
                    "input_rows": sheet.max_row - 1,
                    "first_row_formulas": {
                        str(sheet.cell(1, cell.column).value): cell.value
                        for cell in sheet[2]
                        if cell.data_type == "f"
                    },
                }
                for sheet in book
            ]
        }
    finally:
        book.close()
    design = (spec.get("design") or {}).get("sheet")
    if design:
        value["calculated_examples"] = examples(design)
    return value


def examples(raw):
    """The formulas' own arithmetic for an empty and a filled row, computed by the host."""
    from decimal import Decimal

    from app.design_validation import sheet_values
    from app.product_design import SheetDesign

    sheet = SheetDesign.model_validate(raw)
    labels = {column.key: column.label for column in sheet.columns}
    inputs = [column.key for column in sheet.columns if column.kind == "number"]
    calculated = [column.key for column in sheet.columns if column.kind == "calculated"]
    if not calculated:
        return []
    rows = []
    for values in ({}, {key: Decimal(index + 2) for index, key in enumerate(inputs)}):
        outcome = sheet_values(sheet, values)
        rows.append(
            {
                "inputs": {labels[key]: str(value) for key, value in values.items()} or "blank",
                "results": {
                    labels[key]: "blank" if outcome[key] is None else str(outcome[key])
                    for key in calculated
                },
            }
        )
    return rows
