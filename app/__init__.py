"""Application factory."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

import click
from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import SQLAlchemyError

from .config import Config
from .extensions import csrf, db, login_manager, migrate
from .models import EquipmentCategory, Role, User
from .services.permissions import seed_rbac
from .services.settings import (
    get_setting,
    organisation_name,
    report_footer,
)
from .services.utils import human_file_size, utc_to_local

DEFAULT_CATEGORIES = [
    ("Ladder", "Portable ladders and step ladders"),
    ("Scaffolding", "Scaffold structures and mobile towers"),
    ("Lifting Equipment", "Hoists, slings, shackles and lifting accessories"),
    ("Electrical", "Electrical tools, distribution boards and equipment"),
    ("Power Tools", "Drills, grinders, saws and other power tools"),
    ("Hand Tools", "Inspection and hand tools"),
    ("Pressure Equipment", "Pressure vessels, hoses and compressors"),
    ("Fall Protection", "Harnesses, lanyards and anchor points"),
    ("Fire Equipment", "Extinguishers, hose reels and fire systems"),
    ("Other", "General or uncategorised equipment"),
]

STATUS_CLASSES = {
    "Passed": "success",
    "Failed": "danger",
    "Requires Attention": "warning",
    "Pending Inspection": "pending",
    "Not Inspected": "neutral",
}

ACTION_LABELS = {
    "login": "Signed in",
    "login_failed": "Failed sign-in",
    "logout": "Signed out",
    "site.create": "Site created",
    "site.update": "Site updated",
    "site.archive": "Site archived",
    "site.restore": "Site restored",
    "equipment.create": "Equipment registered",
    "equipment.update": "Equipment updated",
    "equipment.archive": "Equipment archived",
    "inspection.create": "Inspection recorded",
    "photo.upload": "Photograph uploaded",
    "photo.delete": "Photograph deleted",
    "report.site_pdf": "Site PDF report generated",
    "report.equipment_pdf": "Equipment PDF report generated",
    "report.site_excel": "Site Excel register exported",
    "user.create": "User created",
    "user.update": "User updated",
    "user.deactivate": "User deactivated",
    "user.delete": "User removed",
    "category.create": "Category created",
    "category.update": "Category updated",
    "settings.update": "Settings updated",
    "profile.update": "Profile updated",
    "password.change": "Password changed",
}


def create_app(config_object=None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if config_object is not None:
        if isinstance(config_object, dict):
            app.config.update(config_object)
        else:
            app.config.from_object(config_object)

    if app.config["IS_PRODUCTION"]:
        # Render terminates TLS and forwards X-Forwarded-* headers.
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["BRANDING_FOLDER"], exist_ok=True)

    if app.config["IS_PRODUCTION"] and app.config["SECRET_KEY"].startswith("dev-only"):
        raise RuntimeError("Set a strong SECRET_KEY before running in production.")

    _configure_logging(app)
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    from .admin import bp as admin_bp
    from .auth import bp as auth_bp
    from .equipment import bp as equipment_bp
    from .inspections import bp as inspections_bp
    from .main import bp as main_bp
    from .photos import bp as photos_bp
    from .reports import bp as reports_bp
    from .sites import bp as sites_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(sites_bp)
    app.register_blueprint(equipment_bp)
    app.register_blueprint(inspections_bp)
    app.register_blueprint(photos_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(admin_bp)

    _register_user_loader()
    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_cli(app)
    _register_security_headers(app)

    return app


def _configure_logging(app: Flask) -> None:
    if not app.debug and not app.testing:
        logging.basicConfig(level=logging.INFO)


def _register_user_loader() -> None:
    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            user = db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None
        if user is None or not user.is_active:
            return None
        return user


def _register_template_helpers(app: Flask) -> None:
    @app.context_processor
    def inject_globals():
        from flask_login import current_user

        from .services.permissions import can_access_site, user_can_generate_reports

        def page_url(page: int) -> str:
            """Current URL with the page argument replaced, preserving filters."""
            args = request.args.to_dict(flat=True)
            args["page"] = page
            view_args = dict(request.view_args or {})
            return url_for(request.endpoint, **view_args, **args)

        return {
            "organisation_name": organisation_name(),
            "report_footer": report_footer(),
            "current_year": datetime.now(timezone.utc).year,
            "app_version": "1.0.0",
            "can": current_user.has_permission if getattr(current_user, "is_authenticated", False) else (lambda _c: False),
            "report_access": user_can_generate_reports(current_user)
            if getattr(current_user, "is_authenticated", False)
            else False,
            "can_access_site": can_access_site,
            "page_url": page_url,
            "zip": zip,
        }

    @app.template_filter("localdt")
    def local_dt(value, fmt: str = "%d %b %Y, %H:%M"):
        converted = utc_to_local(value)
        return converted.strftime(fmt) if converted else "-"

    @app.template_filter("localdate")
    def local_date(value, fmt: str = "%d %b %Y"):
        if hasattr(value, "strftime") and not isinstance(value, datetime):
            return value.strftime(fmt)
        converted = utc_to_local(value)
        return converted.strftime(fmt) if converted else "-"

    @app.template_filter("datefmt")
    def date_fmt(value, fmt: str = "%d %b %Y"):
        if value is None:
            return "-"
        try:
            return value.strftime(fmt)
        except AttributeError:
            return str(value)

    @app.template_filter("status_class")
    def status_class(value):
        key = getattr(value, "value", value)
        return STATUS_CLASSES.get(key, "neutral")

    @app.template_filter("action_label")
    def action_label(value):
        return ACTION_LABELS.get(value, value.replace(".", " ").title())

    @app.template_filter("filesize")
    def filesize(value):
        return human_file_size(value)

    @app.template_filter("status_key")
    def status_key(value):
        key = getattr(value, "value", value)
        return str(key).lower().replace(" ", "-")

    @app.shell_context_processor
    def shell_context():
        from . import models

        return {
            "db": db,
            "User": models.User,
            "Site": models.Site,
            "Equipment": models.Equipment,
            "Inspection": models.Inspection,
            "Photo": models.Photo,
            "ActivityLog": models.ActivityLog,
        }


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def too_large(error):
        flash("That upload is too large. Please resize the file and try again.", "danger")
        return redirect(request.referrer or url_for("main.dashboard"))

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return (
            render_template(
                "errors/400.html",
                message="Your session security token expired or was invalid. Please try again.",
            ),
            400,
        )

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        app.logger.exception("Unhandled server error: %s", error)
        return render_template("errors/500.html"), 500


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(self), microphone=(), geolocation=(self), payment=()",
        )
        return response


def _register_cli(app: Flask) -> None:
    @app.cli.command("init-db")
    @click.option("--admin-email", default=None, help="Initial administrator email.")
    @click.option("--admin-password", default=None, help="Initial administrator password.")
    @click.option("--admin-name", default=None, help="Initial administrator display name.")
    def init_db(admin_email, admin_password, admin_name):
        """Create tables (if needed) and seed roles, categories and admin."""
        db.create_all()
        seed_rbac()

        if EquipmentCategory.query.count() == 0:
            for name, description in DEFAULT_CATEGORIES:
                db.session.add(EquipmentCategory(name=name, description=description))
            db.session.commit()
            click.echo(f"Seeded {len(DEFAULT_CATEGORIES)} equipment categories.")

        email = (admin_email or os.getenv("ADMIN_EMAIL") or "admin@example.com").strip().lower()
        password = admin_password or os.getenv("ADMIN_PASSWORD")
        name = admin_name or os.getenv("ADMIN_NAME") or "System Administrator"
        existing_admin = User.query.join(Role).filter(Role.name == "admin").first()

        if existing_admin:
            click.echo(f"Administrator already exists: {existing_admin.email}")
        elif not password:
            click.echo("No ADMIN_PASSWORD set; administrator not created.")
        else:
            first_name, _, last_name = name.partition(" ")
            admin = User(
                email=email,
                first_name=first_name or "System",
                last_name=last_name or "Administrator",
                role=Role.query.filter_by(name="admin").one(),
                can_generate_reports=True,
                is_active=True,
            )
            admin.set_password(password)
            db.session.add(admin)
            db.session.commit()
            click.echo(f"Created administrator: {admin.email}")

        click.echo("Database initialisation complete.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt="Full name")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(email, name, password):
        """Create an additional administrator account."""
        db.create_all()
        seed_rbac()
        email = email.strip().lower()
        if User.query.filter_by(email=email).first():
            raise click.ClickException("A user with that email already exists.")
        if len(password) < 10:
            raise click.ClickException("Use a password of at least 10 characters.")
        first_name, _, last_name = name.partition(" ")
        user = User(
            email=email,
            first_name=first_name or "Administrator",
            last_name=last_name or "",
            role=Role.query.filter_by(name="admin").one(),
            can_generate_reports=True,
            is_active=True,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Created administrator {email}.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Populate demonstration sites, equipment and inspections."""
        from .seed import seed_demo_data

        seed_demo_data()
        click.echo("Demo data created.")

    @app.cli.command("show-config")
    def show_config():
        """Show non-secret configuration values."""
        click.echo(f"Environment: {app.config['ENVIRONMENT']}")
        click.echo(f"Storage backend: {app.config['STORAGE_BACKEND']}")
        click.echo(f"Database: {app.config['SQLALCHEMY_DATABASE_URI'].split('@')[-1]}")
