"""Administration: users, categories, settings and activity log."""
from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..extensions import db
from ..models import ActivityLog, AppSetting, EquipmentCategory, Role, Site, User
from ..services.activity import log_activity
from ..services.permissions import require_permission
from ..services.settings import (
    get_setting,
    invalidate_cache,
    logo_key,
    organisation_name,
    overdue_days,
    report_footer,
)
from ..services.storage import ImageValidationError, get_storage, store_branding_image
from ..services.utils import get_page, parse_date
from . import bp
from .forms import CategoryForm, SettingsForm, UserForm


@bp.route("/")
@login_required
@require_permission("manage_users")
def index():
    return redirect(url_for("admin.users"))


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@bp.route("/users")
@login_required
@require_permission("manage_users")
def users():
    q = (request.args.get("q") or "").strip()
    role_id = request.args.get("role_id", type=int)
    status = request.args.get("status") or ""
    query = User.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                User.first_name.ilike(like),
                User.last_name.ilike(like),
                User.email.ilike(like),
            )
        )
    if role_id:
        query = query.filter(User.role_id == role_id)
    if status == "active":
        query = query.filter(User.is_active.is_(True))
    elif status == "inactive":
        query = query.filter(User.is_active.is_(False))

    pagination = query.order_by(User.last_name, User.first_name).paginate(
        page=get_page(), per_page=20, error_out=False
    )
    return render_template(
        "admin/users.html",
        pagination=pagination,
        users=pagination.items,
        roles=Role.query.order_by(Role.name).all(),
        q=q,
        role_id=role_id,
        status=status,
    )


def _user_form_choices(form: UserForm):
    form.role_id.choices = [(role.id, role.label) for role in Role.query.order_by(Role.name).all()]
    form.assigned_site_ids.choices = [
        (site.id, f"{site.name} ({site.reference_number})")
        for site in Site.query.filter(Site.archived_at.is_(None)).order_by(Site.name).all()
    ]


def _active_admin_count() -> int:
    return User.query.join(Role).filter(Role.name == "admin", User.is_active.is_(True)).count()


@bp.route("/users/new", methods=["GET", "POST"])
@login_required
@require_permission("manage_users")
def create_user():
    form = UserForm(is_create=True)
    _user_form_choices(form)
    if form.validate_on_submit():
        user = User(
            email=form.email.data.strip().lower(),
            first_name=form.first_name.data.strip(),
            last_name=form.last_name.data.strip(),
            role_id=form.role_id.data,
            can_generate_reports=form.can_generate_reports.data,
            is_active=form.is_active.data,
        )
        user.set_password(form.password.data)
        if form.assigned_site_ids.data:
            user.assigned_sites = Site.query.filter(Site.id.in_(form.assigned_site_ids.data)).all()
        db.session.add(user)
        db.session.flush()
        log_activity(
            "user.create",
            f"Created user {user.full_name} ({user.email}) with role {user.role.label}.",
            entity_type="user",
            entity_id=user.id,
        )
        db.session.commit()
        flash(f"User {user.full_name} created.", "success")
        return redirect(url_for("admin.users"))

    return render_template("admin/user_form.html", form=form, user=None)


@bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
@require_permission("manage_users")
def edit_user(user_id: int):
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    form = UserForm(obj=user)
    form.user_id = user.id
    _user_form_choices(form)
    if request.method == "GET":
        form.assigned_site_ids.data = [site.id for site in user.assigned_sites]

    if form.validate_on_submit():
        new_role = db.session.get(Role, form.role_id.data)
        if new_role is None:
            abort(400)

        if user.id == current_user.id and (new_role.name != "admin" or not form.is_active.data):
            flash("You cannot remove your own administrator access or deactivate your account.", "danger")
            return render_template("admin/user_form.html", form=form, user=user)

        if user.is_admin and user.is_active and (new_role.name != "admin" or not form.is_active.data):
            if _active_admin_count() <= 1:
                flash("At least one active administrator account must remain.", "danger")
                return render_template("admin/user_form.html", form=form, user=user)

        user.first_name = form.first_name.data.strip()
        user.last_name = form.last_name.data.strip()
        user.email = form.email.data.strip().lower()
        user.role_id = new_role.id
        user.can_generate_reports = form.can_generate_reports.data
        user.is_active = form.is_active.data
        if form.password.data:
            user.set_password(form.password.data)
        selected = form.assigned_site_ids.data or []
        user.assigned_sites = Site.query.filter(Site.id.in_(selected)).all() if selected else []
        log_activity(
            "user.update",
            f"Updated user {user.full_name} ({user.email}).",
            entity_type="user",
            entity_id=user.id,
        )
        db.session.commit()
        flash(f"User {user.full_name} updated.", "success")
        return redirect(url_for("admin.users"))

    return render_template("admin/user_form.html", form=form, user=user)


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@login_required
@require_permission("manage_users")
def toggle_user(user_id: int):
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    if user.id == current_user.id:
        flash("You cannot deactivate your own account.", "danger")
        return redirect(url_for("admin.users"))
    if user.is_admin and user.is_active and _active_admin_count() <= 1:
        flash("At least one active administrator account must remain.", "danger")
        return redirect(url_for("admin.users"))
    user.is_active = not user.is_active
    log_activity(
        "user.update",
        f"{'Activated' if user.is_active else 'Deactivated'} user {user.full_name} ({user.email}).",
        entity_type="user",
        entity_id=user.id,
    )
    db.session.commit()
    flash(f"{user.full_name} {'activated' if user.is_active else 'deactivated'}.", "success")
    return redirect(url_for("admin.users"))


