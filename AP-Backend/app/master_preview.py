from pathlib import Path

from fastapi import APIRouter, HTTPException

from .auth import Auth, PlanningSession
from .reconcile_migration import ReconciliationError, read_rows


router = APIRouter()

EMPLOYEE_FIELDS = ("employee_number", "first_name", "last_name", "location_code", "department_name", "department_code")
DAY_FIELDS = ("employee_number", "location_code", "date", "absence_code", "duration", "approval_status", "review_status")
MARK_FIELDS = ("source_location", "date", "absence_code", "source_mark", "source_sheet", "source_cell")


def load_master_view(folder: Path) -> dict[str, list[dict[str, str]]]:
    employees = read_rows(folder, "employees_master.csv", EMPLOYEE_FIELDS)
    days = read_rows(folder, "absences_candidates.csv", DAY_FIELDS)
    reference = read_rows(folder, "master.csv", ("record_type", "classification", "employee_number", *MARK_FIELDS))
    unresolved = [row for row in reference if row["record_type"] == "SOURCE_MARK"
                  and row["classification"] == "REVIEW_IDENTITY" and not row["employee_number"]]
    return {
        "employees": [{field: row[field] for field in EMPLOYEE_FIELDS} for row in employees],
        "days": [{field: row[field] for field in DAY_FIELDS} for row in days],
        "unresolved": [{field: row[field] for field in MARK_FIELDS} for row in unresolved],
    }


@router.get("/api/planning/master-preview", summary="Lokalen Masterbestand anzeigen")
def master_preview(auth: Auth, session: PlanningSession) -> dict[str, list[dict[str, str]]]:
    folder = auth.settings.master_source_dir
    if folder is None or not auth.can_view_master(session):
        raise HTTPException(403, "Local master view is not available for this session")
    try:
        return load_master_view(folder)
    except ReconciliationError:
        raise HTTPException(503, "Local master CSV could not be read") from None
