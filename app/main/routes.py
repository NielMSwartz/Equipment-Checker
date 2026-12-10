"""Dashboard, global search, PWA and health routes."""
from __future__ import annotations

import io
import os
from datetime import date, timedelta

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import and_, or_, select, text

from ..extensions import db
from ..models import (
    ActivityLog,
    Equipment,
    EquipmentCategory,
    EquipmentStatus,
    Inspection,
    Photo,
    Site,
    utcnow,
)
from ..services.permissions import (
    accessible_site_ids,
    accessible_sites_query,
    can_access_site,
    user_can_generate_reports,
)
from ..services.settings import logo_key, overdue_days
from ..services.storage import get_storage
from ..services.utils import get_page, parse_date
from . import bp


def _equipment_base_query():
    """Active equipment in active sites that the current user may access."""
    query = Equipment.query.join(Site).filter(
        Equipment.archived_at.is_(None),
        Site.archived_at.is_(None),
    )
    if not (current_user.is_admin or current_user.has_permission("view_all_sites")):
        ids = accessible_site_ids(current_user)
        if not ids:
            from sqlalchemy import false

            return query.filter(false())
        query = query.filter(Site.id.in_(ids))
    return query


def _inspection_base_query():
    query = Inspection.query.join(Equipment).join(Site).filter(
        Equipment.archived_at.is_(None),
        Site.archived_at.is_(None),
    )
    if not (current_user.is_admin or current_user.has_permission("view_all_sites")):
        ids = accessible_site_ids(current_user)
        if not ids:
            from sqlalchemy import false

            return query.filter(false())
        query = query.filter(Site.id.in_(ids))
    return query


@bp.route("/")
@login_required
def dashboard():
    sites_query = accessible_sites_query(current_user).filter(Site.archived_at.is_(None))
    equipment_query = _equipment_base_query()
    inspection_query = _inspection_base_query()

    total_sites = sites_query.count()
    total_equipment = equipment_query.count()
    inspected_count = (
        inspection_query.with_entities(Inspection.equipment_id).distinct().count()
    )
    passed = equipment_query.filter(Equipment.status == EquipmentStatus.PASSED).count()
    failed = equipment_query.filter(Equipment.status == EquipmentStatus.FAILED).count()
    attention = equipment_query.filter(Equipment.status == EquipmentStatus.REQUIRES_ATTENTION).count()
    pending = equipment_query.filter(
        Equipment.status.in_([EquipmentStatus.PENDING_INSPECTION, EquipmentStatus.NOT_INSPECTED])
    ).count()

    cutoff = date.today() - timedelta(days=overdue_days())
    overdue = equipment_query.filter(
        Equipment.inspection_date.isnot(None), Equipment.inspection_date < cutoff
    ).count()

    attention_equipment = (
        equipment_query.filter(
            or_(
                Equipment.status == EquipmentStatus.FAILED,
                Equipment.status == EquipmentStatus.REQUIRES_ATTENTION,
                and_(Equipment.inspection_date.isnot(None), Equipment.inspection_date < cutoff),
            )
        )
        .order_by(Equipment.inspection_date.asc().nullsfirst())
        .limit(6)
        .all()
    )

    recent_sites = sites_query.order_by(Site.created_at.desc()).limit(5).all()
    recent_equipment = equipment_query.order_by(Equipment.created_at.desc()).limit(6).all()

    if current_user.is_admin:
        recent_activity = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(10).all()
    else:
        recent_activity = (
            ActivityLog.query.filter(ActivityLog.user_id == current_user.id)
            .order_by(ActivityLog.created_at.desc())
            .limit(10)
            .all()
        )

    recent_ids = [int(value) for value in request.cookies.get("x", "").split(",") if value.isdigit()]
    from flask import session

    recent_ids = [int(value) for value in session.get("recent_sites", []) if str(value).isdigit()]
    recent_sites_accessed = []
    if recent_ids:
        found = sites_query.filter(Site.id.in_(recent_ids)).all()
        lookup = {site.id: site for site in found}
        recent_sites_accessed = [lookup[site_id] for site_id in recent_ids if site_id in lookup]

    from ..services.utils import utc_to_local

    hour = utc_to_local(utcnow()).hour
    if hour < 12:
        greeting = "Good morning"
    elif hour < 17:
        greeting = "Good afternoon"
    else:
        greeting = "Good evening"

    return render_template(
        "main/dashboard.html",
        greeting=greeting,
        stats={
            "sites": total_sites,
            "equipment": total_equipment,
            "inspected": inspected_count,
            "passed": passed,
            "failed": failed,
            "attention": attention,
            "pending": pending,
            "overdue": overdue,
        },
        recent_sites=recent_sites,
        recent_equipment=recent_equipment,
        recent_activity=recent_activity,
        attention_equipment=attention_equipment,
        recent_sites_accessed=recent_sites_accessed,
        overdue_days=overdue_days(),
        can_generate_reports=user_can_generate_reports(current_user),
    )


