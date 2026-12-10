"""Environment-driven application configuration."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"

# Load .env before reading any environment values.
load_dotenv(BASE_DIR / ".env")


def _database_uri() -> str:
    """Return a SQLAlchemy URI, normalising common PostgreSQL providers.

    Render (and several other hosts) expose ``postgres://`` URLs. SQLAlchemy 2
    needs an explicit driver, and psycopg 3 is our installed driver.
    """
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        return f"sqlite:///{(INSTANCE_DIR / 'equipment.db').as_posix()}"
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _as_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base configuration used by development, tests and production."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-secret-key")
    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # Session / security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _as_bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = _as_bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_DURATION = 60 * 60 * 24 * 14
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", 24 * 1024 * 1024))
    MAX_PHOTO_BYTES = int(os.getenv("MAX_PHOTO_BYTES", 8 * 1024 * 1024))

    # Uploads / storage
    INSTANCE_DIR = os.getenv("INSTANCE_DIR", str(BASE_DIR / "instance"))
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", str(Path(INSTANCE_DIR) / "uploads"))
    BRANDING_FOLDER = os.getenv("BRANDING_FOLDER", str(Path(INSTANCE_DIR) / "branding"))
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    S3_BUCKET = os.getenv("S3_BUCKET", "")
    S3_REGION = os.getenv("S3_REGION", "auto")
    S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL", "")
    S3_ACCESS_KEY_ID = os.getenv("S3_ACCESS_KEY_ID", "")
    S3_SECRET_ACCESS_KEY = os.getenv("S3_SECRET_ACCESS_KEY", "")
    S3_PUBLIC_BASE_URL = os.getenv("S3_PUBLIC_BASE_URL", "")

    # Application
    ORGANISATION_NAME = os.getenv("ORGANISATION_NAME", "Equipment Inspection Manager")
    REPORT_FOOTER = os.getenv("REPORT_FOOTER", "Confidential - equipment inspection record")
    APP_TIMEZONE = os.getenv("APP_TIMEZONE", "Africa/Johannesburg")
    DEFAULT_OVERDUE_DAYS = int(os.getenv("DEFAULT_OVERDUE_DAYS", 365))
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
    MAX_IMAGE_DIMENSION = 2000
    THUMBNAIL_DIMENSION = 640

    # Development convenience: create tables automatically for SQLite only.
    # Production uses `flask db upgrade` and `flask init-db`.
    AUTO_CREATE_DB = _as_bool("AUTO_CREATE_DB", not os.getenv("DATABASE_URL"))

    # Environment switches
    ENVIRONMENT = os.getenv("FLASK_ENV", "development")
    IS_PRODUCTION = ENVIRONMENT.strip().lower() == "production"
