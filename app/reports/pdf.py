"""Branded PDF report generation with ReportLab."""
from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape

from flask import current_app
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (
    CondPageBreak,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..models import EquipmentStatus, InspectionResult
from ..services.settings import logo_key, organisation_name, report_footer
from ..services.storage import get_storage

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 36
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN

DARK = colors.HexColor("#101412")
CARD = colors.HexColor("#1B241E")
GREEN = colors.HexColor("#39D353")
GREEN_DARK = colors.HexColor("#238636")
TEXT = colors.HexColor("#1E2922")
MUTED = colors.HexColor("#5C6B60")
BORDER = colors.HexColor("#D6E0D8")
LIGHT_GREEN = colors.HexColor("#ECF7EE")
LIGHT_RED = colors.HexColor("#FBEAEA")
LIGHT_AMBER = colors.HexColor("#FBF4DF")

_ss = getSampleStyleSheet()
STYLE_BASE = ParagraphStyle(
    "BaseBody", parent=_ss["BodyText"], fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=TEXT
)
STYLE_SMALL = ParagraphStyle("Small", parent=STYLE_BASE, fontSize=7.2, leading=9.2, textColor=MUTED)
STYLE_CELL = ParagraphStyle("Cell", parent=STYLE_BASE, fontSize=7.3, leading=9.2)
STYLE_CELL_BOLD = ParagraphStyle("CellBold", parent=STYLE_CELL, fontName="Helvetica-Bold")
STYLE_HEADER = ParagraphStyle(
    "TableHeader", parent=STYLE_BASE, fontName="Helvetica-Bold", fontSize=7.3, leading=9, textColor=colors.white
)
STYLE_SECTION = ParagraphStyle(
    "Section", parent=STYLE_BASE, fontName="Helvetica-Bold", fontSize=9.5, leading=11, textColor=DARK
)
STYLE_TITLE = ParagraphStyle(
    "Title", parent=STYLE_BASE, fontName="Helvetica-Bold", fontSize=17, leading=20, textColor=colors.white
)
STYLE_SUBTITLE = ParagraphStyle(
    "Subtitle", parent=STYLE_BASE, fontSize=8, leading=10, textColor=colors.HexColor("#A0ADA3")
)
STYLE_RESULT = ParagraphStyle(
    "Result", parent=STYLE_BASE, fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=DARK
)


def _safe(value) -> str:
    if value is None or value == "":
        return "-"
    return escape(str(value)).replace("\n", "<br/>")


def _p(value, style=STYLE_BASE) -> Paragraph:
    return Paragraph(_safe(value), style)


def _result_style(result) -> ParagraphStyle:
    value = getattr(result, "value", result)
    background = LIGHT_GREEN
    colour = GREEN_DARK
    if value == "Failed":
        background = LIGHT_RED
        colour = colors.HexColor("#B23A3A")
    elif value == "Requires Attention":
        background = LIGHT_AMBER
        colour = colors.HexColor("#9A7415")
    return ParagraphStyle(
        f"Result{value}",
        parent=STYLE_RESULT,
        textColor=colour,
        backColor=background,
        borderPadding=(2, 4, 2, 4),
    )


def _logo_bytes() -> bytes | None:
    key = logo_key()
    if key:
        try:
            return get_storage().read(key)
        except Exception:
            current_app.logger.warning("Could not load report logo", exc_info=True)
    try:
        with open(f"{current_app.static_folder}/img/logo.png", "rb") as handle:
            return handle.read()
    except OSError:
        return None


def _draw_page(canvas, doc, *, title: str, logo: bytes | None):
    canvas.saveState()
    if logo:
        try:
            canvas.drawImage(
                ImageReader(io.BytesIO(logo)),
                MARGIN,
                PAGE_HEIGHT - 60,
                width=38,
                height=38,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception:
            pass
    canvas.setFillColor(GREEN)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(MARGIN + 46, PAGE_HEIGHT - 36, organisation_name())
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 7.2)
    canvas.drawString(MARGIN + 46, PAGE_HEIGHT - 47, "Equipment Inspection Manager")
    canvas.setFillColor(DARK)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 37, title)
    canvas.setStrokeColor(GREEN)
    canvas.setLineWidth(1.3)
    canvas.line(MARGIN, PAGE_HEIGHT - 65, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 65)

    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.6)
    canvas.line(MARGIN, 46, PAGE_WIDTH - MARGIN, 46)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 6.8)
    footer = report_footer() or organisation_name()
    canvas.drawString(MARGIN, 33, footer[:110])
    canvas.drawString(MARGIN, 23, datetime.now().strftime("Generated %d %b %Y %H:%M"))
    canvas.restoreState()


