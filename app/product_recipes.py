"""Existing deterministic document recipes, shared by production adapters."""

import io
from html import escape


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
