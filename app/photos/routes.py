"""Photograph upload, deletion and protected media delivery."""
from __future__ import annotations

import io

from flask import abort, flash, redirect, request, send_file, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Equipment, Inspection, Photo, Site
from ..services.activity import log_activity
from ..services.permissions import can_delete_photo, require_permission, require_site_access
from ..services.photo_service import PhotoBatchError, add_photos, remove_photo
from ..services.storage import get_storage
from ..services.utils import is_safe_redirect
from . import bp
from .forms import PhotoUploadForm


def _redirect_back(photo: Photo | None = None, equipment: Equipment | None = None, site: Site | None = None):
    target = request.form.get("next") or request.args.get("next")
    if is_safe_redirect(target):
        return redirect(target)
    if photo is not None:
        if photo.inspection_id:
            return redirect(url_for("inspections.detail", inspection_id=photo.inspection_id))
        if photo.equipment_id:
            return redirect(url_for("equipment.detail", equipment_id=photo.equipment_id))
        return redirect(url_for("sites.detail", site_id=photo.site_id, tab="photos"))
    if equipment is not None:
        return redirect(url_for("equipment.detail", equipment_id=equipment.id))
    if site is not None:
        return redirect(url_for("sites.detail", site_id=site.id, tab="photos"))
    return redirect(url_for("main.dashboard"))


@bp.route("/sites/<int:site_id>/photos", methods=["POST"])
@login_required
@require_permission("upload_photos")
def upload_site_photo(site_id: int):
    site = db.session.get(Site, site_id)
    if site is None or site.is_archived:
        abort(404)
    require_site_access(site)

    form = PhotoUploadForm()
    if form.validate_on_submit():
        try:
            photos = add_photos(
                form.photos.data,
                site=site,
                caption=form.caption.data,
                uploaded_by=current_user,
            )
        except PhotoBatchError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        else:
            log_activity(
                "photo.upload",
                f"Uploaded {len(photos)} site photograph(s) to {site.name}.",
                entity_type="site",
                entity_id=site.id,
            )
            db.session.commit()
            flash(f"{len(photos)} photograph(s) uploaded.", "success")
    else:
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")

    return _redirect_back(site=site)


@bp.route("/equipment/<int:equipment_id>/photos", methods=["POST"])
@login_required
@require_permission("upload_photos")
def upload_equipment_photo(equipment_id: int):
    equipment = db.session.get(Equipment, equipment_id)
    if equipment is None or equipment.is_archived:
        abort(404)
    require_site_access(equipment.site)

    form = PhotoUploadForm()
    if form.validate_on_submit():
        try:
            photos = add_photos(
                form.photos.data,
                site=equipment.site,
                equipment=equipment,
                caption=form.caption.data,
                uploaded_by=current_user,
            )
        except PhotoBatchError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        else:
            log_activity(
                "photo.upload",
                f"Uploaded {len(photos)} photograph(s) for {equipment.name}.",
                entity_type="equipment",
                entity_id=equipment.id,
            )
            db.session.commit()
            flash(f"{len(photos)} photograph(s) uploaded.", "success")
    else:
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")

    return _redirect_back(equipment=equipment)


@bp.route("/inspections/<int:inspection_id>/photos", methods=["POST"])
@login_required
@require_permission("upload_photos")
def upload_inspection_photo(inspection_id: int):
    inspection = db.session.get(Inspection, inspection_id)
    if inspection is None:
        abort(404)
    equipment = inspection.equipment
    require_site_access(equipment.site)

    form = PhotoUploadForm()
    if form.validate_on_submit():
        try:
            photos = add_photos(
                form.photos.data,
                site=equipment.site,
                equipment=equipment,
                inspection=inspection,
                caption=form.caption.data,
                uploaded_by=current_user,
            )
        except PhotoBatchError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        else:
            log_activity(
                "photo.upload",
                f"Uploaded {len(photos)} inspection photograph(s) for {equipment.name}.",
                entity_type="inspection",
                entity_id=inspection.id,
            )
            db.session.commit()
            flash(f"{len(photos)} photograph(s) uploaded.", "success")
    else:
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")

    return redirect(url_for("inspections.detail", inspection_id=inspection.id))


@bp.route("/photos/<int:photo_id>/delete", methods=["POST"])
@login_required
def delete(photo_id: int):
    photo = db.session.get(Photo, photo_id)
    if photo is None:
        abort(404)
    require_site_access(photo.site)
    if not can_delete_photo(current_user, photo):
        abort(403)

    description = f"Deleted photograph from {photo.site.name}"
    if photo.equipment_item:
        description += f" / {photo.equipment_item.name}"
    if photo.inspection_id:
        description += f" (inspection record #{photo.inspection_id})"

    log_activity(
        "photo.delete",
        description + ".",
        entity_type="site",
        entity_id=photo.site_id,
    )
    remove_photo(photo)
    db.session.commit()
    flash("Photograph deleted.", "success")
    return _redirect_back(photo=photo)


@bp.route("/media/<int:photo_id>")
@bp.route("/media/<int:photo_id>/<variant>")
@login_required
def media(photo_id: int, variant: str | None = None):
    photo = db.session.get(Photo, photo_id)
    if photo is None:
        abort(404)
    require_site_access(photo.site)

    key = photo.thumbnail_key if variant == "thumb" else photo.storage_key
    if not key:
        abort(404)

    download = request.args.get("download") == "1"
    storage = get_storage()
    if not download:
        external = storage.url(key)
        if external:
            return redirect(external)

    try:
        data = storage.read(key)
    except Exception:
        abort(404)

    filename = photo.original_filename or f"photo-{photo.id}.jpg"
    return send_file(
        io.BytesIO(data),
        mimetype="image/jpeg" if variant == "thumb" else (photo.content_type or "image/jpeg"),
        as_attachment=download,
        download_name=filename,
        max_age=3600,
    )
