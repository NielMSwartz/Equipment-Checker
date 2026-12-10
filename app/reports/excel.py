"""Excel export of a site's equipment register and inspection history."""
from __future__ import annotations

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

DARK = "FF101412"
CARD = "FF1B241E"
GREEN = "FF39D353"
GREEN_DARK = "FF238636"
LIGHT_GREEN = "FFECF7EE"
LIGHT_GREY = "FFF4F7F5"
WHITE = "FFFFFFFF"
TEXT = "FF1E2922"
MUTED = "FF5C6B60"
BORDER = "FFD6E0D8"

THIN = Side(style="thin", color=BORDER)
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP_TOP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _title(ws, title: str, subtitle: str, max_column: int):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_column)
    cell = ws.cell(row=1, column=1, value=title)
    cell.fill = PatternFill("solid", fgColor=DARK)
    cell.font = Font(name="Calibri", size=16, bold=True, color=WHITE)
    cell.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 30

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_column)
    cell = ws.cell(row=2, column=1, value=subtitle)
    cell.fill = PatternFill("solid", fgColor=GREEN_DARK)
    cell.font = Font(name="Calibri", size=10, bold=True, color=WHITE)
    cell.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[2].height = 20


def _header_row(ws, row: int, headers: list[str]):
    for index, header in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=index, value=header)
        cell.fill = PatternFill("solid", fgColor=CARD)
        cell.font = Font(name="Calibri", size=9, bold=True, color=WHITE)
        cell.alignment = CENTER
        cell.border = BOX
    ws.row_dimensions[row].height = 26


def _data_cell(cell, value, *, date_format: str | None = None, wrap=True):
    cell.value = value
    cell.font = Font(name="Calibri", size=9, color=TEXT)
    cell.alignment = WRAP_TOP if wrap else Alignment(vertical="top")
    cell.border = BOX
    if date_format:
        cell.number_format = date_format


def _widths(ws, widths: list[int]):
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width


