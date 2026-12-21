import argparse
import csv
import json
import sqlite3
import sys
from collections import Counter
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .directory import has_master_directory
from .import_absences import Mappings, map_code
from .sample_planning import SAMPLE_CALENDAR_END, SAMPLE_CALENDAR_START


REPOSITORY = Path(__file__).resolve().parents[2]
EMPLOYEE_FIELDS = ("employee_number", "first_name", "last_name", "location_code", "department_code", "employee_status")
ABSENCE_FIELDS = (
    "migration_key", "employee_number", "date", "location_code", "absence_code", "duration", "approval_status",
    "review_status", "prior_import_candidate",
)
SEMANTIC_FIELDS = ("employee_number", "date", "location_code", "absence_code", "duration", "approval_status")
SOURCE_FIELDS = ("source_file", "source_sheet", "source_cell", "source_references")


class ReconciliationError(ValueError):
    pass


def read_rows(folder: Path, name: str, required: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        with (folder / name).open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            header = reader.fieldnames or []
            if len(set(header)) != len(header) or not set(required) <= set(header):
                raise ReconciliationError(f"{name}: missing or duplicate header fields")
            rows = []
            for row in reader:
                if None in row or None in row.values():
                    raise ReconciliationError(f"{name}:{reader.line_num}: wrong number of fields")
                rows.append({**row, "csv_line": str(reader.line_num)})
            return rows
    except (OSError, UnicodeError, csv.Error):
        raise ReconciliationError(f"{name}: cannot be read as UTF-8 CSV") from None


def indexed(rows: Iterable[dict[str, str]], key: str, name: str) -> dict[str, dict[str, str]]:
    result = {}
    for row in rows:
        value = row[key]
        if not value or value in result:
            raise ReconciliationError(f"{name}:{row['csv_line']}: missing or duplicate {key}")
        result[value] = row
    return result


def reference_differences(
    primary: dict[str, dict[str, str]], reference: dict[str, dict[str, str]], columns: tuple[str, ...],
) -> int:
    return len(primary.keys() ^ reference.keys()) + sum(
        any(primary[key][col] != reference[key][col] for col in columns) for key in primary.keys() & reference.keys()
    )


@dataclass(frozen=True)
class Snapshot:
    employees: dict[str, sqlite3.Row]
    scopes: set[tuple[str, str]]
    days: dict[tuple[str, str], sqlite3.Row]
    historical_days: set[tuple[str, str]]
    imports_by_key: dict[str, sqlite3.Row]
    imports_by_day: dict[tuple[str, str], sqlite3.Row]


def read_database(database: Path) -> Snapshot:
    uri = f"{database.as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")
        if not has_master_directory(db):
            raise ReconciliationError("Choose the initialized master-data planning database.")
        scopes = {(row[0], row[1]) for row in db.execute("""
            SELECT l.code, d.code FROM planning_departments d JOIN planning_locations l ON l.id = d.location_id
        """)}
        employees = {row["employee_number"]: row for row in db.execute("""
            SELECT e.id, e.employee_number, e.first_name, e.last_name,
                   l.code AS location_code, COALESCE(d.code, '') AS department_code
            FROM planning_employees e JOIN planning_locations l ON l.id = e.location_id
            LEFT JOIN planning_departments d ON d.id = e.department_id
        """)}
        days = {(row["employee_number"], row["day"]): row for row in db.execute("""
            SELECT a.employee_number, a.day, a.code, a.revision, a.is_deleted, h.source
            FROM manual_absences a LEFT JOIN manual_absence_history h
              ON h.employee_number = a.employee_number AND h.day = a.day AND h.revision = a.revision
        """)}
        historical_days = {(row[0], row[1]) for row in db.execute("SELECT DISTINCT employee_number, day FROM manual_absence_history")}
        imports: list[sqlite3.Row] = []
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'historical_absence_imports' AND type = 'table'").fetchone():
            imports = db.execute("""
                SELECT migration_key, employee_id, day, location_code, source_code, duration, approval_status, target_code
                FROM historical_absence_imports
            """).fetchall()
        return Snapshot(
            employees, scopes, days, historical_days, {row["migration_key"]: row for row in imports},
            {(row["employee_id"], row["day"]): row for row in imports},
        )


