"""Small shared helpers used across blueprints."""
from __future__ import annotations

from datetime import date, datetime, timezone
from urllib.parse import urljoin, urlsplit

from flask import request, session


def get_page(default: int = 1) -> int:
    try:
        return max(1, int(request.args.get("page", default)))
    except (TypeError, ValueError):
        return default


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


def is_safe_redirect(target: str | None) -> bool:
    if not target:
        return False
    host_url = urlsplit(request.host_url)
    redirect_url = urlsplit(urljoin(request.host_url, target))
    return redirect_url.scheme in {"http", "https"} and host_url.netloc == redirect_url.netloc


def record_recent_site(site_id: int) -> None:
    recent = [int(item) for item in session.get("recent_sites", []) if str(item).isdigit()]
    recent = [item for item in recent if item != site_id]
    recent.insert(0, site_id)
    session["recent_sites"] = recent[:6]


def human_file_size(size: int | None) -> str:
    if not size:
        return "0 KB"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def utc_to_local(value: datetime | None):
    """Convert a naive UTC timestamp for display using APP_TIMEZONE."""
    if value is None:
        return None
    from flask import current_app
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        tz = ZoneInfo(current_app.config.get("APP_TIMEZONE", "UTC"))
    except ZoneInfoNotFoundError:
        tz = timezone.utc
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(tz)
