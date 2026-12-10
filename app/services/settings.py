"""Application settings with safe fallbacks to configuration defaults."""
from __future__ import annotations

from flask import current_app, g
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import AppSetting

DEFAULTS = {
    "organisation_name": None,
    "report_footer": None,
    "overdue_days": None,
    "logo_key": None,
}


def _read(key: str):
    cache = g.setdefault("_app_settings", {})
    if key not in cache:
        try:
            cache[key] = AppSetting.get(key)
        except SQLAlchemyError:
            db.session.rollback()
            cache[key] = None
    return cache[key]


def _default(key: str):
    if key == "organisation_name":
        return current_app.config["ORGANISATION_NAME"]
    if key == "report_footer":
        return current_app.config["REPORT_FOOTER"]
    if key == "overdue_days":
        return current_app.config["DEFAULT_OVERDUE_DAYS"]
    return None


def get_setting(key: str, default=None):
    value = _read(key)
    if value is None:
        value = _default(key) if default is None else default
    return value


def organisation_name() -> str:
    return get_setting("organisation_name") or "Equipment Inspection Manager"


def report_footer() -> str:
    return get_setting("report_footer") or ""


def overdue_days() -> int:
    try:
        return int(get_setting("overdue_days") or current_app.config["DEFAULT_OVERDUE_DAYS"])
    except (TypeError, ValueError):
        return current_app.config["DEFAULT_OVERDUE_DAYS"]


def logo_key() -> str | None:
    return _read("logo_key")


def invalidate_cache() -> None:
    g.pop("_app_settings", None)