def compare_employee(source: dict[str, str], snapshot: Snapshot) -> tuple[str, str]:
    person = snapshot.employees.get(source["employee_number"])
    fields = ("first_name", "last_name", "location_code", "department_code")
    if person is not None:
        different = [field for field in fields if source[field] and source[field] != person[field]]
        if different:
            return "different", ", ".join(different)
    if (source["location_code"], source["department_code"]) not in snapshot.scopes:
        return "unresolved_scope", "missing_or_unknown_location_department_pair"
    return ("present", "same_identity_and_scope") if person else ("missing", "employee_number_not_in_database")


def compare_day(
    row: dict[str, str], snapshot: Snapshot, duplicates: bool, employee_status: str | None,
) -> tuple[str, str, str]:
    number, day = row["employee_number"], row["date"]
    if duplicates:
        return "conflict", "duplicate_source_key_or_day", ""
    if not row["migration_key"]:
        return "needs_review", "missing_migration_key", ""
    try:
        parsed_day = date.fromisoformat(day)
    except ValueError:
        return "needs_review", "invalid_date", ""
    if parsed_day.isoformat() != day or not SAMPLE_CALENDAR_START <= parsed_day <= SAMPLE_CALENDAR_END:
        return "needs_review", "outside_planning_calendar_or_noncanonical_date", ""
    person = snapshot.employees.get(number)
    if person is None:
        return "unknown_employee", "employee_number_not_in_database", ""
    if row["location_code"] != person["location_code"]:
        return "conflict", "different_location", ""

    current = snapshot.days.get((number, day))
    if current is not None and current["is_deleted"]:
        return "conflict", "existing_deleted_day", ""
    prior = snapshot.imports_by_key.get(row["migration_key"])
    if prior is None:
        prior = snapshot.imports_by_day.get((person["id"], day))
    target_code, mapping = map_code(row["absence_code"], row["approval_status"], row["location_code"], Mappings())
    if prior is not None:
        expected = (person["id"], day, row["location_code"], row["absence_code"], row["duration"], row["approval_status"])
        original = tuple(prior[field] for field in ("employee_id", "day", "location_code", "source_code", "duration", "approval_status"))
        if original != expected or (target_code is not None and prior["target_code"] != target_code):
            return "conflict", "different_imported_identity_type_duration_or_status", target_code or ""
        if current is None or current["code"] != prior["target_code"]:
            return "conflict", "imported_day_missing_or_changed", prior["target_code"]
        return "present_equivalent", "current_day_matches_import_provenance", prior["target_code"]

    if row["duration"] != "FULL_DAY":
        return "unsupported_mapping", "duration_unresolved", ""
    if target_code is None:
        return ("needs_review" if mapping.startswith("unconfirmed_") else "unsupported_mapping"), mapping, ""
    if current is not None:
        if current["code"] != target_code:
            return "conflict", "different_current_day_code", target_code
        return "present_equivalent", "current_day_matches_supported_code", target_code
    if (number, day) in snapshot.historical_days:
        return "conflict", "existing_history_without_current_day", target_code
    if employee_status != "present" or row["review_status"] != "CANDIDATE" or row["prior_import_candidate"] != "YES":
        return "needs_review", "source_or_employee_requires_approval", target_code
    return "missing", "eligible_mapping_without_current_day", target_code


def report_employees(
    source: dict[str, dict[str, str]], snapshot: Snapshot,
) -> dict[str, dict[str, str | int]]:
    rows = {}
    totals = Counter(number for (number, _), day in snapshot.days.items() if not day["is_deleted"])
    for number, row in source.items():
        status, reason = compare_employee(row, snapshot)
        person = snapshot.employees.get(number)
        rows[number] = {
            **{key: row.get(key, "") for key in (*EMPLOYEE_FIELDS, "employee_review_reason", "csv_line")},
            "status": status, "reason": reason, "db_id": person["id"] if person else "",
            **{f"db_{key}": person[key] if person else "" for key in EMPLOYEE_FIELDS[1:-1]},
            "active_db_days": totals[number], "candidate_days": 0, "equivalent_days": 0, "without_active_day": 0,
        }
    return rows


