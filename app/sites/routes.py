"""Site management and workspace routes."""
from __future__ import annotations

from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..extensions import db
from ..models import Equipment, EquipmentCategory, EquipmentStatus, Inspection, Photo, Site, User, utcnow
from ..services.activity import log_activity
from ..services.permissions import (
    accessible_sites_query,
    can_manage_site,
    require_permission,
    require_site_access,
)
from ..services.settings import overdue_days
from ..services.utils import get_page, record_recent_site
from . import bp
from .forms import SiteForm

TABS = {"overview", "equipment", "inspections", "photos", "reports", "information"}


def _assignable_users():
    return (
        User.query.filter(User.is_active.is_(True), User.role.has(name="user") | User.role.has(name="supervisor"))
        .order_by(User.first_name, User.last_name)
        .all()
    )


def _site_or_404(site_id: int) -> Site:
    site = db.session.get(Site, site_id)
    if site is None:
        abort(404)
    return site


@bp.route("/")
@login_required
def list_sites():
    q = (request.args.get("q") or "").strip()
    archived = request.args.get("archived") == "1" and current_user.is_admin
    query = accessible_sites_query(current_user)
    if archived:
        query = query.filter(Site.archived_at.isnot(None))
    else:
        query = query.filter(Site.archived_at.is_(None))
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                Site.name.ilike(like),
                Site.client_name.ilike(like),
                Site.reference_number.ilike(like),
                Site.address.ilike(like),
                Site.contact_person.ilike(like),
            )
        )
    query = query.order_by(Site.created_at.desc())
    pagination = query.paginate(page=get_page(), per_page=12, error_out=False)

    return render_template(
        "sites/list.html",
        pagination=pagination,
        sites=pagination.items,
        q=q,
        archived=archived,
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
@require_permission("manage_sites")
def create():
    form = SiteForm()
    form.assigned_user_ids.choices = [(user.id, f"{user.full_name} - {user.role.label}") for user in _assignable_users()]

    if form.validate_on_submit():
        site = Site(
            name=form.name.data.strip(),
            client_name=form.client_name.data.strip(),
            reference_number=form.reference_number.data.strip(),
            address=form.address.data.strip(),
            contact_person=(form.contact_person.data or "").strip() or None,
            contact_phone=(form.contact_phone.data or "").strip() or None,
            contact_email=(form.contact_email.data or "").strip() or None,
            notes=(form.notes.data or "").strip() or None,
            created_by_id=current_user.id,
        )
        if form.assigned_user_ids.data:
            site.assigned_users = User.query.filter(
                User.id.in_(form.assigned_user_ids.data), User.is_active.is_(True)
            ).all()
        db.session.add(site)
        db.session.flush()
        log_activity(
            "site.create",
            f"Created site {site.name} ({site.reference_number}).",
            entity_type="site",
            entity_id=site.id,
        )
        db.session.commit()
        record_recent_site(site.id)
        flash(f"Site {site.name} created.", "success")
        return redirect(url_for("sites.detail", site_id=site.id))

    return render_template("sites/form.html", form=form, site=None, is_admin=current_user.is_admin)


@bp.route("/<int:site_id>")
@login_required
def detail(site_id: int):
    site = _site_or_404(site_id)
    require_site_access(site)
    if site.is_archived and not current_user.is_admin:
        abort(404)
    record_recent_site(site.id)

    tab = request.args.get("tab", "overview")
    if tab not in TABS:
        tab = "overview"

    equipment_q = (request.args.get("q") or "").strip()
    equipment_status = request.args.get("status") or ""
    category_id = request.args.get("category_id", type=int)

    equipment_query = Equipment.query.filter_by(site_id=site.id, archived_at=None)
    if equipment_q:
        like = f"%{equipment_q}%"
        equipment_query = equipment_query.filter(
            or_(
                Equipment.name.ilike(like),
                Equipment.serial_number.ilike(like),
                Equipment.asset_number.ilike(like),
                Equipment.manufacturer.ilike(like),
                Equipment.model.ilike(like),
            )
        )
    if equipment_status:
        equipment_query = equipment_query.filter(Equipment.status == equipment_status)
    if category_id:
        equipment_query = equipment_query.filter(Equipment.category_id == category_id)
    site_equipment = equipment_query.order_by(Equipment.name).all()

    inspections = (
        Inspection.query.join(Equipment)
        .filter(Equipment.site_id == site.id, Equipment.archived_at.is_(None))
        .order_by(Inspection.inspection_date.desc(), Inspection.id.desc())
        .limit(200)
        .all()
    )
    photos = Photo.query.filter_by(site_id=site.id).order_by(Photo.created_at.desc()).limit(200).all()

    status_counts = {
        status.value: Equipment.query.filter_by(site_id=site.id, archived_at=None, status=status).count()
        for status in EquipmentStatus
    }
    cutoff = date.today() - timedelta(days=overdue_days())
    stats = {
        "equipment": Equipment.query.filter_by(site_id=site.id, archived_at=None).count(),
        "inspections": len(inspections),
        "photos": len(photos),
        "inspected": Inspection.query.join(Equipment)
        .filter(Equipment.site_id == site.id, Equipment.archived_at.is_(None))
        .with_entities(Inspection.equipment_id)
        .distinct()
        .count(),
        "attention": Equipment.query.filter(
            Equipment.site_id == site.id,
            Equipment.archived_at.is_(None),
            or_(
                Equipment.status.in_([EquipmentStatus.FAILED, EquipmentStatus.REQUIRES_ATTENTION]),
                Equipment.inspection_date < cutoff,
            ),
        ).count(),
    }

    recent_inspections = inspections[:6]
    recent_photos = photos[:8]

    return render_template(
        "sites/detail.html",
        site=site,
        tab=tab,
        site_equipment=site_equipment,
        inspections=inspections,
        photos=photos,
        recent_inspections=recent_inspections,
        recent_photos=recent_photos,
        status_counts=status_counts,
        stats=stats,
        categories=EquipmentCategory.query.filter_by(is_active=True).order_by(EquipmentCategory.name).all(),
        statuses=list(EquipmentStatus),
        filters={
            "q": equipment_q,
            "status": equipment_status,
            "category_id": category_id,
        },
        can_manage=can_manage_site(current_user, site),
    )


@bp.route("/<int:site_id>/edit", methods=["GET", "POST"])
@login_required
def edit(site_id: int):
    site = _site_or_404(site_id)
    if site.is_archived:
        abort(404)
    if not can_manage_site(current_user, site):
        abort(403)

    form = SiteForm(obj=site, current_site=site)
    form.assigned_user_ids.choices = [(user.id, f"{user.full_name} - {user.role.label}") for user in _assignable_users()]
    if request.method == "GET":
        form.assigned_user_ids.data = [user.id for user in site.assigned_users if not user.is_admin]

    if form.validate_on_submit():
        site.name = form.name.data.strip()
        site.client_name = form.client_name.data.strip()
        site.reference_number = form.reference_number.data.strip()
        site.address = form.address.data.strip()
        site.contact_person = (form.contact_person.data or "").strip() or None
        site.contact_phone = (form.contact_phone.data or "").strip() or None
        site.contact_email = (form.contact_email.data or "").strip() or None
        site.notes = (form.notes.data or "").strip() or None
        if current_user.is_admin:
            selected = form.assigned_user_ids.data or []
            site.assigned_users = (
                User.query.filter(User.id.in_(selected), User.is_active.is_(True)).all() if selected else []
            )
        log_activity(
            "site.update",
            f"Updated site {site.name} ({site.reference_number}).",
            entity_type="site",
            entity_id=site.id,
        )
        db.session.commit()
        flash("Site details updated.", "success")
        return redirect(url_for("sites.detail", site_id=site.id, tab="information"))

    return render_template("sites/form.html", form=form, site=site, is_admin=current_user.is_admin)


@bp.route("/<int:site_id>/archive", methods=["POST"])
@login_required
@require_permission("delete_sites")
def archive(site_id: int):
    site = _site_or_404(site_id)
    if not current_user.is_admin:
        abort(403)
    require_site_access(site)
    if site.is_archived:
        flash("That site is already archived.", "warning")
    else:
        site.archived_at = utcnow()
        site.archived_by_id = current_user.id
        log_activity(
            "site.archive",
            f"Archived site {site.name} ({site.reference_number}).",
            entity_type="site",
            entity_id=site.id,
        )
        db.session.commit()
        flash(f"Site {site.name} archived. Historical records are retained.", "success")
    return redirect(url_for("sites.list_sites"))


@bp.route("/<int:site_id>/restore", methods=["POST"])
@login_required
@require_permission("delete_sites")
def restore(site_id: int):
    if not current_user.is_admin:
        abort(403)
    site = _site_or_404(site_id)
    if site.is_archived:
        site.archived_at = None
        site.archived_by_id = None
        log_activity(
            "site.restore",
            f"Restored site {site.name} ({site.reference_number}).",
            entity_type="site",
            entity_id=site.id,
        )
        db.session.commit()
        flash(f"Site {site.name} restored.", "success")
        return redirect(url_for("sites.detail", site_id=site.id))
    return redirect(url_for("sites.list_sites"))
