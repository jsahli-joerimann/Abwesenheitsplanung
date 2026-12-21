import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import authorized_client


PERIOD_URL = "/api/planning/employees/1001/absence-periods"
DAY_URL = "/api/planning/employees/1001/absences"


def selection(code: str | None, *days: tuple[str, int]) -> dict:
    return {"code": code, "days": [{"day": day, "expected_revision": revision} for day, revision in days]}


def absences(client: TestClient) -> dict[str, str]:
    people = client.get("/api/planning").json()["employees"]
    return next(person["absences"] for person in people if person["employee_number"] == "1001")


def history(client: TestClient) -> list[dict]:
    return client.get("/api/planning/history").json()["events"]


def test_batch_updates_only_the_explicitly_selected_seeded_and_manual_days(client: TestClient) -> None:
    assert client.post(f"{DAY_URL}/2026-12-01", json={"code": "HF"}).status_code == 201
    before = absences(client)
    updated = client.patch(PERIOD_URL, json=selection("KS", ("2026-12-01", 1), ("2026-12-03", 0)))

    assert updated.status_code == 200
    assert updated.json() == [
        {"day": "2026-12-01", "revision": 2}, {"day": "2026-12-03", "revision": 1},
    ]
    assert absences(client) == before | {"2026-12-01": "KS", "2026-12-03": "KS"}
    assert [(event["day"], event["previous_code"], event["new_code"]) for event in history(client)[:2]] == [
        ("2026-12-03", "F", "KS"), ("2026-12-01", "HF", "KS"),
    ]


def test_batch_delete_is_persistent_and_audited_per_day(client: TestClient, database_path: Path) -> None:
    assert client.post(f"{DAY_URL}/2026-12-01", json={"code": "HF"}).status_code == 201
    response = client.patch(PERIOD_URL, json=selection(None, ("2026-12-01", 1), ("2026-12-02", 0)))
    assert response.status_code == 200
    with authorized_client(database_path) as restarted:
        remaining = absences(restarted)
        assert "2026-12-01" not in remaining and "2026-12-02" not in remaining
        assert remaining["2026-12-03"] == "F"
        assert [(event["action"], event["previous_code"], event["new_code"]) for event in history(restarted)[:2]] == [
            ("deleted", "F", None), ("deleted", "HF", None),
        ]


@pytest.mark.parametrize("next_code", ["KS", None])
def test_stale_and_missing_days_block_the_whole_batch(client: TestClient, next_code: str | None) -> None:
    assert client.patch(f"{DAY_URL}/2026-12-03", json={"code": "UA", "expected_revision": 0}).status_code == 200
    before = absences(client)
    response = client.patch(PERIOD_URL, json=selection(
        next_code, ("2026-12-02", 0), ("2026-12-03", 0), ("2026-12-05", 0),
    ))
    assert response.status_code == 409
    assert response.json() == {"detail": {"conflicting_days": ["2026-12-03", "2026-12-05"]}}
    assert absences(client) == before
    assert len(history(client)) == 1


def test_reselecting_an_existing_code_is_a_noop(client: TestClient) -> None:
    response = client.patch(PERIOD_URL, json=selection("F", ("2026-12-02", 0)))
    assert response.status_code == 200
    assert response.json() == []
    assert history(client) == []


@pytest.mark.parametrize(("payload", "status"), [
    (selection("KS"), 422),
    (selection("KS", ("2026-12-02", 0), ("2026-12-02", 0)), 422),
    (selection("INVALID", ("2026-12-02", 0)), 422),
    ({"days": [{"day": "2026-12-02", "expected_revision": 0}]}, 422),
    (selection(None, ("2028-01-01", 0)), 404),
])
def test_invalid_batch_is_rejected(client: TestClient, payload: dict, status: int) -> None:
    assert client.patch(PERIOD_URL, json=payload).status_code == status
    assert absences(client)["2026-12-02"] == "F"
    assert history(client) == []


def test_batch_and_audit_roll_back_together(database_path: Path) -> None:
    with authorized_client(database_path, raise_server_exceptions=False) as client:
        before = absences(client)
        with closing(sqlite3.connect(database_path)) as database, database:
            database.execute("""
                CREATE TRIGGER fail_batch_audit BEFORE INSERT ON manual_absence_history
                WHEN NEW.day = '2026-12-03'
                BEGIN
                    SELECT RAISE(ABORT, 'test batch audit write failure');
                END
            """)
        response = client.patch(PERIOD_URL, json=selection(None, ("2026-12-02", 0), ("2026-12-03", 0)))
        assert response.status_code == 500
        assert absences(client) == before
        assert history(client) == []