def build_site_workbook(site, generated_by: str) -> bytes:
    workbook = Workbook()
    equipment_items = list(site.active_equipment)
    inspected = sum(1 for item in equipment_items if item.latest_inspection)
    passed = sum(1 for item in equipment_items if item.status.value == "Passed")
    failed = sum(1 for item in equipment_items if item.status.value == "Failed")
    attention = sum(1 for item in equipment_items if item.status.value == "Requires Attention")

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    summary = workbook.active
    summary.title = "Site Summary"
    summary.sheet_view.showGridLines = False
    _title(summary, "EQUIPMENT REGISTER", f"{site.name}  |  {site.reference_number}", 4)
    _widths(summary, [24, 44, 24, 36])

    details = [
        ("Client / company", site.client_name),
        ("Site reference", site.reference_number),
        ("Site address", site.address),
        ("Contact person", site.contact_person or "-"),
        ("Contact telephone", site.contact_phone or "-"),
        ("Contact email", site.contact_email or "-"),
        ("General site notes", site.notes or "-"),
        ("Report generated", datetime.now().strftime("%d %b %Y %H:%M")),
        ("Prepared by", generated_by),
    ]
    row = 4
    for label, value in details:
        label_cell = summary.cell(row=row, column=1, value=label)
        label_cell.font = Font(name="Calibri", size=9, bold=True, color=MUTED)
        label_cell.fill = PatternFill("solid", fgColor=LIGHT_GREY)
        label_cell.alignment = WRAP_TOP
        label_cell.border = BOX
        summary.merge_cells(start_row=row, start_column=2, end_row=row, end_column=4)
        value_cell = summary.cell(row=row, column=2, value=value)
        value_cell.font = Font(name="Calibri", size=9, color=TEXT)
        value_cell.alignment = WRAP_TOP
        value_cell.border = BOX
        row += 1

    row += 1
    summary.cell(row=row, column=1, value="INSPECTION SUMMARY").font = Font(
        name="Calibri", size=10, bold=True, color=GREEN_DARK
    )
    row += 1
    stats = [
        ("Registered equipment", len(equipment_items)),
        ("Inspected equipment", inspected),
        ("Passed", passed),
        ("Failed", failed),
        ("Requires attention", attention),
        ("Not yet inspected", max(0, len(equipment_items) - inspected)),
    ]
    for label, value in stats:
        label_cell = summary.cell(row=row, column=1, value=label)
        label_cell.font = Font(name="Calibri", size=9, bold=True, color=MUTED)
        label_cell.fill = PatternFill("solid", fgColor=LIGHT_GREEN)
        label_cell.border = BOX
        value_cell = summary.cell(row=row, column=2, value=value)
        value_cell.font = Font(name="Calibri", size=12, bold=True, color=TEXT)
        value_cell.border = BOX
        value_cell.alignment = Alignment(vertical="center")
        row += 1

    # ------------------------------------------------------------------
    # Equipment register
    # ------------------------------------------------------------------
    register = workbook.create_sheet("Equipment Register")
    register.sheet_view.showGridLines = False
    headers = [
        "#",
        "Equipment name",
        "Category",
        "Serial number",
        "Asset number",
        "Manufacturer",
        "Model",
        "Status",
        "Last inspection",
        "Inspector",
        "Inspection result",
        "Inspection notes",
        "Additional observations",
        "Photos",
    ]
    _title(register, "EQUIPMENT REGISTER", f"{site.name}  |  {site.reference_number}", len(headers))
    _header_row(register, 4, headers)
    for index, item in enumerate(equipment_items, start=1):
        row_index = 4 + index
        values = [
            index,
            item.name,
            item.category.name if item.category else "-",
            item.serial_number or "-",
            item.asset_number or "-",
            item.manufacturer or "-",
            item.model or "-",
            item.status.value,
            item.inspection_date,
            item.inspector_name or "-",
            item.inspection_result.value if item.inspection_result else "-",
            item.inspection_notes or "-",
            item.observations or "-",
            len(item.photos),
        ]
        for column, value in enumerate(values, start=1):
            cell = register.cell(row=row_index, column=column)
            _data_cell(
                cell,
                value,
                date_format="dd mmm yyyy" if column == 9 and value else None,
                wrap=column in {2, 3, 12, 13},
            )
            if index % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=LIGHT_GREY)
    _widths(register, [6, 30, 18, 18, 16, 18, 16, 18, 15, 18, 16, 40, 36, 8])
    register.freeze_panes = "A5"
    register.auto_filter.ref = f"A4:N{4 + len(equipment_items)}"

    # ------------------------------------------------------------------
    # Inspection history
    # ------------------------------------------------------------------
    history = workbook.create_sheet("Inspection History")
    history.sheet_view.showGridLines = False
    headers = [
        "Inspection date",
        "Equipment",
        "Serial number",
        "Asset number",
        "Inspector",
        "Result",
        "Notes",
        "Observations",
        "Photos",
        "Recorded at",
    ]
    _title(history, "INSPECTION HISTORY", f"{site.name}  |  {site.reference_number}", len(headers))
    _header_row(history, 4, headers)
    row_index = 5
    for item in equipment_items:
        for inspection in item.inspections:
            values = [
                inspection.inspection_date,
                item.name,
                item.serial_number or "-",
                item.asset_number or "-",
                inspection.inspector_name,
                inspection.result.value,
                inspection.notes or "-",
                inspection.observations or "-",
                len(inspection.photos),
                inspection.created_at,
            ]
            for column, value in enumerate(values, start=1):
                cell = history.cell(row=row_index, column=column)
                date_format = None
                if column == 1:
                    date_format = "dd mmm yyyy"
                elif column == 10:
                    date_format = "dd mmm yyyy hh:mm"
                _data_cell(cell, value, date_format=date_format, wrap=column in {2, 7, 8})
            row_index += 1
    if row_index == 5:
        history.merge_cells(start_row=5, start_column=1, end_row=5, end_column=len(headers))
        cell = history.cell(row=5, column=1, value="No inspections have been recorded for this site.")
        cell.font = Font(name="Calibri", size=9, italic=True, color=MUTED)
    _widths(history, [16, 28, 18, 16, 20, 18, 46, 40, 8, 20])
    history.freeze_panes = "A5"
    if row_index > 5:
        history.auto_filter.ref = f"A4:J{row_index - 1}"

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
