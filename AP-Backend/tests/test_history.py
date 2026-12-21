import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient


HISTORY_URL = "/api/planning/history"
DAY = "2026-12-01"
ABSENCE_URL = f"/api/planning/employees/1001/absences/{DAY}"


def test_fresh_history_is_empty(client: TestClient) -> None:
    response = client.get(HISTORY_URL)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"events": [], "next_before": None}


def test_history_lists_audit_events_in_write_order(client: TestClient) -> None:
    assert client.post(ABSENCE_URL, json={"code": "HF"}).status_code == 201
    assert client.patch(ABSENCE_URL, json={"code": "KS", "expected_revision": 1}).status_code == 200
    assert client.request("DELETE", ABSENCE_URL, json={"expected_revision": 2}).status_code == 204
    assert client.request("DELETE", ABSENCE_URL, json={"expected_revision": 2}).status_code == 404

    page = client.get(HISTORY_URL).json()
    events = page["events"]
    assert page["next_before"] is None
    assert [(event["action"], event["previous_code"], event["new_code"]) for event in events] == [
        ("deleted", "KS", None), ("changed", "HF", "KS"), ("created", None, "HF"),
    ]
    assert [event["revision"] for event in events] == [3, 2, 1]
    assert all(
        event["employee_number"] == "1001" and event["employee_name"] == "Lina Bergmann"
        and event["day"] == DAY and event["source"] == "local_demo"
        and event["recorded_at"].endswith("Z")
        for event in events
    )


def test_history_pagination_has_no_duplicates_when_new_events_arrive(client: TestClient) -> None:
    assert client.post(ABSENCE_URL, json={"code": "HF"}).status_code == 201
    assert client.patch(ABSENCE_URL, json={"code": "KS", "expected_revision": 1}).status_code == 200
    first = client.get(HISTORY_URL, params={"limit": 1}).json()
    assert [event["revision"] for event in first["events"]] == [2]
    assert first["next_before"] is not None

    assert client.patch(ABSENCE_URL, json={"code": "UA", "expected_revision": 2}).status_code == 200
    older = client.get(HISTORY_URL, params={"limit": 1, "before": first["next_before"]}).json()
    assert [event["revision"] for event in older["events"]] == [1]
    assert older["next_before"] is None

    refreshed = client.get(HISTORY_URL).json()
    assert [event["revision"] for event in refreshed["events"]] == [3, 2, 1]


def test_history_is_limited_to_demo_source(client: TestClient, database_path: Path) -> None:
    with closing(sqlite3.connect(database_path)) as database, database:
        database.execute(
            """
            INSERT INTO manual_absence_history (employee_number, day, revision, new_code, source)
            VALUES ('1001', '2026-12-01', 1, 'HF', 'other_test_source')
            """
        )
    assert client.get(HISTORY_URL).json() == {"events": [], "next_before": None}


def test_history_rejects_out_of_range_pagination(client: TestClient) -> None:
    for params in ({"limit": 0}, {"limit": 101}, {"before": 0}):
        assert client.get(HISTORY_URL, params=params).status_code == 422
