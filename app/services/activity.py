"""Activity logging helpers."""
from __future__ import annotations

from flask import current_app, has_request_context, request
from flask_login import current_user

from ..extensions import db
from ..models import ActivityLog


def log_activity(
    action: str,
    description: str,
    *,
    entity_type: str | None = None,
    entity_id: int | None = None,
    user=None,
    commit: bool = False,
) -> ActivityLog:
    """Queue an activity log entry. The caller controls the transaction.

    ``user`` can be supplied explicitly (e.g. for failed logins). Otherwise the
    authenticated user, if any, is used.
    """
    actor = user
    if actor is None and has_request_context() and getattr(current_user, "is_authenticated", False):
        actor = current_user

    ip_address = None
    if has_request_context():
        forwarded = request.headers.get("X-Forwarded-For", "")
        ip_address = forwarded.split(",")[0].strip() if forwarded else request.remote_addr

    entry = ActivityLog(
        user_id=getattr(actor, "id", None),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        description=description[:500],
        ip_address=ip_address,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry


def describe_user(user) -> str:
    if user is None:
        return "System"
    name = getattr(user, "full_name", "") or getattr(user, "email", "")
    return f"{name} ({user.email})" if getattr(user, "email", None) else str(name)


def app_url_for(entity_type: str, entity_id: int) -> str | None:
    """Resolve an activity entity to an application URL, if still available."""
    from flask import url_for

    try:
        if entity_type == "site":
            return url_for("sites.detail", site_id=entity_id)
        if entity_type == "equipment":
            return url_for("equipment.detail", equipment_id=entity_id)
        if entity_type == "inspection":
            return url_for("inspections.detail", inspection_id=entity_id)
        if entity_type == "user":
            return url_for("admin.edit_user", user_id=entity_id)
    except Exception:  # pragma: no cover - defensive
        current_app.logger.debug("Could not build activity URL", exc_info=True)
    return None
