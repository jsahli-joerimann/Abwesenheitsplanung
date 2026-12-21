from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.capacity import build_capacity_report
from app.sample_planning import SAMPLE_PLANNING


CAPACITY = "/api/planning/capacity"
ABSENCE = "/api/planning/employees/1001/absences/2026-12-01"


def test_capacity_reports_daily_and_iso_week_totals(client: TestClient) -> None:
    response = client.get(CAPACITY)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    report = response.json()
    assert report["calendar_start"] == "2026-01-01"
    assert report["calendar_end"] == "2027-12-31"
    assert report["start_day"] == "2026-12-01"
    assert report["end_day"] == "2026-12-31"
    assert report["locations"] == ["Sargans", "Walenstadt"]
    assert report["departments"] == ["Logistik", "Produktion", "Verwaltung"]
    assert report["departments_by_location"] == {
        "Sargans": ["Logistik", "Produktion", "Verwaltung"],
        "Walenstadt": ["Logistik", "Produktion", "Verwaltung"],
    }
    assert report["selected_people"] == 12
    assert len(report["days"]) == 31
    assert [week["iso_week"] for week in report["weeks"]] == [49, 50, 51, 52, 53]
    assert all(week["iso_year"] == 2026 for week in report["weeks"])
    for key, total in report["totals"].items():
        assert total == sum(day[key] for day in report["days"])
        assert total == sum(week[key] for week in report["weeks"])


def test_department_and_location_filters_include_half_day_as_available_person(client: TestClient) -> None:
    result = client.get(CAPACITY, params={
        "location": "Walenstadt", "department": "Produktion",
        "start_day": "2026-12-08", "end_day": "2026-12-08",
    }).json()
    assert result["selected_people"] == 3
    assert result["days"] == [{
        "day": "2026-12-08",
        "scheduled_person_days": 3,
        "available_people": 3,
        "available_person_days": 2.5,
        "provisional_days": 0,
        "approved_vacation_days": 0.5,
        "weekend": False,
        "holiday_locations": [],
    }]
    assert result["weeks"][0]["iso_week"] == 50
    assert result["weeks"][0]["start_day"] == result["weeks"][0]["end_day"] == "2026-12-08"


def test_department_options_show_each_location_independently_of_report_filters() -> None:
    people = [
        SAMPLE_PLANNING.employees[0].model_copy(update={"location": "Test Nord", "department": "Montage"}),
        SAMPLE_PLANNING.employees[1].model_copy(update={"location": "Test Nord", "department": "Büro"}),
        SAMPLE_PLANNING.employees[2].model_copy(update={"location": "Test Süd", "department": "Büro"}),
        SAMPLE_PLANNING.employees[3].model_copy(update={"location": "Test Süd", "department": "Lager"}),
    ]
    plan = SAMPLE_PLANNING.model_copy(update={"employees": people})

    report = build_capacity_report(plan, {}, location="Test Nord", department="Montage")

    assert report.selected_people == 1
    assert report.departments == ["Büro", "Lager", "Montage"]
    assert report.departments_by_location == {"Test Nord": ["Büro", "Montage"], "Test Süd": ["Büro", "Lager"]}


def test_weekend_and_demo_holiday_have_no_scheduled_capacity(client: TestClient) -> None:
    result = client.get(CAPACITY, params={"start_day": "2026-12-25", "end_day": "2026-12-26"}).json()
    holiday, weekend = result["days"]
    assert holiday["holiday_locations"] == ["Sargans", "Walenstadt"]
    assert not holiday["weekend"]
    assert weekend["weekend"]
    assert weekend["holiday_locations"] == []
    assert holiday["scheduled_person_days"] == weekend["scheduled_person_days"] == 0
    assert holiday["available_people"] == weekend["available_people"] == 0
    assert result["totals"]["available_person_days"] == 0


def test_a_site_holiday_only_removes_that_site_from_the_schedule() -> None:
    day = date(2026, 12, 1)
    report = build_capacity_report(SAMPLE_PLANNING, {"Walenstadt": {day}}, start_day=day, end_day=day)
    only_day = report.days[0]
    assert only_day.holiday_locations == ["Walenstadt"]
    assert report.selected_people == 12
    assert only_day.scheduled_person_days == 6
    assert only_day.available_people == 5


def test_capacity_reads_current_plan_and_approval_reclassifies_person_days(client: TestClient) -> None:
    filters = {"location": "Walenstadt", "start_day": "2026-12-01", "end_day": "2026-12-01"}
    before = client.get(CAPACITY, params=filters).json()["days"][0]
    assert before["available_people"] == before["available_person_days"] == 6

    assert client.post(ABSENCE, json={"code": "PF"}).status_code == 201
    provisional = client.get(CAPACITY, params=filters).json()["days"][0]
    assert provisional["scheduled_person_days"] == 6
    assert provisional["available_people"] == provisional["available_person_days"] == 5
    assert provisional["provisional_days"] == 1
    assert provisional["approved_vacation_days"] == 0

    approved = client.post("/api/planning/employees/1001/vacation-approvals", json={
        "days": [{"day": "2026-12-01", "expected_revision": 1}],
    })
    assert approved.status_code == 200
    after = client.get(CAPACITY, params=filters).json()["days"][0]
    assert after == provisional | {"provisional_days": 0, "approved_vacation_days": 1}


@pytest.mark.parametrize("filters", [
    {"location": "unknown"},
    {"department": "unknown"},
    {"start_day": "2026-12-12", "end_day": "2026-12-11"},
    {"start_day": "2025-12-31"},
    {"end_day": "2028-01-01"},
])
def test_invalid_capacity_filters_are_rejected(client: TestClient, filters: dict[str, str]) -> None:
    assert client.get(CAPACITY, params=filters).status_code == 422
