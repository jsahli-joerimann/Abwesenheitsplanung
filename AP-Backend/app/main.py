from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .auth import Auth, AuthContext, DevelopmentProvider, PlanningSession, require_csrf, require_supervisor
from .auth import router as auth_router
from .auth_settings import AuthSettings
from .capacity import CapacityReport, InvalidCapacitySelection, build_capacity_report
from .entra import EntraProvider
from .identity_store import IdentityStore, Session
from .master_preview import router as master_preview_router
from .planning_models import (
    AbsenceHistoryPage,
    AbsenceState,
    BatchAbsenceChange,
    ChangeAbsence,
    ChangedAbsenceDay,
    CreateAbsence,
    CreateAbsencePeriod,
    DeleteAbsence,
    HealthResponse,
    ManualAbsence,
    PlanningResponse,
    VersionedSelection,
)
from .planning_store import DEMO_DATABASE_PATH, BatchChangeConflict, OccupiedDays, PlanningStore, StoredAbsence
from .sample_planning import DEFAULT_PLANNING_END, DEFAULT_PLANNING_START, SAMPLE_PLANNING, SAMPLE_SITE_HOLIDAYS

router = APIRouter()
data_router = APIRouter(dependencies=[Depends(require_supervisor)])


def get_planning_store(request: Request) -> PlanningStore:
    return cast(PlanningStore, request.app.state.planning_store)


PlanningStoreDependency = Annotated[PlanningStore, Depends(get_planning_store)]


def authorize_write(
    employee_number: str, request: Request, auth: Auth, session: PlanningSession, store: PlanningStoreDependency,
) -> Session:
    require_csrf(request, auth, session)
    employee = store.employee(employee_number)
    if employee is None:
        raise HTTPException(404, "Employee not found")
    if not session.can_edit(employee.location_id, employee.department_id):
        raise HTTPException(403, "Employee is outside the assigned scope")
    return session


WriteSession = Annotated[Session, Depends(authorize_write)]


@router.get("/api/health", summary="API-Status")
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="absence-planner")


@data_router.get("/api/planning", summary="Planungsdaten")
def planning(
    store: PlanningStoreDependency, session: PlanningSession, start_day: date | None = None, end_day: date | None = None,
) -> PlanningResponse:
    if (start_day is None) != (end_day is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Provide both calendar dates")
    start = start_day or DEFAULT_PLANNING_START
    end = end_day or DEFAULT_PLANNING_END
    if not SAMPLE_PLANNING.calendar_start <= start <= end <= SAMPLE_PLANNING.calendar_end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Calendar range is outside the planning period")
    plan = store.read(start, end)
    for employee in plan.employees:
        employee.editable = session.can_edit(employee.location_id, employee.department_id)
        if not employee.editable:
            employee.partial_days = sorted(day for day, code in employee.absences.items() if code == "HF")
            employee.unavailable_days = sorted(day for day, code in employee.absences.items() if code != "HF")
            employee.absences.clear()
            employee.manual_absence_revisions.clear()
    return plan


@data_router.get("/api/planning/capacity", summary="Kapazität nach Datum und ISO-Kalenderwoche")
def planning_capacity(
    store: PlanningStoreDependency,
    response: Response,
    session: PlanningSession,
    start_day: date | None = None,
    end_day: date | None = None,
    location: str | None = None,
    company: str | None = None,
    department: str | None = None,
) -> CapacityReport:
    try:
        result = build_capacity_report(
            store.read(), {} if store.master_data else SAMPLE_SITE_HOLIDAYS,
            start_day=start_day or DEFAULT_PLANNING_START, end_day=end_day or DEFAULT_PLANNING_END,
            location=location, company=company, department=department,
            can_read_details=lambda employee: session.can_edit(employee.location_id, employee.department_id),
        )
    except InvalidCapacitySelection as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    response.headers["Cache-Control"] = "no-store"
    return result


@data_router.get("/api/planning/history", summary="Änderungshistorie im zugewiesenen Bereich")
def planning_history(
    store: PlanningStoreDependency,
    response: Response,
    session: PlanningSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    before: Annotated[int | None, Query(ge=1, le=9_007_199_254_740_991)] = None,
) -> AbsenceHistoryPage:
    response.headers["Cache-Control"] = "no-store"
    numbers = [
        employee.employee_number for employee in store.employees()
        if session.can_edit(employee.location_id, employee.department_id)
    ]
    return store.read_history(limit, before, numbers)


@data_router.post(
    "/api/planning/employees/{employee_number}/absences/{day}",
    summary="Abwesenheit für einen Tag erfassen",
    status_code=status.HTTP_201_CREATED,
    responses={404: {"description": "Mitarbeiter oder Tag unbekannt"}, 409: {"description": "Tag bereits belegt"}},
)
def create_absence(
    employee_number: str, day: date, entry: CreateAbsence, store: PlanningStoreDependency, session: WriteSession,
) -> ManualAbsence:
    result = store.add_period(employee_number, day, day, entry.code, session.user.id)
    return require_created_absences(result, conflict_detail="Planning day already occupied")[0]


@data_router.post(
    "/api/planning/employees/{employee_number}/absence-periods",
    summary="Abwesenheit für einen Zeitraum erfassen",
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "Mitarbeiter oder Planungstag unbekannt"},
        409: {"description": "Mindestens ein Tag ist bereits belegt"},
        422: {"description": "Ungültiger Zeitraum oder ungültiges Kürzel"},
    },
)
def create_absence_period(
    employee_number: str, entry: CreateAbsencePeriod, store: PlanningStoreDependency, session: WriteSession,
) -> list[ManualAbsence]:
    return require_created_absences(
        store.add_period(employee_number, entry.start_day, entry.end_day, entry.code, session.user.id)
    )