def report_absences(
    source: list[dict[str, str]], snapshot: Snapshot, employees: dict[str, dict[str, str | int]],
) -> list[dict[str, str | int]]:
    keys = Counter(row["migration_key"] for row in source)
    days = Counter((row["employee_number"], row["date"]) for row in source)
    reports: list[dict[str, str | int]] = []
    for row in source:
        number, day = row["employee_number"], row["date"]
        key = number, day
        current = snapshot.days.get(key)
        employee = employees.get(number)
        duplicates = keys[row["migration_key"]] > 1 or days[key] > 1
        status, reason, target = compare_day(row, snapshot, duplicates, str(employee["status"]) if employee else None)
        active = current is not None and not current["is_deleted"]
        _, mapping_review = map_code(row["absence_code"], row["approval_status"], row["location_code"], Mappings())
        if row["duration"] != "FULL_DAY":
            mapping_review = "unsupported_duration"
        if status == "present_equivalent":
            mapping_review = "verified_in_database"
        if employee is not None:
            employee["candidate_days"] = int(employee["candidate_days"]) + 1
            employee["equivalent_days"] = int(employee["equivalent_days"]) + (status == "present_equivalent")
            employee["without_active_day"] = int(employee["without_active_day"]) + (not active)
        reports.append({
            **{col: row.get(col, "") for col in (*ABSENCE_FIELDS, *SOURCE_FIELDS, "match_method", "review_reason", "csv_line")},
            "status": status, "reason": reason, "expected_db_code": target,
            "employee_status_in_comparison": employee["status"] if employee else "outside_employee_master",
            "mapping_review": mapping_review,
            "db_code": current["code"] if current else "", "db_revision": current["revision"] if current else "",
            "db_source": (current["source"] or "") if current else "", "active_db_day": int(active),
        })
    return reports


def spreadsheet_cell(value: str | int) -> str | int:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_csv(path: Path, rows: Iterable[dict[str, str | int]]) -> None:
    items = iter(rows)
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        first = next(items, None)
        if first is None:
            return
        writer = csv.DictWriter(file, fieldnames=list(first))
        writer.writeheader()
        writer.writerow({key: spreadsheet_cell(value) for key, value in first.items()})
        writer.writerows({key: spreadsheet_cell(value) for key, value in row.items()} for row in items)