@bp.route("/search")
@login_required
def search():
    q = (request.args.get("q") or "").strip()
    site_id = request.args.get("site_id", type=int)
    category_id = request.args.get("category_id", type=int)
    status = request.args.get("status") or ""
    inspector = (request.args.get("inspector") or "").strip()
    date_from = parse_date(request.args.get("date_from"))
    date_to = parse_date(request.args.get("date_to"))

    sites_query = accessible_sites_query(current_user).filter(Site.archived_at.is_(None))
    equipment_query = _equipment_base_query()

    if q:
        like = f"%{q}%"
        sites_query = sites_query.filter(
            or_(
                Site.name.ilike(like),
                Site.client_name.ilike(like),
                Site.reference_number.ilike(like),
                Site.contact_person.ilike(like),
            )
        )
        equipment_query = equipment_query.outerjoin(EquipmentCategory).filter(
            or_(
                Equipment.name.ilike(like),
                Equipment.serial_number.ilike(like),
                Equipment.asset_number.ilike(like),
                Equipment.manufacturer.ilike(like),
                Equipment.model.ilike(like),
                EquipmentCategory.name.ilike(like),
            )
        )

    if site_id:
        equipment_query = equipment_query.filter(Site.id == site_id)
    if category_id:
        equipment_query = equipment_query.filter(Equipment.category_id == category_id)
    if status:
        equipment_query = equipment_query.filter(Equipment.status == status)
    if inspector:
        equipment_query = equipment_query.filter(Equipment.inspector_name.ilike(f"%{inspector}%"))
    if date_from:
        equipment_query = equipment_query.filter(Equipment.inspection_date >= date_from)
    if date_to:
        equipment_query = equipment_query.filter(Equipment.inspection_date <= date_to)

    has_filters = any([q, site_id, category_id, status, inspector, date_from, date_to])
    sites = sites_query.order_by(Site.name).limit(30).all() if has_filters else []
    equipment = equipment_query.order_by(Equipment.name).limit(100).all() if has_filters else []

    return render_template(
        "main/search.html",
        q=q,
        sites=sites,
        equipment=equipment,
        accessible_sites=accessible_sites_query(current_user)
        .filter(Site.archived_at.is_(None))
        .order_by(Site.name)
        .all(),
        categories=EquipmentCategory.query.filter_by(is_active=True).order_by(EquipmentCategory.name).all(),
        statuses=list(EquipmentStatus),
        selected={
            "site_id": site_id,
            "category_id": category_id,
            "status": status,
            "inspector": inspector,
            "date_from": request.args.get("date_from", ""),
            "date_to": request.args.get("date_to", ""),
        },
        has_filters=has_filters,
    )


@bp.route("/manifest.webmanifest")
def manifest():
    path = os.path.join(current_app.static_folder, "manifest.webmanifest")
    response = send_file(path, mimetype="application/manifest+json")
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@bp.route("/sw.js")
def service_worker():
    path = os.path.join(current_app.static_folder, "sw.js")
    response = send_file(path, mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@bp.route("/offline")
def offline():
    return render_template("offline.html")


@bp.route("/branding/logo")
def branding_logo():
    key = logo_key()
    if key:
        try:
            data = get_storage().read(key)
            response = send_file(io.BytesIO(data), mimetype="image/jpeg", max_age=86400)
            return response
        except Exception:
            current_app.logger.warning("Unable to read branding logo", exc_info=True)
    return redirect(url_for("static", filename="img/logo.png"))


@bp.route("/healthz")
def healthz():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok", time=utcnow().isoformat())
    except Exception:
        current_app.logger.exception("Health check failed")
        return jsonify(status="error"), 503
