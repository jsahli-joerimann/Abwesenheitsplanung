from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field


AbsenceCode = Literal["PF", "F", "HF", "UK", "KS", "UA", "FT"]
BASE_ABSENCE_REVISION = 0
PlanningRevision = Annotated[int, Field(strict=True, ge=BASE_ABSENCE_REVISION)]
AbsenceRevision = Annotated[int, Field(strict=True, ge=1)]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: Literal["absence-planner"]


class EmployeePlanning(BaseModel):
    employee_id: str = ""
    location_id: str = ""
    department_id: str = ""
    employee_number: str
    first_name: str
    last_name: str
    company: str = ""
    department: str
    location: str
    absences: dict[date, AbsenceCode]
    manual_absence_revisions: dict[date, AbsenceRevision] = Field(default_factory=dict)
    editable: bool = False
    unavailable_days: list[date] = Field(default_factory=list)
    partial_days: list[date] = Field(default_factory=list)


class PlanningResponse(BaseModel):
    calendar_start: date
    calendar_end: date
    days: list[date]
    employees: list[EmployeePlanning]
    site_absences: dict[str, dict[date, Literal["F", "FT"]]] = Field(default_factory=dict)


class CreateAbsence(BaseModel):
    code: AbsenceCode


class CreateAbsencePeriod(CreateAbsence):
    start_day: date
    end_day: date


class AbsenceState(CreateAbsence):
    employee_number: str
    day: date
    revision: PlanningRevision


class ManualAbsence(AbsenceState):
    revision: AbsenceRevision


class ChangeAbsence(CreateAbsence):
    expected_revision: PlanningRevision


class DeleteAbsence(BaseModel):
    expected_revision: PlanningRevision


class VersionedDay(BaseModel):
    day: date
    expected_revision: PlanningRevision


class VersionedSelection(BaseModel):
    days: Annotated[list[VersionedDay], Field(min_length=1)]


class BatchAbsenceChange(VersionedSelection):
    code: AbsenceCode | None


class ChangedAbsenceDay(BaseModel):
    day: date
    revision: AbsenceRevision


class AbsenceHistoryEvent(BaseModel):
    employee_number: str
    employee_name: str | None
    day: date
    revision: AbsenceRevision
    recorded_at: AwareDatetime
    source: Literal["local_demo", "manual", "excel_import"]
    actor_name: str | None = None
    action: Literal["created", "changed", "deleted"]
    previous_code: AbsenceCode | None
    new_code: AbsenceCode | None


class AbsenceHistoryPage(BaseModel):
    events: list[AbsenceHistoryEvent]
    next_before: int | None