def reconcile(source_dir: Path, database: Path, report_dir: Path) -> dict[str, object]:
    if report_dir.is_relative_to(REPOSITORY):
        raise ReconciliationError("The detail report directory must be outside the repository.")
    employee_source = indexed(read_rows(source_dir, "employees_master.csv", EMPLOYEE_FIELDS), "employee_number", "employees_master.csv")
    absence_source = read_rows(source_dir, "absences_candidates.csv", ABSENCE_FIELDS)
    reference = read_rows(source_dir, "master.csv", ("record_type", "classification", *EMPLOYEE_FIELDS, *ABSENCE_FIELDS))
    identities = read_rows(source_dir, "identity_review.csv", ("decision", "confirmed_employee_number"))
    review_groups = read_rows(source_dir, "review_groups.csv", ("decision", "confirmed_code"))
    previous = indexed(read_rows(source_dir, "prior_import_reconciliation.csv", ("migration_key", "employee_number", "date", "new_code")),
                       "migration_key", "prior_import_reconciliation.csv")
    ref_employees = indexed((row for row in reference if row["record_type"] == "EMPLOYEE"), "employee_number", "master.csv")
    ref_absences = indexed((row for row in reference if row["record_type"] == "ABSENCE_CANDIDATE"), "migration_key", "master.csv")
    unresolved_columns = ("csv_line", "source_location", "source_file", "source_sheet", "source_cell", "date", "absence_code", "classification", "reason")
    unresolved = [{key: row.get(key, "") for key in unresolved_columns} for row in reference
                  if row["record_type"] == "SOURCE_MARK" and row["classification"] == "REVIEW_IDENTITY" and not row["employee_number"]]
    absence_keys = {row["migration_key"] for row in absence_source}
    reference_diff = len(previous.keys() ^ absence_keys) + sum(
        (old["employee_number"], old["date"], old["new_code"]) != (row["employee_number"], row["date"], row["absence_code"])
        for row in absence_source if (old := previous.get(row["migration_key"])) is not None
    )
    master_day_diff = len(absence_keys ^ ref_absences.keys()) + sum(
        any(row[col] != other[col] for col in SEMANTIC_FIELDS)
        for row in absence_source if (other := ref_absences.get(row["migration_key"])) is not None
    )

    snapshot = read_database(database)
    employees = report_employees(employee_source, snapshot)
    absences = report_absences(absence_source, snapshot, employees)
    candidate_days = {(row["employee_number"], row["date"]) for row in absence_source}
    unmatched_db_days = [dict(row) for key, row in snapshot.days.items() if key not in candidate_days]
    unmatched_db_employees = [dict(row) for key, row in snapshot.employees.items() if key not in employee_source]
    totals = Counter((row["location_code"], str(row["date"])[:4], row["absence_code"], row["status"]) for row in absences)
    additional = [row for row in absences if row["prior_import_candidate"] == "NO"]
    additional_people = {(row["employee_number"], row["employee_status_in_comparison"]) for row in additional}
    summary = {
        "master_employees": len(employees), "database_employees": len(snapshot.employees),
        "employees_in_database": sum(bool(row["db_id"]) for row in employees.values()),
        "employees_by_status": dict(Counter(row["status"] for row in employees.values())),
        "absence_candidates": len(absences), "absence_candidates_by_status": dict(Counter(row["status"] for row in absences)),
        "without_active_day": sum(not row["active_db_day"] for row in absences),
        "additional_candidates": len(additional),
        "additional_candidates_by_status": dict(Counter(row["status"] for row in additional)),
        "additional_candidates_by_employee_scope": dict(Counter(row["employee_status_in_comparison"] for row in additional)),
        "additional_people_by_scope": dict(Counter(status for _, status in additional_people)),
        "additional_candidates_by_mapping": dict(Counter(row["mapping_review"] for row in additional)),
        "database_only_days": len(unmatched_db_days), "database_only_employees": len(unmatched_db_employees),
        "unresolved_source_marks": len(unresolved),
        "identity_review_rows": len(identities), "identity_rows_with_decisions": sum(bool(row["decision"].strip()) for row in identities),
        "review_groups": len(review_groups), "review_groups_with_decisions": sum(bool(row["decision"].strip()) for row in review_groups),
        "master_employee_differences": reference_differences(employee_source, ref_employees, EMPLOYEE_FIELDS),
        "master_absence_differences": master_day_diff, "prior_comparison_differences": reference_diff,
    }

    report_dir.mkdir(mode=0o700, exist_ok=False)
    write_csv(report_dir / "employees.csv", employees.values())
    write_csv(report_dir / "absences.csv", absences)
    write_csv(report_dir / "unresolved_source_marks.csv", unresolved)
    write_csv(report_dir / "database_only_days.csv", unmatched_db_days)
    write_csv(report_dir / "database_only_employees.csv", unmatched_db_employees)
    write_csv(report_dir / "absence_totals.csv", (
        {"location_code": location, "year": year, "absence_code": code, "status": status, "count": count}
        for (location, year, code, status), count in sorted(totals.items())
    ))
    (report_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile migration CSVs against a read-only SQLite snapshot.")
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True, help="new directory outside the repository for private reports")
    args = parser.parse_args()
    try:
        summary = reconcile(args.source_dir.resolve(), args.database.resolve(), args.report_dir.resolve())
    except ReconciliationError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("The database could not be read or the new report directory could not be written.", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
