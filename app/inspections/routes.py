"""Inspection history routes.

Inspection records are immutable by design: they are created, viewed and
compared, but never overwritten or deleted through normal application flows.
"""
from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Equipment, Inspection, InspectionResult
from ..services.activity import log_activity
from ..services.inspections import create_inspection
from ..services.permissions import require_permission, require_site_access
from ..services.photo_service import PhotoBatchError, add_photos
from . import bp
from .forms import InspectionForm


def _equipment_or_404(equipment_id: int) -> Equipment:
    equipment = db.session.get(Equipment, equipment_id)
    if equipment is None:
        abort(404)
    return equipment


def _inspection_or_404(inspection_id: int) -> Inspection:
    inspection = db.session.get(Inspection, inspection_id)
    if inspection is None:
        abort(404)
    return inspection


@bp.route("/equipment/<int:equipment_id>/inspections/new", methods=["GET", "POST"])
@login_required
@require_permission("perform_inspections")
def create(equipment_id: int):
    equipment = _equipment_or_404(equipment_id)
    require_site_access(equipment.site)
    if equipment.is_archived:
        abort(404)

    form = InspectionForm()
    if request.method == "GET":
        form.inspector_name.data = current_user.full_name
        form.inspection_date.data = date.today()

    if form.validate_on_submit():
        inspection = create_inspection(
            equipment,
            inspection_date=form.inspection_date.data,
            inspector_name=form.inspector_name.data or current_user.full_name,
            result=InspectionResult(form.result.data),
            notes=form.notes.data,
            observations=form.observations.data,
            created_by=current_user,
            inspector_user=current_user,
        )
        try:
            add_photos(
                form.photos.data,
                site=equipment.site,
                equipment=equipment,
                inspection=inspection,
                uploaded_by=current_user,
            )
        except PhotoBatchError as exc:
            db.session.rollback()
            form.photos.errors.append(str(exc))
            flash(str(exc), "danger")
        else:
            log_activity(
                "inspection.create",
                f"Recorded inspection for {equipment.name} at {equipment.site.name} ({inspection.result.value}).",
                entity_type="inspection",
                entity_id=inspection.id,
            )
            db.session.commit()
            flash("Inspection recorded in the equipment history.", "success")
            return redirect(url_for("equipment.detail", equipment_id=equipment.id))

    return render_template("inspections/form.html", form=form, equipment=equipment, site=equipment.site)


@bp.route("/inspections/<int:inspection_id>")
@login_required
def detail(inspection_id: int):
    inspection = _inspection_or_404(inspection_id)
    equipment = inspection.equipment
    require_site_access(equipment.site)

    ordered = equipment.inspections
    position = next((index for index, item in enumerate(ordered) if item.id == inspection.id), None)
    newer = ordered[position - 1] if position is not None and position > 0 else None
    older = ordered[position + 1] if position is not None and position + 1 < len(ordered) else None

    return render_template(
        "inspections/detail.html",
        inspection=inspection,
        equipment=equipment,
        site=equipment.site,
        newer=newer,
        older=older,
        photos=sorted(inspection.photos, key=lambda photo: photo.created_at),
    )


@bp.route("/equipment/<int:equipment_id>/inspections/compare")
@login_required
def compare(equipment_id: int):
    equipment = _equipment_or_404(equipment_id)
    require_site_access(equipment.site)
    ordered = equipment.inspections
    if len(ordered) < 2:
        flash("At least two inspection records are needed to compare.", "warning")
        return redirect(url_for("equipment.detail", equipment_id=equipment.id))

    left_id = request.args.get("left", type=int) or ordered[1].id
    right_id = request.args.get("right", type=int) or ordered[0].id
    left = next((item for item in ordered if item.id == left_id), None)
    right = next((item for item in ordered if item.id == right_id), None)
    if left is None or right is None:
        abort(404)
    if left.id == right.id:
        flash("Choose two different inspections to compare.", "warning")
        return redirect(url_for("inspections.compare", equipment_id=equipment.id))

    return render_template(
        "inspections/compare.html",
        equipment=equipment,
        site=equipment.site,
        inspections=ordered,
        left=left,
        right=right,
    )
