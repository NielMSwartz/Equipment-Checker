"""Demo data seeding for local evaluation and screenshots.

Run ``flask seed-demo`` after ``flask init-db``. The seeder is idempotent: if the
demo sites already exist it returns without duplicating records.
"""
from __future__ import annotations

import io
import random
import uuid
from datetime import date, timedelta

from PIL import Image, ImageDraw

from .extensions import db
from .models import (
    Equipment,
    EquipmentCategory,
    EquipmentStatus,
    InspectionResult,
    Photo,
    Role,
    Site,
    User,
)
from .services.activity import log_activity
from .services.inspections import create_inspection
from .services.storage import get_storage

DEMO_SITES = [
    {
        "name": "Kempton Park Distribution Centre",
        "client_name": "Acme Logistics (Pty) Ltd",
        "reference_number": "SITE-JHB-001",
        "address": "14 Rhenoster Road, Kempton Park, Gauteng, 1619",
        "contact_person": "Thandi Mokoena",
        "contact_phone": "+27 11 394 8820",
        "contact_email": "thandi.mokoena@acmelogistics.co.za",
        "notes": "Access via gate 3. Report to the security desk before entering the warehouse floor. Forklift traffic is constant between 07:00 and 09:00.",
    },
    {
        "name": "Cape Town Cold Storage",
        "client_name": "Peninsula Foods CC",
        "reference_number": "SITE-CPT-014",
        "address": "8 Marine Drive, Paarden Eiland, Cape Town, 7405",
        "contact_person": "Riaan de Villiers",
        "contact_phone": "+27 21 511 0944",
        "contact_email": "riaan@peninsulafoods.co.za",
        "notes": "Freezer suits required below -18 °C. Inspect during the 10:00 defrost window where possible.",
    },
    {
        "name": "Durban Harbour Workshop",
        "client_name": "Umhlanga Marine Services",
        "reference_number": "SITE-DBN-007",
        "address": "27 Bayhead Road, Durban, KwaZulu-Natal, 4052",
        "contact_person": "Sipho Ndlovu",
        "contact_phone": "+27 31 466 7120",
        "contact_email": "sipho@umhlangamarine.co.za",
        "notes": "Saltwater environment. Pay particular attention to corrosion on ladders, harnesses and lifting accessories.",
    },
]

DEMO_EQUIPMENT = [
    # site index, category, name, serial, asset, manufacturer, model, result, days ago, notes
    (0, "Ladder", "3.6 m Aluminium extension ladder", "WRN-884213", "LAD-014", "Werner", "D6200-2", InspectionResult.PASSED, 18, "Feet, rungs and locking paws in good condition. Labels legible."),
    (0, "Ladder", "2.1 m Fibreglass step ladder", "WRN-771190", "LAD-021", "Werner", "NXT1A06", InspectionResult.REQUIRES_ATTENTION, 44, "Right rear foot worn; replace before next use. Otherwise sound."),
    (0, "Power Tools", "Angle grinder 230 mm", "MAK-992310", "PT-108", "Makita", "GA9020", InspectionResult.FAILED, 210, "Cracked guard and damaged cord insulation. Withdrawn from service pending repair."),
    (0, "Fire Equipment", "9 kg DCP fire extinguisher", "CHB-114402", "FE-031", "Chubb", "DCP9", InspectionResult.PASSED, 9, "Pressure in green zone, seal intact, service tag current."),
    (1, "Fall Protection", "Full-body harness", "PET-551208", "FP-017", "Petzl", "Newton", InspectionResult.PASSED, 26, "Webbing, stitching and buckles inspected. No abrasion found."),
    (1, "Fall Protection", "Shock-absorbing lanyard", "PET-551977", "FP-018", "Petzl", "ABSORBICA-Y", InspectionResult.REQUIRES_ATTENTION, 63, "Minor abrasion on the outer sleeve. Monitor and replace if it progresses."),
    (1, "Lifting Equipment", "Chain sling 4-leg 8 t", "CRO-330881", "LE-006", "Crosby", "Sling 8t", InspectionResult.PASSED, 120, "No bent links, cracks or excessive wear. Identification tag present."),
    (1, "Pressure Equipment", "Compressor receiver 500 L", "ATL-778120", "PV-002", "Atlas Copco", "500L", InspectionResult.PASSED, 300, "No corrosion or weepage at seams. Pressure gauge reads correctly."),
    (2, "Scaffolding", "Mobile scaffold tower 6 m", "LAY-902211", "SC-004", "Layher", "Uni Standard", InspectionResult.PASSED, 33, "Brakes functional, outriggers present, decking secure."),
    (2, "Lifting Equipment", "Chain block 2 t", "TIG-445901", "LE-021", "Tiger", "CB2T", InspectionResult.FAILED, 400, "Load chain elongated beyond discard limit. Quarantined and tagged out."),
    (2, "Electrical", "Distribution board 63 A", "SCH-620118", "EL-011", "Schneider", "63A DB", InspectionResult.PASSED, 70, "Earth leakage test passed. No scorching or loose terminals."),
    (2, "Hand Tools", "Torque wrench 200 Nm", "NOR-881004", "HT-044", "Norbar", "200Nm", InspectionResult.PASSED, 12, "Calibration certificate valid. Ratchet action smooth."),
]

