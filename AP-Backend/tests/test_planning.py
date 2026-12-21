from datetime import date
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from app.planning_models import AbsenceCode, PlanningResponse


@pytest.fixture
def planning(client: TestClient) -> PlanningResponse:
    response = client.get("/api/planning")

    assert response.status_code == 200
    assert response.json()["days"] == [f"2026-12-{day:02}" for day in range(1, 32)]
    return PlanningResponse.model_validate_json(response.content)


def test_planning_covers_december(planning: PlanningResponse) -> None:
    assert planning.days == [date(2026, 12, day) for day in range(1, 32)]
    assert planning.calendar_start == date(2026, 1, 1)
    assert planning.calendar_end == date(2027, 12, 31)


def test_planning_returns_an_iso_week_across_the_year_boundary(client: TestClient) -> None:
    response = client.get("/api/planning", params={"start_day": "2026-12-28", "end_day": "2027-01-03"})
    assert response.status_code == 200
    data = PlanningResponse.model_validate_json(response.content)
    assert data.days == [date(2026, 12, day) for day in range(28, 32)] + [
        date(2027, 1, day) for day in range(1, 4)
    ]
    assert len(data.employees) == 12
    assert all(employee.absences.keys() <= set(data.days) for employee in data.employees)
    assert all(employee.manual_absence_revisions.keys() <= set(data.days) for employee in data.employees)
    employee = next(item for item in data.employees if item.employee_number == "1009")
    assert employee.absences == {date(2026, 12, 28): "F", date(2026, 12, 29): "F"}


def test_planning_accepts_a_full_year_and_isolates_entries_by_window(client: TestClient) -> None:
    response = client.post(
        "/api/planning/employees/1001/absence-periods",
        json={"start_day": "2026-12-31", "end_day": "2027-01-02", "code": "KS"},
    )
    assert response.status_code == 201
    assert [entry["day"] for entry in response.json()] == ["2026-12-31", "2027-01-01", "2027-01-02"]

    response = client.get("/api/planning", params={"start_day": "2027-01-01", "end_day": "2027-12-31"})
    assert response.status_code == 200
    data = PlanningResponse.model_validate_json(response.content)
    assert len(data.days) == 365
    assert data.days[0] == date(2027, 1, 1)
    assert data.days[-1] == date(2027, 12, 31)
    employee = next(item for item in data.employees if item.employee_number == "1001")
    assert employee.absences == {date(2027, 1, 1): "KS", date(2027, 1, 2): "KS"}
    assert employee.manual_absence_revisions == {date(2027, 1, 1): 1, date(2027, 1, 2): 1}


@pytest.mark.parametrize("params", [
    {"start_day": "2026-12-01"},
    {"end_day": "2026-12-31"},
    {"start_day": "2027-01-02", "end_day": "2027-01-01"},
    {"start_day": "2025-12-31", "end_day": "2026-01-03"},
    {"start_day": "2027-12-26", "end_day": "2028-01-01"},
])
def test_invalid_planning_range_is_rejected(client: TestClient, params: dict[str, str]) -> None:
    assert client.get("/api/planning", params=params).status_code == 422


def test_planning_has_unique_employees_across_locations(planning: PlanningResponse) -> None:
    employees = planning.employees
    assert len(employees) >= 12
    assert len({employee.employee_number for employee in employees}) == len(employees)
    assert {employee.location for employee in employees} == {"Walenstadt", "Sargans"}
    assert len({employee.department for employee in employees}) >= 3


def test_absences_reference_known_days_and_cover_all_codes(planning: PlanningResponse) -> None:
    days = set(planning.days)
    assert all(employee.absences.keys() <= days for employee in planning.employees)
    codes = {code for employee in planning.employees for code in employee.absences.values()}
    assert codes == set(get_args(AbsenceCode))


def test_swagger_and_openapi_document_both_responses(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]

    for route, model in (("/api/health", "HealthResponse"), ("/api/planning", "PlanningResponse")):
        schema = paths[route]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        assert schema["$ref"] == f"#/components/schemas/{model}"
