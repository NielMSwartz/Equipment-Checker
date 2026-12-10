"""PDF and Excel report download routes."""
from __future__ import annotations

import io
from datetime import date

from flask import abort, current_app, flash, redirect, send_file, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import Equipment, Site
from ..services.activity import log_activity
from ..services.permissions import require_site_access, user_can_generate_reports
from . import bp
from .excel import build_site_workbook
from .pdf import build_equipment_report, build_site_report


def _require_report_access():
    if not user_can_generate_reports(current_user):
        abort(403)


def _filename(parts: list[str], extension: str) -> str:
    stem = "-".join(part for part in parts if part)
    stem = secure_filename(stem) or "inspection-report"
    return f"{stem}-{date.today().isoformat()}.{extension}"


def _site(site_id: int) -> Site:
    site = db.session.get(Site, site_id)
    if site is None:
        abort(404)
    require_site_access(site)
    return site


def _equipment(equipment_id: int) -> Equipment:
    equipment = db.session.get(Equipment, equipment_id)
    if equipment is None:
        abort(404)
    require_site_access(equipment.site)
    return equipment


@bp.route("/sites/<int:site_id>/report.pdf")
@login_required
def site_pdf(site_id: int):
    _require_report_access()
    site = _site(site_id)
    try:
        data = build_site_report(site, current_user.full_name)
    except Exception:
        current_app.logger.exception("Site PDF generation failed")
        flash("The site report could not be generated. Please try again.", "danger")
        return redirect(url_for("sites.detail", site_id=site.id, tab="reports"))

    log_activity(
        "report.site_pdf",
        f"Generated site inspection PDF report for {site.name} ({site.reference_number}).",
        entity_type="site",
        entity_id=site.id,
        commit=True,
    )
    return send_file(
        io.BytesIO(data),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=_filename(["site", site.reference_number, "inspection-report"], "pdf"),
        max_age=0,
    )


@bp.route("/equipment/<int:equipment_id>/report.pdf")
@login_required
def equipment_pdf(equipment_id: int):
    _require_report_access()
    equipment = _equipment(equipment_id)
    try:
        data = build_equipment_report(equipment, current_user.full_name)
    except Exception:
        current_app.logger.exception("Equipment PDF generation failed")
        flash("The equipment report could not be generated. Please try again.", "danger")
        return redirect(url_for("equipment.detail", equipment_id=equipment.id))

    log_activity(
        "report.equipment_pdf",
        f"Generated equipment PDF report for {equipment.name} at {equipment.site.name}.",
        entity_type="equipment",
        entity_id=equipment.id,
        commit=True,
    )
    return send_file(
        io.BytesIO(data),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=_filename([equipment.name, equipment.asset_number, "inspection-report"], "pdf"),
        max_age=0,
    )


@bp.route("/sites/<int:site_id>/register.xlsx")
@login_required
def site_excel(site_id: int):
    _require_report_access()
    site = _site(site_id)
    try:
        data = build_site_workbook(site, current_user.full_name)
    except Exception:
        current_app.logger.exception("Site Excel generation failed")
        flash("The Excel register could not be generated. Please try again.", "danger")
        return redirect(url_for("sites.detail", site_id=site.id, tab="reports"))

    log_activity(
        "report.site_excel",
        f"Exported equipment register for {site.name} ({site.reference_number}) to Excel.",
        entity_type="site",
        entity_id=site.id,
        commit=True,
    )
    return send_file(
        io.BytesIO(data),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=_filename(["site", site.reference_number, "equipment-register"], "xlsx"),
        max_age=0,
    )
