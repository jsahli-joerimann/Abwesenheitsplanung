import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import authorized_client


EMPLOYEE = "1001"
DAY = "2026-12-01"
ROUTE = f"/api/planning/employees/{EMPLOYEE}/absences/{DAY}"


def read_employee(client: TestClient) -> dict:
    employees = client.get("/api/planning").json()["employees"]
    return next(person for person in employees if person["employee_number"] == EMPLOYEE)


def read_history(database_path: Path, day: str = DAY) -> list[tuple]:
    with closing(sqlite3.connect(database_path)) as database:
        return database.execute(
            """
            SELECT revision, previous_code, new_code, source, recorded_at
            FROM manual_absence_history
            WHERE employee_number = ? AND day = ?
            ORDER BY revision
            """,
            (EMPLOYEE, day),
        ).fetchall()


def test_change_is_persisted_with_audit_history(client: TestClient, database_path: Path) -> None:
    assert client.post(ROUTE, json={"code": "HF"}).status_code == 201
    response = client.patch(ROUTE, json={"code": "KS", "expected_revision": 1})
    assert response.status_code == 200
    assert response.json() == {"employee_number": EMPLOYEE, "day": DAY, "code": "KS", "revision": 2}

    with authorized_client(database_path) as restarted:
        record = read_employee(restarted)
        assert record["absences"][DAY] == "KS"
        assert record["manual_absence_revisions"][DAY] == 2

    changes = read_history(database_path)
    assert [change[:4] for change in changes] == [
        (1, None, "HF", "local_demo"),
        (2, "HF", "KS", "local_demo"),
    ]
    assert all(change[4] for change in changes)


def test_stale_change_cannot_replace_a_newer_revision(client: TestClient, database_path: Path) -> None:
    assert client.post(ROUTE, json={"code": "HF"}).status_code == 201
    with authorized_client(database_path) as second_client:
        old_revision = read_employee(second_client)["manual_absence_revisions"][DAY]
        assert client.patch(ROUTE, json={"code": "KS", "expected_revision": old_revision}).status_code == 200
        assert client.patch(ROUTE, json={"code": "HF", "expected_revision": 2}).status_code == 200
        stale = second_client.patch(ROUTE, json={"code": "PF", "expected_revision": old_revision})

    assert stale.status_code == 409
    assert read_employee(client)["absences"][DAY] == "HF"
    assert len(read_history(database_path)) == 3


def test_reselecting_the_same_code_does_not_write_history(client: TestClient, database_path: Path) -> None:
    assert client.post(ROUTE, json={"code": "HF"}).status_code == 201
    unchanged = client.patch(ROUTE, json={"code": "HF", "expected_revision": 1})
    assert unchanged.status_code == 200
    assert unchanged.json()["revision"] == 1
    assert len(read_history(database_path)) == 1


def test_sample_entry_can_be_edited_with_conflict_protection(
    client: TestClient, database_path: Path
) -> None:
    day = "2026-12-02"
    sample_route = f"/api/planning/employees/{EMPLOYEE}/absences/{day}"

    unchanged = client.patch(sample_route, json={"code": "F", "expected_revision": 0})
    assert unchanged.status_code == 200
    assert unchanged.json()["revision"] == 0
    assert read_history(database_path, day) == []

    edited = client.patch(sample_route, json={"code": "KS", "expected_revision": 0})
    assert edited.status_code == 200
    assert edited.json()["revision"] == 1
    assert client.patch(sample_route, json={"code": "UA", "expected_revision": 0}).status_code == 409
    assert client.post(sample_route, json={"code": "UA"}).status_code == 409

    with authorized_client(database_path) as restarted:
        record = read_employee(restarted)
        assert record["absences"][day] == "KS"
        assert record["manual_absence_revisions"][day] == 1
    assert [change[:4] for change in read_history(database_path, day)] == [
        (1, "F", "KS", "local_demo"),
    ]


def test_patch_cannot_create_an_entry_on_a_free_day(client: TestClient) -> None:
    assert client.patch(ROUTE, json={"code": "KS", "expected_revision": 0}).status_code == 404
    record = read_employee(client)
    assert DAY not in record["absences"]
    assert record["manual_absence_revisions"] == {}


@pytest.mark.parametrize("payload", [
    {"code": "KS"},
    {"code": "KS", "expected_revision": -1},
    {"code": "KS", "expected_revision": "1"},
    {"code": "UNKNOWN", "expected_revision": 1},
])
def test_change_rejects_invalid_code_or_revision(client: TestClient, payload: dict) -> None:
    assert client.post(ROUTE, json={"code": "HF"}).status_code == 201
    assert client.patch(ROUTE, json=payload).status_code == 422
    assert read_employee(client)["absences"][DAY] == "HF"


def test_existing_database_is_upgraded_without_rewriting_past_entries(database_path: Path) -> None:
    with closing(sqlite3.connect(database_path)) as database, database:
        database.execute(
            """
            CREATE TABLE manual_absences (
                employee_number TEXT NOT NULL,
                day TEXT NOT NULL,
                code TEXT NOT NULL,
                PRIMARY KEY (employee_number, day)
            )
            """
        )
        database.execute("INSERT INTO manual_absences VALUES (?, ?, ?)", (EMPLOYEE, DAY, "HF"))

    with authorized_client(database_path) as client:
        record = read_employee(client)
        assert record["absences"][DAY] == "HF"
        assert record["manual_absence_revisions"][DAY] == 1
        assert read_history(database_path) == []
        assert client.patch(ROUTE, json={"code": "KS", "expected_revision": 1}).status_code == 200

    with authorized_client(database_path) as restarted:
        assert read_employee(restarted)["manual_absence_revisions"][DAY] == 2
        assert read_history(database_path)[0][:4] == (2, "HF", "KS", "local_demo")


def test_edit_rolls_back_when_audit_write_fails(database_path: Path) -> None:
    with authorized_client(database_path, raise_server_exceptions=False) as client:
        assert client.post(ROUTE, json={"code": "HF"}).status_code == 201
        with closing(sqlite3.connect(database_path)) as database, database:
            database.execute(
                """
                CREATE TRIGGER fail_audit_insert BEFORE INSERT ON manual_absence_history
                BEGIN
                    SELECT RAISE(ABORT, 'test audit write failure');
                END
                """
            )
        response = client.patch(ROUTE, json={"code": "KS", "expected_revision": 1})
        assert response.status_code == 500
        record = read_employee(client)
        assert record["absences"][DAY] == "HF"
        assert record["manual_absence_revisions"][DAY] == 1
        assert len(read_history(database_path)) == 1
