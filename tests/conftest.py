"""Pytest fixtures for the Equipment Inspection Manager."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import (
    Equipment,
    EquipmentCategory,
    InspectionResult,
    Role,
    Site,
    User,
)
from app.services.inspections import create_inspection
from app.services.permissions import seed_rbac


@pytest.fixture()
def app(tmp_path):
    database_uri = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": database_uri,
            "SECRET_KEY": "test-secret-key",
            "ENVIRONMENT": "testing",
            "IS_PRODUCTION": False,
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
            "BRANDING_FOLDER": str(tmp_path / "branding"),
            "INSTANCE_DIR": str(tmp_path),
            "STORAGE_BACKEND": "local",
            "APP_TIMEZONE": "UTC",
            "SERVER_NAME": "localhost",
        }
    )

    with app.app_context():
        db.create_all()
        seed_rbac()
        for name in ("Ladder", "Fall Protection", "Lifting Equipment"):
            db.session.add(EquipmentCategory(name=name))
        db.session.commit()

    yield app

    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def _app_context(app):
    """Keep an application context active so tests can query the database."""
    context = app.app_context()
    context.push()
    yield
    context.pop()


@pytest.fixture()
def data(app):
    """Create two sites, three users and equipment with inspections."""
    with app.app_context():
        admin_role = Role.query.filter_by(name="admin").one()
        supervisor_role = Role.query.filter_by(name="supervisor").one()
        user_role = Role.query.filter_by(name="user").one()

        admin = User(
            first_name="Ada",
            last_name="Admin",
            email="admin@example.com",
            role=admin_role,
            is_active=True,
            can_generate_reports=True,
        )
        admin.set_password("AdminPass123!")

        supervisor = User(
            first_name="Sam",
            last_name="Supervisor",
            email="supervisor@example.com",
            role=supervisor_role,
            is_active=True,
            can_generate_reports=True,
        )
        supervisor.set_password("SuperPass123!")

        general = User(
            first_name="Gwen",
            last_name="General",
            email="general@example.com",
            role=user_role,
            is_active=True,
            can_generate_reports=False,
        )
        general.set_password("GeneralPass123!")

        site_one = Site(
            name="Alpha Works",
            client_name="Alpha Client",
            reference_number="SITE-001",
            address="1 Alpha Road",
            created_by=admin,
        )
        site_two = Site(
            name="Beta Works",
            client_name="Beta Client",
            reference_number="SITE-002",
            address="2 Beta Road",
            created_by=admin,
        )
        db.session.add_all([admin, supervisor, general, site_one, site_two])
        db.session.flush()

        supervisor.assigned_sites = [site_one]
        general.assigned_sites = [site_two]

        category = EquipmentCategory.query.filter_by(name="Ladder").one()
        equipment = Equipment(
            site_id=site_one.id,
            category_id=category.id,
            name="Extension ladder",
            serial_number="SN-001",
            asset_number="AS-001",
            manufacturer="Werner",
            created_by=supervisor,
        )
        db.session.add(equipment)
        db.session.flush()

        create_inspection(
            equipment,
            inspection_date=date.today() - timedelta(days=5),
            inspector_name="Sam Supervisor",
            result=InspectionResult.PASSED,
            notes="All good.",
            created_by=supervisor,
            inspector_user=supervisor,
        )
        create_inspection(
            equipment,
            inspection_date=date.today() - timedelta(days=1),
            inspector_name="Sam Supervisor",
            result=InspectionResult.REQUIRES_ATTENTION,
            notes="Worn foot.",
            created_by=supervisor,
            inspector_user=supervisor,
        )

        beta_equipment = Equipment(
            site_id=site_two.id,
            category_id=category.id,
            name="Beta ladder",
            serial_number="SN-002",
            created_by=admin,
        )
        db.session.add(beta_equipment)
        db.session.commit()

        ids = {
            "site_one": site_one.id,
            "site_two": site_two.id,
            "equipment": equipment.id,
            "beta_equipment": beta_equipment.id,
        }

    return ids


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth(client):
    def login(email: str, password: str, follow_redirects: bool = True):
        return client.post(
            "/login",
            data={"email": email, "password": password},
            follow_redirects=follow_redirects,
        )

    return login
