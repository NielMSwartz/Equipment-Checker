"""End-to-end route and template smoke tests."""
from __future__ import annotations

from datetime import date

import pytest

from app.extensions import db
from app.models import Equipment, EquipmentStatus, Inspection, Photo, Site, User


def test_login_page_renders(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert b"Sign in" in response.data


def test_protected_pages_redirect_to_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_admin_can_open_core_pages(client, auth, data):
    auth("admin@example.com", "AdminPass123!")
    site_id = data["site_one"]
    equipment_id = data["equipment"]
    inspection_id = Inspection.query.filter_by(equipment_id=equipment_id).first().id

    pages = [
        "/",
        "/sites/",
        "/sites/new",
        f"/sites/{site_id}",
        f"/sites/{site_id}?tab=equipment",
        f"/sites/{site_id}?tab=inspections",
        f"/sites/{site_id}?tab=photos",
        f"/sites/{site_id}?tab=reports",
        f"/sites/{site_id}?tab=information",
        f"/sites/{site_id}/edit",
        "/equipment",
        f"/equipment/{equipment_id}",
        f"/equipment/{equipment_id}/edit",
        f"/equipment/{equipment_id}/inspections/new",
        f"/equipment/{equipment_id}/inspections/compare",
        f"/inspections/{inspection_id}",
        "/search?q=ladder",
        "/search?status=Passed",
        "/admin/users",
        "/admin/users/new",
        "/admin/categories",
        "/admin/settings",
        "/admin/activity",
        "/profile",
        "/offline",
    ]

    for path in pages:
        response = client.get(path)
        assert response.status_code == 200, f"{path} returned {response.status_code}"


def test_manifest_and_service_worker(client):
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert b"Equipment Inspection Manager" in manifest.data

    worker = client.get("/sw.js")
    assert worker.status_code == 200
    assert b"eim-v1.0.0" in worker.data


def test_health_check(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_reports_generate(client, auth, data):
    auth("admin@example.com", "AdminPass123!")
    pdf = client.get(f"/sites/{data['site_one']}/report.pdf")
    assert pdf.status_code == 200
    assert pdf.mimetype == "application/pdf"
    assert pdf.data.startswith(b"%PDF")

    equipment_pdf = client.get(f"/equipment/{data['equipment']}/report.pdf")
    assert equipment_pdf.status_code == 200
    assert equipment_pdf.data.startswith(b"%PDF")

    excel = client.get(f"/sites/{data['site_one']}/register.xlsx")
    assert excel.status_code == 200
    assert excel.data.startswith(b"PK")


def test_general_user_cannot_access_admin_or_unassigned_site(client, auth, data):
    auth("general@example.com", "GeneralPass123!")
    assert client.get("/admin/users").status_code == 403
    assert client.get("/admin/settings").status_code == 403
    assert client.get(f"/sites/{data['site_one']}").status_code == 403
    assert client.get(f"/sites/{data['site_two']}").status_code == 200
    assert client.get(f"/equipment/{data['equipment']}").status_code == 403
    assert client.get(f"/equipment/{data['beta_equipment']}").status_code == 200


def test_recording_inspection_appends_history(client, auth, data):
    auth("supervisor@example.com", "SuperPass123!")
    equipment_id = data["equipment"]

    before = Inspection.query.filter_by(equipment_id=equipment_id).count()
    response = client.post(
        f"/equipment/{equipment_id}/inspections/new",
        data={
            "inspection_date": date.today().isoformat(),
            "inspector_name": "Sam Supervisor",
            "result": "Failed",
            "notes": "Guard damaged.",
            "observations": "Remove from service.",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    after = Inspection.query.filter_by(equipment_id=equipment_id).count()
    assert after == before + 1

    equipment = db.session.get(Equipment, equipment_id)
    assert equipment.status == EquipmentStatus.FAILED
    assert equipment.inspection_date == date.today()


def test_archiving_site_retains_history(client, auth, data):
    auth("admin@example.com", "AdminPass123!")
    site_id = data["site_one"]
    equipment_id = data["equipment"]
    before = Inspection.query.filter_by(equipment_id=equipment_id).count()

    response = client.post(f"/sites/{site_id}/archive", follow_redirects=True)
    assert response.status_code == 200

    site = db.session.get(Site, site_id)
    assert site.is_archived
    assert Inspection.query.filter_by(equipment_id=equipment_id).count() == before

    response = client.post(f"/sites/{site_id}/restore", follow_redirects=True)
    assert response.status_code == 200
    assert not db.session.get(Site, site_id).is_archived


def test_soft_deleted_site_hidden_from_register(client, auth, data):
    auth("admin@example.com", "AdminPass123!")
    client.post(f"/sites/{data['site_two']}/archive", follow_redirects=True)
    response = client.get("/sites/")
    assert response.status_code == 200
    assert b"Beta Works" not in response.data

    archived = client.get("/sites/?archived=1")
    assert archived.status_code == 200
    assert b"Beta Works" in archived.data


def test_photo_upload_and_protected_media(client, auth, data, app):
    import io

    from PIL import Image as PILImage

    auth("supervisor@example.com", "SuperPass123!")

    buffer = io.BytesIO()
    PILImage.new("RGB", (320, 240), (60, 90, 70)).save(buffer, format="JPEG")
    buffer.seek(0)

    response = client.post(
        f"/equipment/{data['equipment']}/photos",
        data={"photos": (buffer, "evidence.jpg"), "caption": "Test evidence"},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200

    photo = Photo.query.filter_by(caption="Test evidence").one()
    assert photo.site_id == data["site_one"]

    media = client.get(f"/media/{photo.id}")
    assert media.status_code == 200
    assert media.mimetype == "image/jpeg"

    thumb = client.get(f"/media/{photo.id}/thumb")
    assert thumb.status_code == 200
    assert thumb.mimetype == "image/jpeg"


def test_search_filters_are_scoped(client, auth, data):
    auth("supervisor@example.com", "SuperPass123!")
    response = client.get("/search?q=ladder")
    assert response.status_code == 200
    assert b"Extension ladder" in response.data
    assert b"Beta ladder" not in response.data


def test_inactive_user_cannot_sign_in(client, auth, app, data):
    with app.app_context():
        user = User.query.filter_by(email="general@example.com").one()
        user.is_active = False
        db.session.commit()

    response = auth("general@example.com", "GeneralPass123!")
    assert response.status_code == 200
    assert b"Invalid email address or password" in response.data


def test_csrf_rejects_missing_token(app, client, data):
    app.config["WTF_CSRF_ENABLED"] = True
    client.post("/login", data={"email": "admin@example.com", "password": "AdminPass123!"})
    # Without a token the login form is rejected and re-rendered.
    assert b"Sign in" in client.get("/login").data
