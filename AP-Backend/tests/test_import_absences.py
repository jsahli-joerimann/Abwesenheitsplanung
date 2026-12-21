import csv
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth_settings import AuthSettings
from app.directory import initialize_master_directory
from app.import_absences import COLUMNS, main
from app.main import create_app
from app.planning_store import PlanningStore


def cell(
    day="2026-12-25", *, employee="TEST-01", location="SAG", code="F", status="APPROVED",
    duration="FULL_DAY", key=None, mark=None,
):
    return (employee, location, day, code, duration, status, "Example", "test.xlsx", "Calendar", "A2",
            mark or code, key or f"test:{employee}:{day}")


def write_source(path: Path, *rows: tuple[str, ...]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        writer.writerows(rows)


@pytest.fixture
def migration(tmp_path, monkeypatch):
    database = tmp_path / "planning-master.sqlite3"
    source = tmp_path / "absences.csv"
    selection = tmp_path / "selection.json"
    backup = tmp_path / "backup.sqlite3"
    with closing(sqlite3.connect(database)) as db, db:
        initialize_master_directory(db)
        for i, location in enumerate(("SAG", "WAL", "BON"), 1):
            db.execute("INSERT INTO planning_locations (id, code, name) VALUES (?, ?, ?)", (location, location, location))
            db.execute("INSERT INTO planning_departments (id, code, name, location_id) VALUES (?, ?, ?, ?)",
                       (location, location, "Test", location))
            db.execute("""
                INSERT INTO planning_employees (id, employee_number, first_name, last_name, location_id, department_id)
                VALUES (?, ?, 'Test', 'Person', ?, ?)
            """, (f"internal-{i}", f"TEST-0{i}", location, location))

    settings = AuthSettings("development", "development", planning_database_path=database)
    PlanningStore.from_settings(settings).initialize()

    def run(*options):
        monkeypatch.setattr(sys, "argv", ["import_absences", "--source", str(source), "--database", str(database), *options])
        return main()

    def apply(*options):
        return run("--apply", "--selection", str(selection), "--backup", str(backup), "--confirm-approved", *options)

    return database, source, selection, backup, settings, run, apply


def test_historical_days_are_atomic_repeatable_and_visible_in_scoped_history(migration, capsys) -> None:
    database, source, selection, backup, settings, run, apply = migration
    write_source(source, cell(), cell("2027-01-03", code="KS", status="NOT_SPECIFIED"))
    original = database.read_bytes()
    assert run("--dry-run", "--selection-out", str(selection)) == 0
    output = capsys.readouterr().out
    assert "Valid: 2; already imported: 0" in output
    assert "TEST-01" not in output and "test.xlsx" not in output
    assert database.read_bytes() == original
    assert not backup.exists()

    application = create_app(settings=settings)
    with TestClient(application, base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("INSERT INTO app_scopes VALUES ('demo-all', 'SAG', 'SAG')")
        started_at = datetime.now(timezone.utc).replace(microsecond=0)
        assert apply() == 0
        assert backup.exists()
        with closing(sqlite3.connect(backup)) as db:
            assert db.execute("SELECT count(*) FROM manual_absences").fetchone() == (0,)
        with closing(sqlite3.connect(database)) as db:
            assert db.execute("SELECT day, code, revision FROM manual_absences ORDER BY day").fetchall() == [
                ("2026-12-25", "F", 1), ("2027-01-03", "KS", 1),
            ]
            assert db.execute("""
                SELECT employee_id, approval_status, source_sheet, source_cell FROM historical_absence_imports ORDER BY day
            """).fetchall() == [("internal-1", "APPROVED", "Calendar", "A2"),
                                 ("internal-1", "NOT_SPECIFIED", "Calendar", "A2")]
            assert db.execute("SELECT count(*) FROM app_users").fetchone() == (5,)
        assert apply() == 0
        assert "Imported: 0; previously imported in selection: 2" in capsys.readouterr().out

        login_headers = {"Origin": settings.frontend_origin}
        assert client.post("/auth/development", headers=login_headers, json={"account": "demo-all"}).status_code == 204
        response = client.get("/api/planning", params={"start_day": "2026-12-25", "end_day": "2027-01-03"})
        person = response.json()["employees"][0]
        assert person["absences"] == {"2026-12-25": "F", "2027-01-03": "KS"}
        history = client.get("/api/planning/history").json()["events"]
        assert {event["day"] for event in history} == {"2026-12-25", "2027-01-03"}
        assert all(event["source"] == "excel_import" and event["actor_name"] is None for event in history)
        assert all(started_at <= datetime.fromisoformat(event["recorded_at"]) <= datetime.now(timezone.utc) for event in history)
        assert "source_cell" not in history[0]
        assert client.post("/auth/development", headers=login_headers, json={"account": "demo-walenstadt"}).status_code == 204
        assert client.get("/api/planning/history").json()["events"] == []
        masked = client.get("/api/planning").json()["employees"][0]
        assert masked["absences"] == {} and masked["unavailable_days"] == ["2026-12-25"]

        write_source(source, cell(mark="modified after import"), cell("2027-01-03", code="KS", status="NOT_SPECIFIED"))
        assert run() == 0
        output = capsys.readouterr().out
        assert "conflict_imported_source: 1" in output and "already imported: 1" in output


def test_dry_run_distinguishes_review_issues_and_explicit_mapping_decisions(migration, capsys) -> None:
    _, source, selection, _, _, run, apply = migration
    write_source(source, cell(), cell("2026-12-15", employee="TEST-02", location="WAL", status="LEGACY_REGULAR"),
                 cell("2026-12-14", employee="TEST-03", location="BON", status="NOT_SPECIFIED"),
                 cell("2026-12-13", code="M", status="NOT_SPECIFIED"), cell("2026-12-12", status="UNKNOWN"),
                 cell("2026-12-11", duration="HALF_DAY"), cell("2026-12-10", location="WAL"),
                 cell("2026-12-09", employee="MISSING"), cell("2026-12-08"), cell("2026-12-08", key="duplicate-day"),
                 cell("2026-12-07", key="duplicate-key"), cell("2026-12-06", key="duplicate-key"),
                 cell("2028-01-01"))
    assert run() == 0
    result = capsys.readouterr().out
    for reason in ("unconfirmed_wal_regular: 1", "unconfirmed_bon_vacation: 1", "unsupported_m: 1",
                   "unsupported_status: 1", "unsupported_duration: 1", "conflict_location: 1",
                   "conflict_duplicate: 4", "invalid_date: 1", "unmatched: 1"):
        assert reason in result
    assert run("--wal-regular-as-f", "--bon-vacation", "PF", "--selection-out", str(selection)) == 0
    assert json.loads(selection.read_text())["lines"] == [2, 3, 4]
    assert apply() == 1
    assert apply("--wal-regular-as-f", "--bon-vacation", "PF") == 0
    with closing(sqlite3.connect(migration[0])) as db:
        assert db.execute("SELECT target_code, approval_status FROM historical_absence_imports ORDER BY day").fetchall() == [
            ("PF", "NOT_SPECIFIED"), ("F", "LEGACY_REGULAR"), ("F", "APPROVED"),
        ]


def test_changed_source_and_late_manual_tombstone_block_the_selected_batch(migration, capsys) -> None:
    database, source, selection, backup, _, run, apply = migration
    write_source(source, cell(), cell("2027-01-03"))
    assert run("--selection-out", str(selection)) == 0
    write_source(source, cell(mark="edited"), cell("2027-01-03"))
    assert apply() == 1
    assert "selection does not match" in capsys.readouterr().err
    write_source(source, cell(), cell("2027-01-03"))
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("INSERT INTO manual_absences VALUES ('TEST-01', '2027-01-03', 'F', 2, 1)")
    snapshot = database.read_bytes()
    assert apply() == 1
    assert "conflict_occupied_day: 1" in capsys.readouterr().out
    assert database.read_bytes() == snapshot and not backup.exists()


def test_import_failure_rolls_back_planning_history_and_provenance(migration, capsys) -> None:
    database, source, selection, backup, _, run, apply = migration
    write_source(source, cell(), cell("2027-01-03"))
    assert run("--selection-out", str(selection)) == 0
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""
            CREATE TRIGGER fail_history BEFORE INSERT ON manual_absence_history WHEN NEW.day = '2027-01-03'
            BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END
        """)
    assert apply() == 1
    assert "No changes from this transaction were committed" in capsys.readouterr().err
    assert backup.exists()
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT count(*) FROM manual_absences").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM manual_absence_history").fetchone() == (0,)
        assert db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'historical_absence_imports'").fetchone() is None
