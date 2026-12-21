import csv
import sqlite3
from contextlib import closing
from datetime import date

import pytest

from app.auth_settings import AuthSettings
from app.directory import initialize_master_directory
from app.identity_store import IdentityStore
from app.import_absences import Candidate, Entry, save_entries
from app.planning_store import PlanningStore
from app.reconcile_migration import ABSENCE_FIELDS, EMPLOYEE_FIELDS, ReconciliationError, reconcile


def write_csv(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def employee(number, *, first_name="Test", location="WAL", department="WAL-A", status="EXISTING_IMPORT_CANDIDATE"):
    return dict(zip(EMPLOYEE_FIELDS, (number, first_name, "Person", location, department, status)))


def day(value, *, number="TEST-001", code="F", status="LEGACY_REGULAR", candidate="YES", location="WAL", key=None):
    return dict(zip(ABSENCE_FIELDS, (
        key or f"excel-2026:{number}:{value}", number, value, location, code, "FULL_DAY", status,
        "CANDIDATE" if candidate == "YES" else "REVIEW", candidate,
    )))


def persist_import(db, row):
    candidate = Candidate(
        2, row["employee_number"], row["location_code"], row["date"], row["absence_code"],
        row["duration"], row["approval_status"], "Sample", "sample.xlsx", "Tage", "A2", row["absence_code"],
        row["migration_key"], "synthetic-hash",
    )
    save_entries(db, [Entry(candidate, "internal-one", date.fromisoformat(row["date"]), "F")])


@pytest.fixture
def migration(tmp_path):
    database = tmp_path / "planning.sqlite3"
    source = tmp_path / "source"
    source.mkdir()
    report = tmp_path / "private-report"
    with closing(sqlite3.connect(database)) as db, db:
        initialize_master_directory(db)
        db.executemany("INSERT INTO planning_locations (id, code, name) VALUES (?, ?, ?)", [
            ("north", "WAL", "Test Nord"), ("south", "BON", "Test Süd"),
        ])
        db.executemany("INSERT INTO planning_departments (id, code, name, location_id) VALUES (?, ?, ?, ?)", [
            ("north-a", "WAL-A", "Büro", "north"), ("south-a", "BON-A", "Büro", "south"),
        ])
        db.executemany("""
            INSERT INTO planning_employees (id, employee_number, first_name, last_name, location_id, department_id)
            VALUES (?, ?, 'Test', 'Person', 'north', 'north-a')
        """, [("internal-one", "TEST-001"), ("internal-two", "TEST-002")])
    settings = AuthSettings("development", "development", planning_database_path=database)
    PlanningStore.from_settings(settings).initialize()
    return database, source, report


def write_input(source, people, days):
    master = [dict(row, record_type="EMPLOYEE") for row in people]
    master.extend(dict(row, record_type="ABSENCE_CANDIDATE") for row in days)
    master.append({"record_type": "SOURCE_MARK", "classification": "REVIEW_IDENTITY", "source_cell": "C14"})
    write_csv(source / "employees_master.csv", (*EMPLOYEE_FIELDS, "employee_review_reason"), people)
    write_csv(source / "absences_candidates.csv", ABSENCE_FIELDS, days)
    master_fields = dict.fromkeys(("record_type", "classification", "source_cell", *EMPLOYEE_FIELDS, *ABSENCE_FIELDS))
    write_csv(source / "master.csv", list(master_fields), master)
    write_csv(source / "identity_review.csv", ("decision", "confirmed_employee_number"), [{}])
    write_csv(source / "review_groups.csv", ("decision", "confirmed_code"), [{}])
    write_csv(source / "prior_import_reconciliation.csv", ("migration_key", "employee_number", "date", "new_code"),
              [dict(row, new_code=row["absence_code"]) for row in days])


def test_full_read_only_reconciliation_preserves_prior_identities_and_corrected_days(migration):
    database, source, report = migration
    people = [employee("TEST-001"), employee("TEST-002", first_name="Changed", location="BON", department="BON-A"),
              employee("TEST-003", status="REVIEW"), employee("TEST-004", department="BON-A", status="REVIEW")]
    people[0]["employee_review_reason"] = "historical exit"
    days = [day("2026-06-01"), day("2026-07-01"), day("2026-08-01"), day("2026-09-01", status="APPROVED"),
            day("2026-10-01", code="KS", status="NOT_SPECIFIED"), day("2026-11-01", code="M", status="NOT_SPECIFIED"),
            day("2026-12-01", number="TEST-003", candidate="NO"), day("2027-01-02"),
            day("2027-01-03", code="KS", status="NOT_SPECIFIED", candidate="NO"),
            day("2027-01-04", code="KS", status="NOT_SPECIFIED", location="BON")]
    write_input(source, people, days)
    with closing(sqlite3.connect(database)) as db, db:
        for row in (days[0], days[1], days[2], day("2026-09-01"), days[-3]):
            persist_import(db, row)
        db.execute("UPDATE manual_absences SET code = 'KS', revision = 2 WHERE day = '2026-07-01'")
        db.execute("UPDATE manual_absences SET is_deleted = 1, revision = 2 WHERE day = '2026-08-01'")
        db.execute("INSERT INTO manual_absences VALUES ('TEST-001', '2026-12-16', 'KS', 1, 0)")

    original = database.read_bytes()
    summary = reconcile(source, database, report)
    assert database.read_bytes() == original
    assert summary["employees_by_status"] == {"present": 1, "different": 1, "missing": 1, "unresolved_scope": 1}
    assert summary["absence_candidates_by_status"] == {
        "present_equivalent": 2, "conflict": 4, "missing": 1, "unsupported_mapping": 1,
        "unknown_employee": 1, "needs_review": 1,
    }
    assert summary["unresolved_source_marks"] == 1
    assert summary["without_active_day"] == 6
    assert summary["database_only_days"] == 1
    assert summary["master_employee_differences"] == summary["master_absence_differences"] == summary["prior_comparison_differences"] == 0
    rows = {row["date"]: row for row in read_csv(report / "absences.csv")}
    assert rows["2026-07-01"]["reason"] == "imported_day_missing_or_changed"
    assert rows["2026-08-01"]["reason"] == "existing_deleted_day"
    assert rows["2026-09-01"]["reason"] == "different_imported_identity_type_duration_or_status"
    assert rows["2027-01-02"]["status"] == "present_equivalent"
    person = read_csv(report / "employees.csv")[0]
    assert (person["db_id"], person["equivalent_days"]) == ("internal-one", "2")
    assert person["employee_review_reason"] == "historical exit"


def test_duplicate_days_and_half_days_are_reported_without_expansion(migration):
    database, source, report = migration
    rows = [day("2026-12-24", code="KS", status="NOT_SPECIFIED"),
            day("2026-12-24", code="KS", status="NOT_SPECIFIED", key="distinct-key"),
            dict(day("2026-12-25", code="F", status="APPROVED"), duration="HALF_DAY")]
    write_input(source, [employee("TEST-001")], rows)
    summary = reconcile(source, database, report)
    assert summary["absence_candidates_by_status"] == {"conflict": 2, "unsupported_mapping": 1}
    assert summary["without_active_day"] == 3
    snapshot = database.read_bytes()
    with pytest.raises(FileExistsError):
        reconcile(source, database, report)
    assert database.read_bytes() == snapshot


def test_existing_period_is_compared_by_its_actual_days_across_years(migration):
    database, source, report = migration
    IdentityStore(database, "development", seed_demo_scopes=False).initialize()
    settings = AuthSettings("development", "development", planning_database_path=database)
    store = PlanningStore.from_settings(settings)
    saved = store.add_period("TEST-001", date(2026, 12, 31), date(2027, 1, 2), "KS", "demo-all")
    assert isinstance(saved, list) and len(saved) == 3
    write_input(source, [employee("TEST-001")], [
        day("2026-12-31", code="KS", status="NOT_SPECIFIED"), day("2027-01-02", code="KS", status="NOT_SPECIFIED"),
    ])
    summary = reconcile(source, database, report)
    assert summary["absence_candidates_by_status"] == {"present_equivalent": 2}
    assert summary["database_only_days"] == 1
    assert read_csv(report / "database_only_days.csv")[0]["day"] == "2027-01-01"