class NumberedCanvas(pdf_canvas.Canvas):
    """Canvas that adds 'Page X of Y' after all pages are known."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        page_count = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_number(page_count)
            super().showPage()
        super().save()

    def _draw_page_number(self, page_count: int):
        self.saveState()
        self.setFillColor(MUTED)
        self.setFont("Helvetica", 6.8)
        self.drawRightString(PAGE_WIDTH - MARGIN, 33, f"Page {self._pageNumber} of {page_count}")
        self.restoreState()


def _section(title: str):
    table = Table([[Paragraph(_safe(title).upper(), STYLE_SECTION)]], colWidths=[CONTENT_WIDTH])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), LIGHT_GREEN),
                ("LINEBELOW", (0, 0), (-1, -1), 1, GREEN),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [Spacer(1, 8), table, Spacer(1, 6)]


def _title_block(title: str, heading: str, reference: str, generated_by: str):
    left = [
        Paragraph(title.upper(), ParagraphStyle("kicker", parent=STYLE_SUBTITLE, textColor=GREEN)),
        Paragraph(_safe(heading), STYLE_TITLE),
        Paragraph(f"Reference: {_safe(reference)}", STYLE_SUBTITLE),
    ]
    right = [
        Paragraph(f"<b>Generated</b><br/>{datetime.now().strftime('%d %b %Y, %H:%M')}", STYLE_SUBTITLE),
        Spacer(1, 4),
        Paragraph(f"<b>Prepared by</b><br/>{_safe(generated_by)}", STYLE_SUBTITLE),
    ]
    table = Table([[left, right]], colWidths=[CONTENT_WIDTH - 150, 150])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), DARK),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (-1, -1), 13),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 13),
                ("LINEBELOW", (0, 0), (-1, -1), 3, GREEN),
            ]
        )
    )
    return table


def _info_table(pairs: list[tuple[str, object]], two_columns: bool = True):
    rows = []
    if two_columns:
        for index in range(0, len(pairs), 2):
            chunk = pairs[index : index + 2]
            row = []
            for label, value in chunk:
                row.extend([Paragraph(_safe(label), STYLE_CELL_BOLD), _p(value, STYLE_CELL)])
            if len(chunk) == 1:
                row.extend(["", ""])
            rows.append(row)
        widths = [68, 193, 68, 194]
    else:
        for label, value in pairs:
            rows.append([Paragraph(_safe(label), STYLE_CELL_BOLD), _p(value, STYLE_CELL)])
        widths = [110, 413]

    table = Table(rows, colWidths=widths, repeatRows=0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER),
    ]
    for row_index in range(len(rows)):
        if row_index % 2 == 0:
            style.append(("BACKGROUND", (0, row_index), (-1, row_index), colors.HexColor("#F7FAF8")))
    if two_columns:
        for label_col in (0, 2):
            style.append(("TEXTCOLOR", (label_col, 0), (label_col, -1), MUTED))
    else:
        style.append(("TEXTCOLOR", (0, 0), (0, -1), MUTED))
    table.setStyle(TableStyle(style))
    return table


def _summary_table(items: list[tuple[str, object]]):
    cells = [
        [
            Paragraph(f"<font size='15' color='#101412'><b>{_safe(value)}</b></font>", STYLE_CELL),
            Paragraph(_safe(label), STYLE_SMALL),
        ]
        for label, value in items
    ]
    row = [[cell[0], cell[1]] for cell in cells]
    table = Table([row], colWidths=[CONTENT_WIDTH / len(row)] * len(row))
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F9F5")),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.6, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def _photo_flowable(photo, max_width=250, max_height=165):
    try:
        data = get_storage().read(photo.storage_key)
        reader = ImageReader(io.BytesIO(data))
        width, height = reader.getSize()
        scale = min(max_width / width, max_height / height, 1.0)
        image = Image(io.BytesIO(data), width=width * scale, height=height * scale)
    except Exception:
        return Paragraph("Photograph could not be loaded.", STYLE_SMALL)
    caption = photo.caption or (photo.inspection.inspection_date.strftime("%d %b %Y") if photo.inspection else "Evidence")
    return [image, Spacer(1, 3), Paragraph(_safe(caption), STYLE_SMALL)]


def _photo_grid(photos, max_count=8):
    selected = list(photos)[:max_count]
    if not selected:
        return Paragraph("No photographic evidence recorded for this equipment.", STYLE_SMALL)
    rows = []
    for index in range(0, len(selected), 2):
        pair = selected[index : index + 2]
        row = [_photo_flowable(photo) for photo in pair]
        if len(row) == 1:
            row.append("")
        rows.append(row)
    table = Table(rows, colWidths=[CONTENT_WIDTH / 2 - 6] * 2)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def _equipment_table(equipment_items):
    header = [
        Paragraph("#", STYLE_HEADER),
        Paragraph("Equipment", STYLE_HEADER),
        Paragraph("Category", STYLE_HEADER),
        Paragraph("Serial no.", STYLE_HEADER),
        Paragraph("Asset no.", STYLE_HEADER),
        Paragraph("Inspected", STYLE_HEADER),
        Paragraph("Result", STYLE_HEADER),
        Paragraph("Inspector", STYLE_HEADER),
    ]
    rows = [header]
    for index, item in enumerate(equipment_items, start=1):
        rows.append(
            [
                _p(index, STYLE_CELL),
                _p(item.name, STYLE_CELL_BOLD),
                _p(item.category.name if item.category else "-", STYLE_CELL),
                _p(item.serial_number, STYLE_CELL),
                _p(item.asset_number, STYLE_CELL),
                _p(item.inspection_date.strftime("%d %b %Y") if item.inspection_date else "-", STYLE_CELL),
                _p(item.status.value, STYLE_CELL),
                _p(item.inspector_name, STYLE_CELL),
            ]
        )
    widths = [18, 118, 68, 66, 66, 62, 68, 57]
    table = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), DARK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
    ]
    for index in range(1, len(rows) + 1):
        if index % 2 == 1:
            style.append(("BACKGROUND", (0, index), (-1, index), colors.HexColor("#F7FAF8")))
    table.setStyle(TableStyle(style))
    return table


def _inspection_history_table(inspections):
    header = [
        Paragraph("Date", STYLE_HEADER),
        Paragraph("Result", STYLE_HEADER),
        Paragraph("Inspector", STYLE_HEADER),
        Paragraph("Notes", STYLE_HEADER),
    ]
    rows = [header]
    for inspection in inspections:
        rows.append(
            [
                _p(inspection.inspection_date.strftime("%d %b %Y"), STYLE_CELL),
                _p(inspection.result.value, STYLE_CELL_BOLD),
                _p(inspection.inspector_name, STYLE_CELL),
                _p(inspection.notes or "-", STYLE_CELL),
            ]
        )
    table = Table(rows, colWidths=[62, 70, 95, 296], repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), CARD),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for index in range(1, len(rows) + 1):
        if index % 2 == 1:
            style.append(("BACKGROUND", (0, index), (-1, index), colors.HexColor("#F7FAF8")))
    table.setStyle(TableStyle(style))
    return table


def _equipment_detail(item: Equipment, generated_by: str):
    story = []
    story.append(CondPageBreak(140))
    story.append(Paragraph(_safe(f"{item.name}"), ParagraphStyle("Eq", parent=STYLE_SECTION, fontSize=11, leading=13)))
    story.append(Paragraph(_safe(f"{item.category.name if item.category else 'Uncategorised'} / {item.site.name}"), STYLE_SMALL))
    story.append(Spacer(1, 5))
    story.append(
        _info_table(
            [
                ("Category", item.category.name if item.category else "-"),
                ("Status", item.status.value),
                ("Serial number", item.serial_number),
                ("Asset number", item.asset_number),
                ("Manufacturer", item.manufacturer),
                ("Model", item.model),
                ("Last inspection", item.inspection_date.strftime("%d %b %Y") if item.inspection_date else "-"),
                ("Inspector", item.inspector_name),
            ]
        )
    )
    if item.inspection_notes or item.observations:
        story.append(Spacer(1, 5))
        if item.inspection_notes:
            story.append(Paragraph("<b>Latest inspection notes</b>", STYLE_SMALL))
            story.append(_p(item.inspection_notes))
        if item.observations:
            story.append(Paragraph("<b>Additional observations</b>", STYLE_SMALL))
            story.append(_p(item.observations))
    story.append(Spacer(1, 6))
    story.append(Paragraph("Photographic evidence", ParagraphStyle("PhotoHead", parent=STYLE_SECTION, fontSize=9)))
    story.append(Spacer(1, 3))
    story.append(_photo_grid(item.photos))
    if item.inspections:
        story.append(Spacer(1, 6))
        story.append(Paragraph("Inspection history", ParagraphStyle("HistHead", parent=STYLE_SECTION, fontSize=9)))
        story.append(Spacer(1, 3))
        story.append(_inspection_history_table(item.inspections))
    return story


def build_site_report(site, generated_by: str) -> bytes:
    buffer = io.BytesIO()
    title = "Site Inspection Report"
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=78,
        bottomMargin=62,
        title=f"{title} - {site.name}",
        author=organisation_name(),
    )
    logo = _logo_bytes()
    equipment_items = [item for item in site.active_equipment]

    inspected = sum(1 for item in equipment_items if item.latest_inspection)
    passed = sum(1 for item in equipment_items if item.status == EquipmentStatus.PASSED)
    failed = sum(1 for item in equipment_items if item.status == EquipmentStatus.FAILED)
    attention = sum(1 for item in equipment_items if item.status == EquipmentStatus.REQUIRES_ATTENTION)

    story = [
        _title_block(title, site.name, site.reference_number, generated_by),
        Spacer(1, 12),
    ]
    story += _section("Site information")
    story.append(
        _info_table(
            [
                ("Client / company", site.client_name),
                ("Site reference", site.reference_number),
                ("Contact person", site.contact_person),
                ("Contact telephone", site.contact_phone),
                ("Contact email", site.contact_email),
                ("Record created", site.created_at.strftime("%d %b %Y")),
            ]
        )
    )
    story.append(Spacer(1, 5))
    story.append(Paragraph("<b>Physical address</b>", STYLE_SMALL))
    story.append(_p(site.address))
    if site.notes:
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>General site notes</b>", STYLE_SMALL))
        story.append(_p(site.notes))

    story += _section("Inspection summary")
    story.append(
        _summary_table(
            [
                ("Registered equipment", len(equipment_items)),
                ("Inspected", inspected),
                ("Passed", passed),
                ("Failed", failed),
                ("Requires attention", attention),
                ("Not yet inspected", max(0, len(equipment_items) - inspected)),
            ]
        )
    )

    story += _section("Equipment register")
    if equipment_items:
        story.append(_equipment_table(equipment_items))
    else:
        story.append(Paragraph("No equipment has been registered for this site.", STYLE_SMALL))

    if equipment_items:
        story += _section("Equipment detail and evidence")
        for item in equipment_items:
            story.extend(_equipment_detail(item, generated_by))

    story.append(Spacer(1, 14))
    story.append(
        Paragraph(
            "This report was generated from records maintained in the Equipment Inspection Manager. "
            "Inspection results reflect the information captured by the responsible users at the time of inspection.",
            STYLE_SMALL,
        )
    )

    doc.build(
        story,
        onFirstPage=lambda c, d: _draw_page(c, d, title=title, logo=logo),
        onLaterPages=lambda c, d: _draw_page(c, d, title=title, logo=logo),
        canvasmaker=NumberedCanvas,
    )
    return buffer.getvalue()


def build_equipment_report(equipment, generated_by: str) -> bytes:
    buffer = io.BytesIO()
    title = "Equipment Inspection Report"
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=78,
        bottomMargin=62,
        title=f"{title} - {equipment.name}",
        author=organisation_name(),
    )
    logo = _logo_bytes()
    site = equipment.site
    latest = equipment.latest_inspection
    previous = equipment.inspections[1] if len(equipment.inspections) > 1 else None

    story = [
        _title_block(title, equipment.name, equipment.asset_number or equipment.serial_number or f"EQ-{equipment.id}", generated_by),
        Spacer(1, 12),
    ]

    story += _section("Equipment details")
    story.append(
        _info_table(
            [
                ("Equipment name", equipment.name),
                ("Category", equipment.category.name if equipment.category else "-"),
                ("Serial number", equipment.serial_number),
                ("Asset number", equipment.asset_number),
                ("Manufacturer", equipment.manufacturer),
                ("Model", equipment.model),
                ("Current status", equipment.status.value),
                ("Registered", equipment.created_at.strftime("%d %b %Y")),
            ]
        )
    )
    if equipment.observations:
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>Additional observations</b>", STYLE_SMALL))
        story.append(_p(equipment.observations))

    story += _section("Site information")
    story.append(
        _info_table(
            [
                ("Site", site.name),
                ("Client / company", site.client_name),
                ("Site reference", site.reference_number),
                ("Contact person", site.contact_person),
                ("Contact telephone", site.contact_phone),
                ("Contact email", site.contact_email),
                ("Address", site.address),
                ("Site notes", site.notes),
            ]
        )
    )

    story += _section("Latest inspection")
    if latest:
        story.append(
            Table(
                [
                    [
                        Paragraph("RESULT", STYLE_SMALL),
                        Paragraph(_safe(latest.result.value), _result_style(latest.result)),
                        Paragraph("INSPECTION DATE", STYLE_SMALL),
                        Paragraph(_safe(latest.inspection_date.strftime("%d %b %Y")), STYLE_CELL_BOLD),
                        Paragraph("INSPECTOR", STYLE_SMALL),
                        Paragraph(_safe(latest.inspector_name), STYLE_CELL_BOLD),
                    ]
                ],
                colWidths=[55, 110, 80, 80, 65, 133],
                style=TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F9F5")),
                        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                ),
            )
        )
        story.append(Spacer(1, 7))
        story.append(Paragraph("<b>Inspection notes</b>", STYLE_SMALL))
        story.append(_p(latest.notes))
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>Observations</b>", STYLE_SMALL))
        story.append(_p(latest.observations))
    else:
        story.append(Paragraph("This equipment has not yet been inspected.", STYLE_SMALL))

    story += _section("Photographic evidence")
    story.append(_photo_grid(equipment.photos))

    story += _section("Inspection history")
    if equipment.inspections:
        story.append(_inspection_history_table(equipment.inspections))
    else:
        story.append(Paragraph("No inspection history recorded.", STYLE_SMALL))

    if previous and latest:
        story += _section("Previous inspection comparison")
        comparison_rows = [
            [Paragraph("Field", STYLE_HEADER), Paragraph("Previous", STYLE_HEADER), Paragraph("Latest", STYLE_HEADER)],
            [
                Paragraph("Date", STYLE_CELL_BOLD),
                _p(previous.inspection_date.strftime("%d %b %Y"), STYLE_CELL),
                _p(latest.inspection_date.strftime("%d %b %Y"), STYLE_CELL),
            ],
            [
                Paragraph("Inspector", STYLE_CELL_BOLD),
                _p(previous.inspector_name, STYLE_CELL),
                _p(latest.inspector_name, STYLE_CELL),
            ],
            [
                Paragraph("Result", STYLE_CELL_BOLD),
                _p(previous.result.value, STYLE_CELL),
                _p(latest.result.value, STYLE_CELL),
            ],
            [
                Paragraph("Notes", STYLE_CELL_BOLD),
                _p(previous.notes, STYLE_CELL),
                _p(latest.notes, STYLE_CELL),
            ],
            [
                Paragraph("Observations", STYLE_CELL_BOLD),
                _p(previous.observations, STYLE_CELL),
                _p(latest.observations, STYLE_CELL),
            ],
        ]
        table = Table(comparison_rows, colWidths=[70, 226, 227], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), CARD),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(table)

    story.append(Spacer(1, 14))
    story.append(
        Paragraph(
            "Inspection records are stored as an immutable history. Photographs are retained as evidence "
            "against the equipment and, where applicable, the specific inspection record.",
            STYLE_SMALL,
        )
    )

    doc.build(
        story,
        onFirstPage=lambda c, d: _draw_page(c, d, title=title, logo=logo),
        onLaterPages=lambda c, d: _draw_page(c, d, title=title, logo=logo),
        canvasmaker=NumberedCanvas,
    )
    return buffer.getvalue()