def require_created_absences(
    result: list[ManualAbsence] | OccupiedDays | Literal["not_found", "invalid_period"],
    *,
    conflict_detail: str | None = None,
) -> list[ManualAbsence]:
    if result == "not_found":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Employee or planning day not found")
    if result == "invalid_period":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "End day must not precede start day")
    if isinstance(result, OccupiedDays):
        detail = conflict_detail or {"occupied_days": [day.isoformat() for day in result.days]}
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    return result


@data_router.post(
    "/api/planning/employees/{employee_number}/vacation-approvals",
    summary="Gewählte provisorische Ferientage genehmigen",
    responses={
        404: {"description": "Mitarbeiter oder Planungstag unbekannt"},
        409: {"description": "Ein gewählter Tag wurde geändert oder ist nicht provisorisch"},
        422: {"description": "Ungültige oder doppelte Tage"},
    },
)
def approve_vacation(
    employee_number: str, approval: VersionedSelection, store: PlanningStoreDependency, session: WriteSession,
) -> Sequence[ManualAbsence]:
    return require_batch_change(
        store.change_batch(employee_number, selected_revisions(approval), "F", session.user.id, required_code="PF")
    )


@data_router.patch(
    "/api/planning/employees/{employee_number}/absence-periods",
    summary="Gewählte Abwesenheiten gemeinsam ändern oder löschen",
    responses={
        404: {"description": "Mitarbeiter oder Planungstag unbekannt"},
        409: {"description": "Mindestens ein ausgewählter Eintrag ist nicht mehr aktuell"},
        422: {"description": "Ungültige oder doppelte Tage"},
    },
)
def change_absence_period(
    employee_number: str, selection: BatchAbsenceChange, store: PlanningStoreDependency, session: WriteSession,
) -> list[ChangedAbsenceDay]:
    entries = require_batch_change(
        store.change_batch(employee_number, selected_revisions(selection), selection.code, session.user.id)
    )
    return [ChangedAbsenceDay(day=entry.day, revision=entry.revision) for entry in entries]


def selected_revisions(selection: VersionedSelection) -> dict[date, int]:
    expected_revisions = {entry.day: entry.expected_revision for entry in selection.days}
    if len(expected_revisions) != len(selection.days):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Duplicate planning days")
    return expected_revisions


def require_batch_change(
    result: list[StoredAbsence] | BatchChangeConflict | Literal["not_found"],
) -> list[StoredAbsence]:
    if result == "not_found":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Employee or planning day not found")
    if isinstance(result, BatchChangeConflict):
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"conflicting_days": [day.isoformat() for day in result.days]}
        )
    return result


@data_router.patch(
    "/api/planning/employees/{employee_number}/absences/{day}",
    summary="Abwesenheit bearbeiten",
    responses={
        404: {"description": "Eintrag unbekannt"},
        409: {"description": "Eintrag wurde inzwischen geändert"},
    },
)
def change_absence(
    employee_number: str, day: date, entry: ChangeAbsence, store: PlanningStoreDependency, session: WriteSession,
) -> AbsenceState:
    return require_updated_absence(store.change(employee_number, day, entry.code, entry.expected_revision, session.user.id))


def require_updated_absence(result: AbsenceState | Literal["not_found", "stale"]) -> AbsenceState:
    if result == "not_found":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Absence not found")
    if result == "stale":
        raise HTTPException(status.HTTP_409_CONFLICT, "Absence has changed")
    return result


@data_router.delete(
    "/api/planning/employees/{employee_number}/absences/{day}",
    summary="Abwesenheit löschen",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"description": "Eintrag unbekannt oder bereits gelöscht"},
        409: {"description": "Eintrag wurde inzwischen geändert"},
    },
)
def delete_absence(
    employee_number: str, day: date, entry: DeleteAbsence, store: PlanningStoreDependency, session: WriteSession,
) -> Response:
    require_updated_absence(store.change(employee_number, day, None, entry.expected_revision, session.user.id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def create_app(database_path: Path = DEMO_DATABASE_PATH, settings: AuthSettings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        config = settings or AuthSettings.from_env()
        config.validate()
        store = PlanningStore.from_settings(config, database_path)
        store.initialize()
        identities = IdentityStore(store.database_path, config.realm, seed_demo_scopes=not store.master_data)
        identities.initialize()
        provider = DevelopmentProvider() if config.provider == "development" else EntraProvider(config)
        application.state.planning_store = store
        application.state.auth = AuthContext(config, identities, provider)
        yield

    application = FastAPI(title="API der Abwesenheitsplanung", lifespan=lifespan)
    application.include_router(auth_router)
    application.include_router(router)
    application.include_router(data_router)
    application.include_router(master_preview_router)

    @application.middleware("http")
    async def response_security(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith(("/api/", "/auth/")):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @application.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": [{"loc": item["loc"], "type": item["type"]} for item in error.errors()]},
        )
    return application


app = create_app()
