import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from conftest import authorized_client


EMPLOYEE = "1001"
MANUAL_DAY = "2026-12-01"
SAMPLE_DAY = "2026-12-02"


def absence_url(day: str) -> str:
    return f"/api/planning/employees/{EMPLOYEE}/absences/{day}"


def read_employee(client: TestClient) -> dict:
    return next(
        employee for employee in client.get("/api/planning").json()["employees"]
        if employee["employee_number"] == EMPLOYEE
    )


def read_history(database_path: Path, day: str) -> list[tuple]:
    with closing(sqlite3.connect(database_path)) as database:
        return database.execute(
            """
            SELECT revision, previous_code, new_code
            FROM manual_absence_history
            WHERE employee_number = ? AND day = ?
            ORDER BY revision
            """,
            (EMPLOYEE, day),
        ).fetchall()


def test_deleted_sample_stays_empty_after_restart_and_accepts_new_entry(
    client: TestClient, database_path: Path,
) -> None:
    url = absence_url(SAMPLE_DAY)
    deleted = client.request("DELETE", url, json={"expected_revision": 0})
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert SAMPLE_DAY not in read_employee(client)["absences"]
    assert SAMPLE_DAY not in read_employee(client)["manual_absence_revisions"]
    assert read_history(database_path, SAMPLE_DAY) == [(1, "F", None)]

    with authorized_client(database_path) as restarted:
        assert SAMPLE_DAY not in read_employee(restarted)["absences"]
        assert restarted.request("DELETE", url, json={"expected_revision": 0}).status_code == 404
        recreated = restarted.post(url, json={"code": "KS"})
        assert recreated.status_code == 201
        assert recreated.json()["revision"] == 2
        assert restarted.request("DELETE", url, json={"expected_revision": 0}).status_code == 409
        assert read_employee(restarted)["absences"][SAMPLE_DAY] == "KS"

    assert read_history(database_path, SAMPLE_DAY) == [(1, "F", None), (2, None, "KS")]


def test_stale_request_cannot_delete_changed_or_recreated_manual_entry(
    client: TestClient, database_path: Path,
) -> None:
    url = absence_url(MANUAL_DAY)
    assert client.post(url, json={"code": "HF"}).status_code == 201
    assert client.patch(url, json={"code": "KS", "expected_revision": 1}).status_code == 200
    assert client.request("DELETE", url, json={"expected_revision": 1}).status_code == 409
    assert read_employee(client)["absences"][MANUAL_DAY] == "KS"
    assert client.request("DELETE", url, json={"expected_revision": 2}).status_code == 204
    assert client.patch(url, json={"code": "F", "expected_revision": 2}).status_code == 404
    assert MANUAL_DAY not in read_employee(client)["absences"]

    recreated = client.post(url, json={"code": "HF"})
    assert recreated.json()["revision"] == 4
    assert client.request("DELETE", url, json={"expected_revision": 1}).status_code == 409
    assert read_employee(client)["absences"][MANUAL_DAY] == "HF"
    assert read_history(database_path, MANUAL_DAY) == [
        (1, None, "HF"), (2, "HF", "KS"), (3, "KS", None), (4, None, "HF"),
    ]


def test_delete_requires_a_valid_revision(client: TestClient) -> None:
    url = absence_url(SAMPLE_DAY)
    assert client.request("DELETE", url, json={}).status_code == 422
    assert client.request("DELETE", url, json={"expected_revision": -1}).status_code == 422
    assert client.request("DELETE", url, json={"expected_revision": "0"}).status_code == 422
    assert read_employee(client)["absences"][SAMPLE_DAY] == "F"


def test_existing_history_is_preserved_when_enabling_deletions(database_path: Path) -> None:
    with closing(sqlite3.connect(database_path)) as database, database:
        database.execute(
            """
            CREATE TABLE manual_absences (
                employee_number TEXT NOT NULL,
                day TEXT NOT NULL,
                code TEXT NOT NULL,
                revision INTEGER NOT NULL,
                PRIMARY KEY (employee_number, day)
            )
            """
        )
        database.execute(
            """
            CREATE TABLE manual_absence_history (
                employee_number TEXT NOT NULL,
                day TEXT NOT NULL,
                revision INTEGER NOT NULL,
                previous_code TEXT,
                new_code TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'local_demo',
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (employee_number, day, revision)
            )
            """
        )
        database.execute("INSERT INTO manual_absences VALUES (?, ?, ?, 1)", (EMPLOYEE, MANUAL_DAY, "HF"))
        database.execute(
            "INSERT INTO manual_absence_history VALUES (?, ?, 1, NULL, 'HF', 'local_demo', '2026-12-10 09:00:00')",
            (EMPLOYEE, MANUAL_DAY),
        )

    with authorized_client(database_path) as client:
        assert read_employee(client)["absences"][MANUAL_DAY] == "HF"
        assert client.request("DELETE", absence_url(MANUAL_DAY), json={"expected_revision": 1}).status_code == 204

    assert read_history(database_path, MANUAL_DAY) == [(1, None, "HF"), (2, "HF", None)]
    with closing(sqlite3.connect(database_path)) as database:
        assert database.execute(
            "SELECT source, recorded_at FROM manual_absence_history WHERE revision = 1"
        ).fetchone() == ("local_demo", "2026-12-10 09:00:00")
