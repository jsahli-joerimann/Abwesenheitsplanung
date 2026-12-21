import pytest
from fastapi.testclient import TestClient


def approval_url(employee: str = "1007") -> str:
    return f"/api/planning/employees/{employee}/vacation-approvals"


def approval(*days: tuple[str, int]) -> dict:
    return {"days": [{"day": day, "expected_revision": revision} for day, revision in days]}


def absences(client: TestClient, employee: str = "1007") -> dict:
    employees = client.get("/api/planning").json()["employees"]
    return next(item["absences"] for item in employees if item["employee_number"] == employee)


def test_approval_changes_only_the_selected_existing_dates(client: TestClient) -> None:
    before = absences(client)
    dates = ("2026-12-09", "2026-12-10")
    response = client.post(approval_url(), json=approval(*((day, 0) for day in dates)))
    assert response.status_code == 200
    assert response.json() == [
        {"employee_number": "1007", "day": day, "code": "F", "revision": 1} for day in dates
    ]
    assert absences(client) == before | {day: "F" for day in dates}
    assert absences(client)["2026-12-11"] == "PF"
    history = client.get("/api/planning/history").json()["events"]
    assert [(entry["day"], entry["previous_code"], entry["new_code"]) for entry in history] == [
        ("2026-12-10", "PF", "F"), ("2026-12-09", "PF", "F"),
    ]


def test_approval_refuses_non_provisional_and_empty_days_as_a_unit(client: TestClient) -> None:
    before = absences(client)
    response = client.post(approval_url(), json=approval(
        ("2026-12-08", 0), ("2026-12-09", 0), ("2026-12-25", 0),
    ))
    assert response.status_code == 409
    assert response.json() == {"detail": {"conflicting_days": ["2026-12-08", "2026-12-25"]}}
    assert absences(client) == before
    assert client.get("/api/planning/history").json()["events"] == []


def test_approval_requires_current_revisions_and_can_only_be_applied_once(client: TestClient) -> None:
    dates = ("2026-12-12", "2026-12-13")
    period_url = "/api/planning/employees/1001/absence-periods"
    assert client.post(period_url, json={"start_day": dates[0], "end_day": dates[1], "code": "PF"}).status_code == 201

    day_url = f"/api/planning/employees/1001/absences/{dates[1]}"
    assert client.patch(day_url, json={"code": "KS", "expected_revision": 1}).status_code == 200
    assert client.patch(day_url, json={"code": "PF", "expected_revision": 2}).status_code == 200
    stale = approval((dates[0], 1), (dates[1], 1))
    assert client.post(approval_url("1001"), json=stale).status_code == 409
    assert all(absences(client, "1001")[day] == "PF" for day in dates)

    current = approval((dates[0], 1), (dates[1], 3))
    response = client.post(approval_url("1001"), json=current)
    assert response.status_code == 200
    assert [entry["revision"] for entry in response.json()] == [2, 4]
    assert client.post(approval_url("1001"), json=current).status_code == 409
    history = client.get("/api/planning/history").json()["events"]
    assert sum(entry["previous_code"] == "PF" and entry["new_code"] == "F" for entry in history) == 2


@pytest.mark.parametrize(("employee", "payload", "status"), [
    ("1007", approval(), 422),
    ("1007", approval(("2026-12-09", 0), ("2026-12-09", 0)), 422),
    ("1007", approval(("2026-12-09", -1)), 422),
    ("1007", approval(("2028-01-01", 0)), 404),
    ("missing", approval(("2026-12-09", 0)), 404),
])
def test_approval_rejects_invalid_selection(client: TestClient, employee: str, payload: dict, status: int) -> None:
    assert client.post(approval_url(employee), json=payload).status_code == status
    assert absences(client)["2026-12-09"] == "PF"