DEMO_USERS = [
    ("Thandi", "Mokoena", "supervisor@example.com", "DemoPass123!", "supervisor", [0, 1]),
    ("Sipho", "Ndlovu", "inspector@example.com", "DemoPass123!", "user", [0, 2]),
]


def _ensure_user(first: str, last: str, email: str, password: str, role_name: str, sites: list[Site]) -> User:
    existing = User.query.filter_by(email=email).first()
    if existing:
        return existing
    role = Role.query.filter_by(name=role_name).one_or_none()
    if role is None:
        raise RuntimeError("Roles have not been seeded. Run `flask init-db` first.")
    user = User(
        first_name=first,
        last_name=last,
        email=email,
        role=role,
        is_active=True,
        can_generate_reports=True,
    )
    user.set_password(password)
    user.assigned_sites = sites
    db.session.add(user)
    db.session.flush()
    return user


def _placeholder_photo(label: str, seed: int) -> tuple[bytes, bytes, int, int, int]:
    """Create a deterministic, photo-like placeholder image for demos."""
    rng = random.Random(seed)
    width, height = 1200, 800
    image = Image.new("RGB", (width, height), (26, 34, 29))
    draw = ImageDraw.Draw(image)

    # Vertical gradient background.
    for y in range(height):
        ratio = y / height
        r = int(22 + 20 * ratio)
        g = int(30 + 34 * ratio)
        b = int(25 + 22 * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Concrete-floor perspective lines.
    for i in range(9):
        x = int(width * i / 8)
        draw.line([(x, height), (width // 2 + (x - width // 2) // 3, int(height * 0.55))], fill=(45, 55, 48), width=2)
    for i in range(5):
        y = int(height * (0.58 + i * 0.09))
        draw.line([(0, y), (width, y)], fill=(45, 55, 48), width=2)

    # Machinery silhouettes.
    for _ in range(5):
        x = rng.randint(40, width - 260)
        y = rng.randint(120, height - 320)
        w = rng.randint(120, 260)
        h = rng.randint(120, 260)
        shade = rng.randint(38, 62)
        draw.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=(shade, shade + 8, shade + 2), outline=(72, 88, 74), width=3)
        draw.rectangle([x + 18, y + 18, x + w - 18, y + h - 18], outline=(57, 211, 83), width=2)

    # Green safety signage accent.
    draw.rounded_rectangle([width - 300, 60, width - 60, 180], radius=10, fill=(35, 134, 54))
    draw.text((width - 282, 92), "INSPECTION", fill=(240, 246, 240))
    draw.text((width - 282, 122), "EVIDENCE", fill=(240, 246, 240))
    draw.text((50, height - 60), label[:70], fill=(160, 173, 163))

    main = io.BytesIO()
    image.save(main, format="JPEG", quality=82, optimize=True, progressive=True)

    thumb = image.copy()
    thumb.thumbnail((640, 640), Image.Resampling.LANCZOS)
    thumb_buffer = io.BytesIO()
    thumb.save(thumb_buffer, format="JPEG", quality=78, optimize=True, progressive=True)

    return main.getvalue(), thumb_buffer.getvalue(), width, height, len(main.getvalue())


def _attach_demo_photo(site: Site, equipment: Equipment | None, inspection=None, caption: str = "Demo evidence", seed: int = 1) -> Photo:
    storage = get_storage()
    token = uuid.uuid4().hex
    prefix = f"photos/site-{site.id}"
    if equipment is not None:
        prefix += f"/equipment-{equipment.id}"
    key = f"{prefix}/{token}.jpg"
    thumb_key = f"{prefix}/{token}_thumb.jpg"

    data, thumb, width, height, size = _placeholder_photo(caption, seed)
    storage.save(key, data)
    storage.save(thumb_key, thumb)

    photo = Photo(
        site_id=site.id,
        equipment_id=equipment.id if equipment else None,
        inspection_id=inspection.id if inspection else None,
        storage_key=key,
        thumbnail_key=thumb_key,
        caption=caption,
        original_filename=f"demo-{seed}.jpg",
        content_type="image/jpeg",
        size_bytes=size,
        width=width,
        height=height,
        uploaded_by_id=inspection.created_by_id if inspection else None,
    )
    db.session.add(photo)
    return photo


def seed_demo_data() -> None:
    """Populate demonstration sites, equipment, inspections and photos."""
    if Site.query.filter_by(reference_number=DEMO_SITES[0]["reference_number"]).first():
        return

    # Categories are normally created by `flask init-db`; make the seeder safe
    # to run on a fresh database as well.
    existing_categories = {category.name for category in EquipmentCategory.query.all()}
    for name in {row[1] for row in DEMO_EQUIPMENT}:
        if name not in existing_categories:
            db.session.add(EquipmentCategory(name=name, description=f"Demo category: {name}"))
    db.session.flush()

    admin = User.query.join(Role).filter(Role.name == "admin").first()
    sites: list[Site] = []
    for payload in DEMO_SITES:
        site = Site(
            name=payload["name"],
            client_name=payload["client_name"],
            reference_number=payload["reference_number"],
            address=payload["address"],
            contact_person=payload["contact_person"],
            contact_phone=payload["contact_phone"],
            contact_email=payload["contact_email"],
            notes=payload["notes"],
            created_by_id=admin.id if admin else None,
        )
        db.session.add(site)
        sites.append(site)
    db.session.flush()

    users = [
        _ensure_user(first, last, email, password, role_name, [sites[index] for index in site_indexes])
        for first, last, email, password, role_name, site_indexes in DEMO_USERS
    ]
    supervisor, inspector = users
    if admin is not None:
        supervisor.assigned_sites = list({sites[0], sites[1]})
        inspector.assigned_sites = list({sites[0], sites[2]})

    for site in sites:
        log_activity(
            "site.create",
            f"Created site {site.name} ({site.reference_number}).",
            entity_type="site",
            entity_id=site.id,
            user=admin,
        )

    categories = {category.name: category for category in EquipmentCategory.query.all()}
    today = date.today()

    for index, row in enumerate(DEMO_EQUIPMENT):
        (site_index, category_name, name, serial, asset, manufacturer, model, result, days_ago, notes) = row
        site = sites[site_index]
        equipment = Equipment(
            site_id=site.id,
            category_id=categories[category_name].id,
            name=name,
            serial_number=serial,
            asset_number=asset,
            manufacturer=manufacturer,
            model=model,
            status=EquipmentStatus.NOT_INSPECTED,
            created_by_id=(supervisor if index % 2 == 0 else inspector).id,
        )
        db.session.add(equipment)
        db.session.flush()

        inspector_user = supervisor if index % 3 else inspector
        inspection_date = today - timedelta(days=days_ago)
        inspection = create_inspection(
            equipment,
            inspection_date=inspection_date,
            inspector_name=inspector_user.full_name,
            result=result,
            notes=notes,
            observations="Environmental conditions: dry, good lighting." if result == InspectionResult.PASSED else "Follow-up required; see notes.",
            created_by=inspector_user,
            inspector_user=inspector_user,
        )
        log_activity(
            "equipment.create",
            f"Registered {equipment.name} at {site.name} ({site.reference_number}).",
            entity_type="equipment",
            entity_id=equipment.id,
            user=supervisor if index % 2 == 0 else inspector,
        )
        log_activity(
            "inspection.create",
            f"Recorded inspection for {equipment.name} at {site.name} ({result.value}).",
            entity_type="inspection",
            entity_id=inspection.id,
            user=inspector_user,
        )

        if index in {0, 2, 4, 6}:
            _attach_demo_photo(
                site,
                equipment,
                inspection,
                caption=f"{equipment.name} — inspection evidence",
                seed=100 + index,
            )

    # A couple of site-level photographs and one never-inspected asset.
    for seed, caption in ((7, "Warehouse access route"), (8, "Loading bay condition")):
        _attach_demo_photo(sites[0], None, None, caption=caption, seed=seed)

    pending = Equipment(
        site_id=sites[1].id,
        category_id=categories["Electrical"].id,
        name="Portable RCD unit",
        serial_number="RCD-220014",
        asset_number="EL-025",
        manufacturer="Crabtree",
        model="RCD 32A",
        status=EquipmentStatus.NOT_INSPECTED,
        created_by_id=inspector.id,
    )
    db.session.add(pending)

    log_activity(
        "settings.update",
        "Demo data generated for evaluation.",
        entity_type="settings",
        user=admin,
    )

    db.session.commit()
