import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from conftest import authorized_client


PERIOD_URL = "/api/planning/employees/1001/absence-periods"
SINGLE_DAY_URL = "/api/planning/employees/1001/absences"


def period(start: str, end: str, code: str = "KS") -> dict[str, str]:
    return {"start_day": start, "end_day": end, "code": code}


def read_absences(client: TestClient) -> dict[str, str]:
    employees = client.get("/api/planning").json()["employees"]
    return next(employee["absences"] for employee in employees if employee["employee_number"] == "1001")


def test_period_saves_each_calendar_day_and_is_visible_after_restart(
    client: TestClient, database_path: Path,
) -> None:
    days = ["2026-12-12", "2026-12-13", "2026-12-14"]
    response = client.post(PERIOD_URL, json=period(days[0], days[-1]))
    assert response.status_code == 201
    assert response.json() == [
        {"employee_number": "1001", "day": day, "code": "KS", "revision": 1} for day in days
    ]
    with authorized_client(database_path) as restarted:
        absences = read_absences(restarted)
        assert all(absences[day] == "KS" for day in days)
        history = restarted.get("/api/planning/history").json()["events"]
        assert [event["day"] for event in history] == days[::-1]
        assert all(event["action"] == "created" and event["new_code"] == "KS" for event in history)


def test_conflict_reports_all_occupied_days_without_saving_any_free_days(client: TestClient) -> None:
    before = read_absences(client)
    response = client.post(PERIOD_URL, json=period("2026-12-01", "2026-12-05"))
    assert response.status_code == 409
    assert response.json() == {"detail": {"occupied_days": ["2026-12-02", "2026-12-03", "2026-12-04"]}}
    assert read_absences(client) == before
    assert client.get("/api/planning/history").json()["events"] == []


def test_overlapping_requests_from_separate_apps_do_not_partially_save(
    client: TestClient, database_path: Path,
) -> None:
    barrier = Barrier(2, timeout=5)
    periods = [period("2026-12-12", "2026-12-14", "KS"), period("2026-12-14", "2026-12-16", "UA")]

    def submit(target: TestClient, payload: dict[str, str]):
        barrier.wait()
        return target.post(PERIOD_URL, json=payload)

    with authorized_client(database_path) as second:
        with ThreadPoolExecutor(max_workers=2) as executor:
            jobs = [executor.submit(submit, app, payload) for app, payload in zip((client, second), periods, strict=True)]
            results = [job.result() for job in jobs]

    assert sorted(result.status_code for result in results) == [201, 409]
    assert next(result.json() for result in results if result.status_code == 409) == {
        "detail": {"occupied_days": ["2026-12-14"]}
    }
    stored = {day: code for day, code in read_absences(client).items() if "2026-12-12" <= day <= "2026-12-16"}
    assert stored == {entry["day"]: entry["code"] for result in results if result.status_code == 201 for entry in result.json()}
    assert len(client.get("/api/planning/history").json()["events"]) == 3


def test_range_can_reuse_a_deleted_day_without_reusing_its_revision(client: TestClient) -> None:
    assert client.request("DELETE", f"{SINGLE_DAY_URL}/2026-12-02", json={"expected_revision": 0}).status_code == 204
    response = client.post(PERIOD_URL, json=period("2026-12-01", "2026-12-02"))
    assert response.status_code == 201
    assert [entry["revision"] for entry in response.json()] == [1, 2]
    assert client.patch(
        f"{SINGLE_DAY_URL}/2026-12-02", json={"code": "F", "expected_revision": 0},
    ).status_code == 409


@pytest.mark.parametrize(
    ("url", "payload", "status"),
    [
        (PERIOD_URL, period("2026-12-14", "2026-12-12"), 422),
        (PERIOD_URL, period("2027-12-31", "2028-01-01"), 404),
        (PERIOD_URL, period("2026-12-12", "2026-12-32"), 422),
        (PERIOD_URL, period("2026-12-12", "2026-12-14", "INVALID"), 422),
        ("/api/planning/employees/unknown/absence-periods", period("2026-12-12", "2026-12-14"), 404),
    ],
)
def test_invalid_periods_write_nothing(client: TestClient, url: str, payload: dict[str, str], status: int) -> None:
    before = read_absences(client)
    assert client.post(url, json=payload).status_code == status
    assert read_absences(client) == before
    assert client.get("/api/planning/history").json()["events"] == []


def test_period_and_audit_are_rolled_back_if_a_later_write_fails(database_path: Path) -> None:
    with authorized_client(database_path, raise_server_exceptions=False) as client:
        before = read_absences(client)
        with closing(sqlite3.connect(database_path)) as database, database:
            database.execute(
                """
                CREATE TRIGGER fail_period_audit BEFORE INSERT ON manual_absence_history
                WHEN NEW.day = '2026-12-13'
                BEGIN
                    SELECT RAISE(ABORT, 'test period audit write failure');
                END
                """
            )
        assert client.post(PERIOD_URL, json=period("2026-12-12", "2026-12-14")).status_code == 500
        assert read_absences(client) == before
        assert client.get("/api/planning/history").json()["events"] == []
