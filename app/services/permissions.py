"""Role-based access control and site scoping.

Permissions are seeded into the database so administrators can see the
permission model, but every route check is performed on the server. Template
checks are only used to hide controls the user cannot use.
"""
from __future__ import annotations

from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Permission, Role, Site, User, site_assignments

# Permission catalogue -------------------------------------------------------
DEFAULT_PERMISSIONS: dict[str, str] = {
    "view_all_sites": "View every site, including sites not assigned to the user",
    "manage_sites": "Create new sites",
    "edit_sites": "Edit site information",
    "delete_sites": "Archive sites",
    "create_equipment": "Register equipment",
    "edit_equipment": "Edit equipment information",
    "delete_equipment": "Archive equipment records",
    "upload_photos": "Upload photographic evidence",
    "delete_photos": "Delete photographs",
    "perform_inspections": "Record equipment inspections",
    "generate_reports": "Generate PDF and Excel reports",
    "view_activity": "View the system activity log",
    "manage_users": "Create and manage user accounts",
    "manage_categories": "Manage equipment categories",
    "manage_settings": "Manage application settings",
}

ROLE_DEFINITIONS: dict[str, dict] = {
    "admin": {
        "label": "Administrator",
        "description": "Full access to all sites, equipment, users, reports and settings.",
        "permissions": set(DEFAULT_PERMISSIONS.keys()),
    },
    "supervisor": {
        "label": "Supervisor",
        "description": "Manages assigned sites, equipment, inspections and reports.",
        "permissions": {
            "edit_sites",
            "delete_sites",
            "create_equipment",
            "edit_equipment",
            "delete_equipment",
            "upload_photos",
            "delete_photos",
            "perform_inspections",
            "generate_reports",
        },
    },
    "user": {
        "label": "General User",
        "description": "Views assigned sites, registers equipment and records inspections.",
        "permissions": {
            "create_equipment",
            "edit_equipment",
            "upload_photos",
            "perform_inspections",
            "generate_reports",
        },
    },
}


def seed_rbac() -> None:
    """Create roles and permissions if they do not exist (idempotent)."""
    permissions: dict[str, Permission] = {}
    for code, description in DEFAULT_PERMISSIONS.items():
        permission = Permission.query.filter_by(code=code).first()
        if permission is None:
            permission = Permission(code=code, description=description)
            db.session.add(permission)
        else:
            permission.description = description
        permissions[code] = permission
    db.session.flush()

    for name, definition in ROLE_DEFINITIONS.items():
        role = Role.query.filter_by(name=name).first()
        if role is None:
            role = Role(name=name)
            db.session.add(role)
        role.label = definition["label"]
        role.description = definition["description"]
        role.permissions = [permissions[code] for code in sorted(definition["permissions"])]
    db.session.commit()


# Route helpers --------------------------------------------------------------
def require_permission(code: str):
    """Decorator enforcing a permission for the current user."""

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if not current_user.has_permission(code):
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def can_access_site(user: User | None, site: Site) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if user.is_admin or user.has_permission("view_all_sites"):
        return True
    if not user.is_active:
        return False
    return (
        db.session.query(site_assignments.c.site_id)
        .filter(
            site_assignments.c.user_id == user.id,
            site_assignments.c.site_id == site.id,
        )
        .first()
        is not None
    )


def require_site_access(site: Site) -> None:
    if not can_access_site(current_user, site):
        abort(403)


def accessible_sites_query(user: User):
    """Return a Site query limited to what the user may see."""
    query = Site.query
    if not (user.is_admin or user.has_permission("view_all_sites")):
        query = query.join(site_assignments, site_assignments.c.site_id == Site.id).filter(
            site_assignments.c.user_id == user.id
        )
    return query


def accessible_site_ids(user: User) -> list[int]:
    query = accessible_sites_query(user).with_entities(Site.id)
    return [row[0] for row in query.all()]


def can_manage_site(user: User, site: Site) -> bool:
    """Site details may be edited by admins or assigned supervisors."""
    if not can_access_site(user, site):
        return False
    if user.is_admin:
        return True
    return user.is_supervisor and user.has_permission("edit_sites")


def user_can_generate_reports(user: User) -> bool:
    if not user.is_authenticated or not user.has_permission("generate_reports"):
        return False
    if user.is_admin or user.is_supervisor:
        return True
    return bool(user.can_generate_reports)


def can_delete_photo(user: User, photo) -> bool:
    """Photographs in inspection history are protected from ordinary users."""
    if not user.is_authenticated:
        return False
    if user.is_admin:
        return True
    if not can_access_site(user, photo.site):
        return False
    if user.has_permission("delete_photos"):
        return True
    # General users may remove their own uploads, unless the photo is part of
    # a historical inspection record.
    return photo.inspection_id is None and photo.uploaded_by_id == user.id
