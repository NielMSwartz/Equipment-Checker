"""Equipment register routes."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..extensions import db
from ..models import (
    Equipment,
    EquipmentCategory,
    EquipmentStatus,
    InspectionResult,
    Site,
    utcnow,
)
from ..services.activity import log_activity
from ..services.inspections import create_inspection
from ..services.permissions import (
    accessible_site_ids,
    can_access_site,
    require_permission,
    require_site_access,
    user_can_generate_reports,
)
from ..services.photo_service import PhotoBatchError, add_photos
from ..services.settings import overdue_days
from ..services.utils import get_page, parse_date
from ..photos.forms import PhotoUploadForm
from . import bp
from .forms import EquipmentForm


def _equipment_or_404(equipment_id: int) -> Equipment:
    equipment = db.session.get(Equipment, equipment_id)
    if equipment is None:
        abort(404)
    return equipment


def _category_choices(include=None):
    categories = EquipmentCategory.query.filter_by(is_active=True).order_by(EquipmentCategory.name).all()
    if include is not None and include not in categories:
        categories = categories + [include]
    return categories


@bp.route("/equipment")
@login_required
def list_equipment():
    q = (request.args.get("q") or "").strip()
    status = request.args.get("status") or ""
    category_id = request.args.get("category_id", type=int)
    site_id = request.args.get("site_id", type=int)
    inspector = (request.args.get("inspector") or "").strip()
    date_from = parse_date(request.args.get("date_from"))
    date_to = parse_date(request.args.get("date_to"))

    query = Equipment.query.join(Site).filter(
        Equipment.archived_at.is_(None),
        Site.archived_at.is_(None),
    )
    if not (current_user.is_admin or current_user.has_permission("view_all_sites")):
        ids = accessible_site_ids(current_user)
        if not ids:
            from sqlalchemy import false

            query = query.filter(false())
        else:
            query = query.filter(Site.id.in_(ids))

    if q:
        like = f"%{q}%"
        query = query.outerjoin(EquipmentCategory).filter(
            or_(
                Equipment.name.ilike(like),
                Equipment.serial_number.ilike(like),
                Equipment.asset_number.ilike(like),
                Equipment.manufacturer.ilike(like),
                Equipment.model.ilike(like),
                EquipmentCategory.name.ilike(like),
                Site.name.ilike(like),
                Site.reference_number.ilike(like),
            )
        )
    if status:
        query = query.filter(Equipment.status == status)
    if category_id:
        query = query.filter(Equipment.category_id == category_id)
    if site_id:
        query = query.filter(Site.id == site_id)
    if inspector:
        query = query.filter(Equipment.inspector_name.ilike(f"%{inspector}%"))
    if date_from:
        query = query.filter(Equipment.inspection_date >= date_from)
    if date_to:
        query = query.filter(Equipment.inspection_date <= date_to)

    pagination = query.order_by(Equipment.name).paginate(page=get_page(), per_page=20, error_out=False)

    sites = (
        Site.query.filter(Site.archived_at.is_(None))
        .order_by(Site.name)
        .all()
    )
    if not (current_user.is_admin or current_user.has_permission("view_all_sites")):
        allowed = set(accessible_site_ids(current_user))
        sites = [site for site in sites if site.id in allowed]

    return render_template(
        "equipment/list.html",
        pagination=pagination,
        equipment=pagination.items,
        sites=sites,
        categories=EquipmentCategory.query.filter_by(is_active=True).order_by(EquipmentCategory.name).all(),
        statuses=list(EquipmentStatus),
        filters={
            "q": q,
            "status": status,
            "category_id": category_id,
            "site_id": site_id,
            "inspector": inspector,
            "date_from": request.args.get("date_from", ""),
            "date_to": request.args.get("date_to", ""),
        },
    )


@bp.route("/sites/<int:site_id>/equipment/new", methods=["GET", "POST"])
@login_required
@require_permission("create_equipment")
def create(site_id: int):
    site = db.session.get(Site, site_id)
    if site is None or site.is_archived:
        abort(404)
    require_site_access(site)

    categories = _category_choices()
    form = EquipmentForm(categories=categories)
    if request.method == "GET":
        form.inspector_name.data = current_user.full_name
        form.inspection_date.data = date.today()
        form.status.data = EquipmentStatus.PENDING_INSPECTION.value

    if form.validate_on_submit():
        equipment = Equipment(
            site_id=site.id,
            category_id=form.category_id.data,
            name=form.name.data.strip(),
            serial_number=(form.serial_number.data or "").strip() or None,
            asset_number=(form.asset_number.data or "").strip() or None,
            manufacturer=(form.manufacturer.data or "").strip() or None,
            model=(form.model.data or "").strip() or None,
            status=EquipmentStatus(form.status.data),
            observations=(form.observations.data or "").strip() or None,
            created_by_id=current_user.id,
        )
        db.session.add(equipment)
        db.session.flush()

        try:
            if form.inspection_date.data and form.initial_result.data:
                create_inspection(
                    equipment,
                    inspection_date=form.inspection_date.data,
                    inspector_name=form.inspector_name.data or current_user.full_name,
                    result=InspectionResult(form.initial_result.data),
                    notes=form.initial_notes.data,
                    created_by=current_user,
                    inspector_user=current_user,
                )
            add_photos(
                form.photos.data,
                site=site,
                equipment=equipment,
                uploaded_by=current_user,
            )
        except PhotoBatchError as exc:
            db.session.rollback()
            form.photos.errors.append(str(exc))
            flash(str(exc), "danger")
        else:
            log_activity(
                "equipment.create",
                f"Registered {equipment.name} at {site.name} ({site.reference_number}).",
                entity_type="equipment",
                entity_id=equipment.id,
            )
            db.session.commit()
            flash(f"{equipment.name} registered at {site.name}.", "success")
            return redirect(url_for("equipment.detail", equipment_id=equipment.id))

    return render_template(
        "equipment/form.html",
        form=form,
        site=site,
        equipment=None,
        categories=categories,
    )


@bp.route("/equipment/<int:equipment_id>")
@login_required
def detail(equipment_id: int):
    equipment = _equipment_or_404(equipment_id)
    require_site_access(equipment.site)
    if equipment.is_archived and not current_user.is_admin:
        abort(404)

    cutoff = date.today() - timedelta(days=overdue_days())
    is_overdue = bool(
        equipment.inspection_date
        and equipment.inspection_date < cutoff
        and not equipment.is_archived
    )

    photo_form = PhotoUploadForm()
    photos = sorted(equipment.photos, key=lambda photo: photo.created_at, reverse=True)

    return render_template(
        "equipment/detail.html",
        equipment=equipment,
        site=equipment.site,
        latest=equipment.latest_inspection,
        photos=photos,
        photo_form=photo_form,
        is_overdue=is_overdue,
        can_edit=current_user.has_permission("edit_equipment"),
        can_delete=current_user.has_permission("delete_equipment"),
        can_generate_reports=user_can_generate_reports(current_user),
    )


@bp.route("/equipment/<int:equipment_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("edit_equipment")
def edit(equipment_id: int):
    equipment = _equipment_or_404(equipment_id)
    require_site_access(equipment.site)
    if equipment.is_archived:
        abort(404)

    categories = _category_choices(include=equipment.category)
    form = EquipmentForm(obj=equipment, categories=categories, is_edit=True)
    # Status is derived from inspection history and is never hand-edited.
    form.status.data = equipment.status.value

    if form.validate_on_submit():
        form.status.data = equipment.status.value
        equipment.name = form.name.data.strip()
        equipment.category_id = form.category_id.data
        equipment.serial_number = (form.serial_number.data or "").strip() or None
        equipment.asset_number = (form.asset_number.data or "").strip() or None
        equipment.manufacturer = (form.manufacturer.data or "").strip() or None
        equipment.model = (form.model.data or "").strip() or None
        equipment.observations = (form.observations.data or "").strip() or None
        log_activity(
            "equipment.update",
            f"Updated equipment {equipment.name} at {equipment.site.name}.",
            entity_type="equipment",
            entity_id=equipment.id,
        )
        db.session.commit()
        flash("Equipment details updated.", "success")
        return redirect(url_for("equipment.detail", equipment_id=equipment.id))

    return render_template(
        "equipment/form.html",
        form=form,
        site=equipment.site,
        equipment=equipment,
        categories=categories,
    )


@bp.route("/equipment/<int:equipment_id>/archive", methods=["POST"])
@login_required
@require_permission("delete_equipment")
def archive(equipment_id: int):
    equipment = _equipment_or_404(equipment_id)
    require_site_access(equipment.site)
    if equipment.is_archived:
        flash("That equipment record is already archived.", "warning")
    else:
        equipment.archived_at = utcnow()
        equipment.archived_by_id = current_user.id
        log_activity(
            "equipment.archive",
            f"Archived equipment {equipment.name} at {equipment.site.name}.",
            entity_type="equipment",
            entity_id=equipment.id,
        )
        db.session.commit()
        flash(f"{equipment.name} archived. Inspection history is retained.", "success")
    return redirect(url_for("sites.detail", site_id=equipment.site_id, tab="equipment"))


@bp.route("/equipment/<int:equipment_id>/restore", methods=["POST"])
@login_required
def restore(equipment_id: int):
    if not current_user.is_admin:
        abort(403)
    equipment = _equipment_or_404(equipment_id)
    if equipment.is_archived:
        equipment.archived_at = None
        equipment.archived_by_id = None
        log_activity(
            "equipment.update",
            f"Restored equipment {equipment.name} at {equipment.site.name}.",
            entity_type="equipment",
            entity_id=equipment.id,
        )
        db.session.commit()
        flash(f"{equipment.name} restored.", "success")
    return redirect(url_for("equipment.detail", equipment_id=equipment.id))