# ---------------------------------------------------------------------------
# Equipment categories
# ---------------------------------------------------------------------------
@bp.route("/categories", methods=["GET", "POST"])
@login_required
@require_permission("manage_categories")
def categories():
    form = CategoryForm()
    if form.validate_on_submit():
        category = EquipmentCategory(
            name=form.name.data.strip(),
            description=(form.description.data or "").strip() or None,
            is_active=form.is_active.data,
        )
        db.session.add(category)
        db.session.flush()
        log_activity(
            "category.create",
            f"Created equipment category {category.name}.",
            entity_type="category",
            entity_id=category.id,
        )
        db.session.commit()
        flash(f"Category {category.name} created.", "success")
        return redirect(url_for("admin.categories"))

    return render_template(
        "admin/categories.html",
        form=form,
        categories=EquipmentCategory.query.order_by(EquipmentCategory.name).all(),
    )


@bp.route("/categories/<int:category_id>/edit", methods=["POST"])
@login_required
@require_permission("manage_categories")
def edit_category(category_id: int):
    category = db.session.get(EquipmentCategory, category_id)
    if category is None:
        abort(404)
    form = CategoryForm(category_id=category.id)
    if form.validate_on_submit():
        category.name = form.name.data.strip()
        category.description = (form.description.data or "").strip() or None
        category.is_active = form.is_active.data
        log_activity(
            "category.update",
            f"Updated equipment category {category.name}.",
            entity_type="category",
            entity_id=category.id,
        )
        db.session.commit()
        flash(f"Category {category.name} updated.", "success")
    else:
        for errors in form.errors.values():
            for error in errors:
                flash(error, "danger")
    return redirect(url_for("admin.categories"))


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@bp.route("/settings", methods=["GET", "POST"])
@login_required
@require_permission("manage_settings")
def settings():
    form = SettingsForm()
    if request.method == "GET":
        form.organisation_name.data = organisation_name()
        form.report_footer.data = report_footer()
        form.overdue_days.data = overdue_days()

    if form.validate_on_submit():
        AppSetting.set("organisation_name", form.organisation_name.data.strip())
        AppSetting.set("report_footer", (form.report_footer.data or "").strip() or None)
        AppSetting.set("overdue_days", str(form.overdue_days.data))

        try:
            old_logo = logo_key()
            if form.remove_logo.data and old_logo:
                get_storage().delete(old_logo)
                AppSetting.set("logo_key", None)
            if form.logo.data and getattr(form.logo.data, "filename", ""):
                new_key = store_branding_image(form.logo.data)
                if old_logo and old_logo != new_key:
                    try:
                        get_storage().delete(old_logo)
                    except Exception:
                        pass
                AppSetting.set("logo_key", new_key)
        except ImageValidationError as exc:
            db.session.rollback()
            form.logo.errors.append(str(exc))
            return render_template("admin/settings.html", form=form, current_logo=logo_key())

        log_activity("settings.update", "Updated application settings.", entity_type="settings")
        db.session.commit()
        invalidate_cache()
        flash("Settings updated.", "success")
        return redirect(url_for("admin.settings"))

    return render_template("admin/settings.html", form=form, current_logo=logo_key())


# ---------------------------------------------------------------------------
# Activity log
# ---------------------------------------------------------------------------
@bp.route("/activity")
@login_required
@require_permission("view_activity")
def activity():
    user_id = request.args.get("user_id", type=int)
    action = (request.args.get("action") or "").strip()
    q = (request.args.get("q") or "").strip()
    date_from = parse_date(request.args.get("date_from"))
    date_to = parse_date(request.args.get("date_to"))

    query = ActivityLog.query
    if user_id:
        query = query.filter(ActivityLog.user_id == user_id)
    if action:
        query = query.filter(ActivityLog.action == action)
    if q:
        query = query.filter(ActivityLog.description.ilike(f"%{q}%"))
    if date_from:
        query = query.filter(db.func.date(ActivityLog.created_at) >= date_from)
    if date_to:
        query = query.filter(db.func.date(ActivityLog.created_at) <= date_to)

    pagination = query.order_by(ActivityLog.created_at.desc()).paginate(
        page=get_page(), per_page=30, error_out=False
    )
    actions = [
        row[0]
        for row in db.session.query(ActivityLog.action).distinct().order_by(ActivityLog.action).all()
    ]
    return render_template(
        "admin/activity.html",
        pagination=pagination,
        logs=pagination.items,
        users=User.query.order_by(User.first_name, User.last_name).all(),
        actions=actions,
        filters={
            "user_id": user_id,
            "action": action,
            "q": q,
            "date_from": request.args.get("date_from", ""),
            "date_to": request.args.get("date_to", ""),
        },
    )
