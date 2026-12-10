"""Relational models for the Equipment Inspection Manager.

Design notes
------------
* Soft archiving is used for sites and equipment so historical inspections and
  photographs are never destroyed by an ordinary delete action.
* Inspections are immutable once recorded; editing equipment only updates the
  "latest inspection" snapshot used for filtering and dashboard counts.
* Every photograph belongs to a site and may optionally belong to equipment
  and/or a specific inspection.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


def utcnow() -> datetime:
    """Naive UTC timestamp (all persisted timestamps are UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def enum_values(enum_class) -> list[str]:
    return [member.value for member in enum_class]


class EquipmentStatus(str, enum.Enum):
    PASSED = "Passed"
    FAILED = "Failed"
    REQUIRES_ATTENTION = "Requires Attention"
    PENDING_INSPECTION = "Pending Inspection"
    NOT_INSPECTED = "Not Inspected"


class InspectionResult(str, enum.Enum):
    PASSED = "Passed"
    FAILED = "Failed"
    REQUIRES_ATTENTION = "Requires Attention"


# ---------------------------------------------------------------------------
# RBAC
# ---------------------------------------------------------------------------
role_permissions = db.Table(
    "role_permissions",
    db.Column("role_id", db.Integer, db.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    db.Column(
        "permission_id",
        db.Integer,
        db.ForeignKey("permissions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)

site_assignments = db.Table(
    "site_assignments",
    db.Column("user_id", db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("site_id", db.Integer, db.ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True),
    db.Column("assigned_at", db.DateTime, nullable=False, default=utcnow),
)


class Role(db.Model):
    __tablename__ = "roles"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(40), unique=True, nullable=False)
    label = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255))
    permissions = db.relationship(
        "Permission",
        secondary=role_permissions,
        lazy="selectin",
        backref=db.backref("roles", lazy="selectin"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Role {self.name}>"


class Permission(db.Model):
    __tablename__ = "permissions"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=False)
    description = db.Column(db.String(255), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Permission {self.code}>"


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(32), unique=True, nullable=False, default=lambda: uuid.uuid4().hex)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)
    can_generate_reports = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    last_login_at = db.Column(db.DateTime)
    last_login_ip = db.Column(db.String(64))

    role = db.relationship("Role", lazy="joined")
    assigned_sites = db.relationship(
        "Site",
        secondary=site_assignments,
        lazy="selectin",
        backref=db.backref("assigned_users", lazy="selectin"),
    )
    activity_logs = db.relationship(
        "ActivityLog",
        back_populates="user",
        lazy="dynamic",
        foreign_keys="ActivityLog.user_id",
    )

    # -- passwords ---------------------------------------------------------
    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    # -- identity ----------------------------------------------------------
    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def initials(self) -> str:
        return (self.first_name[:1] + self.last_name[:1]).upper()

    @property
    def is_admin(self) -> bool:
        return bool(self.role and self.role.name == "admin")

    @property
    def is_supervisor(self) -> bool:
        return bool(self.role and self.role.name == "supervisor")

    def has_permission(self, code: str) -> bool:
        if not self.is_active or not self.role:
            return False
        if self.role.name == "admin":
            return True
        return any(permission.code == code for permission in self.role.permissions)

    def permission_codes(self) -> set[str]:
        if self.is_admin:
            return {"*"}
        return {permission.code for permission in (self.role.permissions if self.role else [])}

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User {self.email}>"


# ---------------------------------------------------------------------------
# Sites and equipment
# ---------------------------------------------------------------------------
class Site(db.Model):
    __tablename__ = "sites"

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(32), unique=True, nullable=False, default=lambda: uuid.uuid4().hex)
    name = db.Column(db.String(160), nullable=False, index=True)
    client_name = db.Column(db.String(160), nullable=False)
    reference_number = db.Column(db.String(80), unique=True, nullable=False, index=True)
    address = db.Column(db.Text, nullable=False)
    contact_person = db.Column(db.String(120))
    contact_phone = db.Column(db.String(60))
    contact_email = db.Column(db.String(255))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    archived_at = db.Column(db.DateTime, index=True)
    archived_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    created_by = db.relationship("User", foreign_keys=[created_by_id])
    archived_by = db.relationship("User", foreign_keys=[archived_by_id])
    equipment = db.relationship(
        "Equipment",
        back_populates="site",
        lazy="selectin",
        order_by="Equipment.name",
    )
    photos = db.relationship(
        "Photo",
        back_populates="site",
        lazy="selectin",
        foreign_keys="Photo.site_id",
    )

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    @property
    def active_equipment(self) -> list["Equipment"]:
        return [item for item in self.equipment if item.archived_at is None]

    @property
    def equipment_count(self) -> int:
        return len(self.active_equipment)

    @property
    def inspected_count(self) -> int:
        return sum(1 for item in self.active_equipment if item.latest_inspection is not None)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Site {self.reference_number} {self.name}>"


class EquipmentCategory(db.Model):
    __tablename__ = "equipment_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    equipment = db.relationship("Equipment", back_populates="category", lazy="dynamic")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<EquipmentCategory {self.name}>"


class Equipment(db.Model):
    __tablename__ = "equipment"

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(32), unique=True, nullable=False, default=lambda: uuid.uuid4().hex)
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id"), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("equipment_categories.id"), nullable=False, index=True)

    name = db.Column(db.String(160), nullable=False, index=True)
    serial_number = db.Column(db.String(120), index=True)
    asset_number = db.Column(db.String(120), index=True)
    manufacturer = db.Column(db.String(120))
    model = db.Column(db.String(120))

    status = db.Column(
        db.Enum(EquipmentStatus, native_enum=False, values_callable=enum_values, validate_strings=True),
        nullable=False,
        default=EquipmentStatus.NOT_INSPECTED,
        index=True,
    )
    inspection_date = db.Column(db.Date, index=True)
    inspector_name = db.Column(db.String(120))
    inspection_result = db.Column(
        db.Enum(InspectionResult, native_enum=False, values_callable=enum_values, validate_strings=True)
    )
    inspection_notes = db.Column(db.Text)
    observations = db.Column(db.Text)

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    archived_at = db.Column(db.DateTime, index=True)
    archived_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    site = db.relationship("Site", back_populates="equipment")
    category = db.relationship("EquipmentCategory", back_populates="equipment")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    archived_by = db.relationship("User", foreign_keys=[archived_by_id])
    inspections = db.relationship(
        "Inspection",
        back_populates="equipment",
        lazy="selectin",
        order_by="desc(Inspection.inspection_date), desc(Inspection.id)",
    )
    photos = db.relationship(
        "Photo",
        back_populates="equipment_item",
        lazy="selectin",
        foreign_keys="Photo.equipment_id",
    )

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    @property
    def latest_inspection(self) -> "Inspection | None":
        return self.inspections[0] if self.inspections else None

    @property
    def inspection_count(self) -> int:
        return len(self.inspections)

    @property
    def display_location(self) -> str:
        return f"{self.site.name} ({self.site.reference_number})" if self.site else ""

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Equipment {self.name} @ site {self.site_id}>"


class Inspection(db.Model):
    __tablename__ = "inspections"
    __table_args__ = (
        db.Index("ix_inspections_equipment_date", "equipment_id", "inspection_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey("equipment.id"), nullable=False, index=True)
    inspection_date = db.Column(db.Date, nullable=False, index=True)
    inspector_name = db.Column(db.String(120), nullable=False)
    result = db.Column(
        db.Enum(InspectionResult, native_enum=False, values_callable=enum_values, validate_strings=True),
        nullable=False,
        index=True,
    )
    notes = db.Column(db.Text)
    observations = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    inspector_user_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    equipment = db.relationship("Equipment", back_populates="inspections")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    inspector_user = db.relationship("User", foreign_keys=[inspector_user_id])
    photos = db.relationship(
        "Photo",
        back_populates="inspection",
        lazy="selectin",
        foreign_keys="Photo.inspection_id",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Inspection {self.id} equipment={self.equipment_id} {self.result.value}>"


class Photo(db.Model):
    __tablename__ = "photos"

    id = db.Column(db.Integer, primary_key=True)
    site_id = db.Column(db.Integer, db.ForeignKey("sites.id"), nullable=False, index=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey("equipment.id"), index=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey("inspections.id"), index=True)

    storage_key = db.Column(db.String(300), nullable=False)
    thumbnail_key = db.Column(db.String(300), nullable=False)
    caption = db.Column(db.String(300))
    original_filename = db.Column(db.String(255))
    content_type = db.Column(db.String(80), nullable=False, default="image/jpeg")
    size_bytes = db.Column(db.Integer, nullable=False, default=0)
    width = db.Column(db.Integer)
    height = db.Column(db.Integer)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    site = db.relationship("Site", back_populates="photos", foreign_keys=[site_id])
    equipment_item = db.relationship("Equipment", back_populates="photos", foreign_keys=[equipment_id])
    inspection = db.relationship("Inspection", back_populates="photos", foreign_keys=[inspection_id])
    uploaded_by = db.relationship("User", foreign_keys=[uploaded_by_id])

    @property
    def scope_label(self) -> str:
        if self.inspection_id:
            return "Inspection evidence"
        if self.equipment_id:
            return "Equipment"
        return "Site"

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Photo {self.id} site={self.site_id}>"


# ---------------------------------------------------------------------------
# Activity log and settings
# ---------------------------------------------------------------------------
class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    action = db.Column(db.String(60), nullable=False, index=True)
    entity_type = db.Column(db.String(40), index=True)
    entity_id = db.Column(db.Integer)
    description = db.Column(db.String(500), nullable=False)
    ip_address = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="activity_logs")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ActivityLog {self.action} {self.created_at}>"


class AppSetting(db.Model):
    __tablename__ = "app_settings"

    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    @staticmethod
    def get(key: str, default: str | None = None) -> str | None:
        setting = db.session.get(AppSetting, key)
        return setting.value if setting and setting.value is not None else default

    @staticmethod
    def set(key: str, value: str | None) -> "AppSetting":
        setting = db.session.get(AppSetting, key)
        if setting is None:
            setting = AppSetting(key=key)
            db.session.add(setting)
        setting.value = value
        return setting
