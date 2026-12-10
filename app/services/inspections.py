"""Inspection recording and equipment snapshot maintenance."""
from __future__ import annotations

from datetime import date

from ..extensions import db
from ..models import Equipment, EquipmentStatus, Inspection, InspectionResult

RESULT_TO_STATUS = {
    InspectionResult.PASSED: EquipmentStatus.PASSED,
    InspectionResult.FAILED: EquipmentStatus.FAILED,
    InspectionResult.REQUIRES_ATTENTION: EquipmentStatus.REQUIRES_ATTENTION,
}


def create_inspection(
    equipment: Equipment,
    *,
    inspection_date: date,
    inspector_name: str,
    result: InspectionResult | str,
    notes: str | None = None,
    observations: str | None = None,
    created_by=None,
    inspector_user=None,
) -> Inspection:
    """Create an immutable inspection and update the equipment summary.

    The equipment summary always reflects the most recent inspection by date,
    so back-dated inspection records do not incorrectly become the "latest".
    """
    result_enum = result if isinstance(result, InspectionResult) else InspectionResult(result)
    inspection = Inspection(
        equipment_id=equipment.id,
        inspection_date=inspection_date,
        inspector_name=inspector_name.strip(),
        result=result_enum,
        notes=(notes or "").strip() or None,
        observations=(observations or "").strip() or None,
        created_by_id=getattr(created_by, "id", None),
        inspector_user_id=getattr(inspector_user, "id", None),
    )
    db.session.add(inspection)
    db.session.flush()
    sync_equipment_snapshot(equipment)
    return inspection


def sync_equipment_snapshot(equipment: Equipment) -> None:
    latest = (
        Inspection.query.filter_by(equipment_id=equipment.id)
        .order_by(Inspection.inspection_date.desc(), Inspection.id.desc())
        .first()
    )
    if latest is None:
        equipment.status = EquipmentStatus.NOT_INSPECTED
        equipment.inspection_date = None
        equipment.inspector_name = None
        equipment.inspection_result = None
        equipment.inspection_notes = None
        return
    equipment.status = RESULT_TO_STATUS[latest.result]
    equipment.inspection_date = latest.inspection_date
    equipment.inspector_name = latest.inspector_name
    equipment.inspection_result = latest.result
    equipment.inspection_notes = latest.notes
