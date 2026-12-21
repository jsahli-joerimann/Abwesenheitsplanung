import argparse
import csv
import hashlib
import io
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal

from .directory import has_master_directory
from .planning_models import AbsenceCode
from .planning_store import create_imported_absence
from .sample_planning import SAMPLE_CALENDAR_END, SAMPLE_CALENDAR_START


COLUMNS = (
    "employee_number", "location_code", "date", "absence_code", "duration", "approval_status",
    "source_category", "source_file", "source_sheet", "source_cell", "source_mark", "migration_key",
)
DIRECT_CODES: dict[str, AbsenceCode] = {"UA": "UA", "UK": "UK", "KS": "KS", "FT": "FT"}


class ImportRejected(ValueError):
    pass


@dataclass(frozen=True)
class Mappings:
    wal_regular_as_f: bool = False
    bon_vacation: Literal["F", "PF"] | None = None


@dataclass(frozen=True)
class Candidate:
    line: int
    employee_number: str
    location_code: str
    day: str
    source_code: str
    duration: str
    approval_status: str
    source_category: str
    source_file: str
    source_sheet: str
    source_cell: str
    source_mark: str
    migration_key: str
    fingerprint: str


@dataclass(frozen=True)
class Source:
    fingerprint: str
    candidates: list[Candidate]
    malformed_lines: list[int]


@dataclass(frozen=True)
class Entry:
    candidate: Candidate
    employee_id: str
    day: date
    code: AbsenceCode


@dataclass
class Plan:
    status: dict[int, str] = field(default_factory=dict)
    valid: dict[int, Entry] = field(default_factory=dict)


def read_source(path: Path) -> Source:
    if path.name.lower() != "absences.csv":
        raise ImportRejected("Only absences.csv is accepted as an import source.")
    try:
        content = path.read_bytes()
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(reader, [])) != COLUMNS:
            raise ImportRejected("absences.csv:1: unexpected CSV header.")
        candidates: list[Candidate] = []
        malformed: list[int] = []
        for values in reader:
            if not values:
                continue
            if len(values) != len(COLUMNS) or any(not value.strip() for i, value in enumerate(values) if i != 10):
                malformed.append(reader.line_num)
                continue
            fingerprint = hashlib.sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()
            candidates.append(Candidate(reader.line_num, *values, fingerprint))
    except csv.Error:
        raise ImportRejected(f"absences.csv:{reader.line_num}: invalid CSV syntax.") from None
    except (OSError, UnicodeError):
        raise ImportRejected("absences.csv could not be read as UTF-8.") from None
    return Source(hashlib.sha256(content).hexdigest(), candidates, malformed)


def map_code(code: str, status: str, location: str, mappings: Mappings) -> tuple[AbsenceCode | None, str]:
    if code == "F" and status == "APPROVED":
        return "F", "valid"
    if code == "PF" and status == "PENDING":
        return "PF", "valid"
    if code == "HF" and status == "APPROVED":
        return "HF", "valid"
    if code in DIRECT_CODES and status == "NOT_SPECIFIED":
        return DIRECT_CODES[code], "valid"
    if code == "F" and status == "LEGACY_REGULAR" and location == "WAL":
        return ("F", "valid") if mappings.wal_regular_as_f else (None, "unconfirmed_wal_regular")
    if code == "F" and status == "NOT_SPECIFIED" and location == "BON":
        return (mappings.bon_vacation, "valid") if mappings.bon_vacation else (None, "unconfirmed_bon_vacation")
    if code in {"F", "PF", "HF", *DIRECT_CODES}:
        return None, "unsupported_status"
    return None, {"M": "unsupported_m", "U": "unsupported_u", "Z": "unsupported_z"}.get(code, "unsupported_code")


def build_plan(db: sqlite3.Connection, source: Source, mappings: Mappings) -> Plan:
    people = {number: (employee_id, location_code) for number, employee_id, location_code in db.execute("""
        SELECT e.employee_number, e.id, l.code FROM planning_employees e
        JOIN planning_locations l ON l.id = e.location_id
    """)}
    occupied = set(db.execute("""
        SELECT employee_number, day FROM manual_absences
        UNION SELECT employee_number, day FROM manual_absence_history
    """))
    imported = {}
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'historical_absence_imports'").fetchone():
        imported = {key: (employee_id, day, fingerprint, code) for key, employee_id, day, fingerprint, code in db.execute("""
            SELECT migration_key, employee_id, day, fingerprint, target_code FROM historical_absence_imports
        """)}
    imported_days = {(employee_id, day) for employee_id, day, _, _ in imported.values()}
    keys = Counter(row.migration_key for row in source.candidates)
    days = Counter((row.employee_number, row.day) for row in source.candidates)
    plan = Plan(status=dict.fromkeys(source.malformed_lines, "invalid_row"))

    for row in source.candidates:
        key = (row.employee_number, row.day)
        status = "conflict_duplicate"
        if keys[row.migration_key] == 1 and days[key] == 1:
            status = "invalid_date"
            try:
                day = date.fromisoformat(row.day)
            except ValueError:
                day = None
            if day is not None and day.isoformat() == row.day and SAMPLE_CALENDAR_START <= day <= SAMPLE_CALENDAR_END:
                code, status = map_code(row.source_code, row.approval_status, row.location_code, mappings)
                person = people.get(row.employee_number)
                previous = imported.get(row.migration_key)
                if person is None:
                    status = "unmatched_employee"
                elif person[1] != row.location_code:
                    status = "conflict_location"
                elif previous:
                    expected = (person[0], row.day, row.fingerprint)
                    unchanged = previous[:3] == expected and (code is None or previous[3] == code)
                    status = "already_imported" if unchanged else "conflict_imported_source"
                elif (person[0], row.day) in imported_days or key in occupied:
                    status = "conflict_occupied_day"
                elif row.duration != ("HALF_DAY" if code == "HF" else "FULL_DAY"):
                    status = "unsupported_duration"
                elif code is not None:
                    plan.valid[row.line] = Entry(row, person[0], day, code)
        plan.status[row.line] = status
    return plan


def save_entries(db: sqlite3.Connection, entries: list[Entry]) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS historical_absence_imports (
            migration_key TEXT NOT NULL PRIMARY KEY,
            employee_id TEXT NOT NULL REFERENCES planning_employees(id), day TEXT NOT NULL,
            fingerprint TEXT NOT NULL, target_code TEXT NOT NULL, location_code TEXT NOT NULL,
            source_code TEXT NOT NULL, duration TEXT NOT NULL, approval_status TEXT NOT NULL,
            source_category TEXT NOT NULL, source_file TEXT NOT NULL, source_sheet TEXT NOT NULL,
            source_cell TEXT NOT NULL, source_mark TEXT NOT NULL,
            recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (employee_id, day)
        )
    """)
    for entry in entries:
        row = entry.candidate
        create_imported_absence(db, row.employee_number, entry.day, entry.code)
        db.execute("""
            INSERT INTO historical_absence_imports (
                migration_key, employee_id, day, fingerprint, target_code, location_code, source_code,
                duration, approval_status, source_category, source_file, source_sheet, source_cell, source_mark
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            row.migration_key, entry.employee_id, row.day, row.fingerprint, entry.code, row.location_code,
            row.source_code, row.duration, row.approval_status, row.source_category, row.source_file,
            row.source_sheet, row.source_cell, row.source_mark,
        ))


def verify_entries(db: sqlite3.Connection, entries: list[Entry]) -> Counter[tuple[str, int, str]]:
    expected = Counter((entry.candidate.location_code, entry.day.year, entry.code) for entry in entries)
    keys = [entry.candidate.migration_key for entry in entries]
    rows = db.execute("""
        SELECT h.location_code, substr(h.day, 1, 4), h.target_code, count(*)
        FROM historical_absence_imports h
        JOIN planning_employees e ON e.id = h.employee_id
        JOIN manual_absences a ON a.employee_number = e.employee_number AND a.day = h.day AND a.code = h.target_code
        JOIN manual_absence_history log ON log.employee_number = a.employee_number AND log.day = a.day
            AND log.revision = a.revision AND log.source = 'excel_import' AND log.new_code = a.code
        WHERE a.revision = 1 AND a.is_deleted = 0 AND h.migration_key IN (SELECT value FROM json_each(?))
        GROUP BY h.location_code, substr(h.day, 1, 4), h.target_code
    """, (json.dumps(keys),))
    actual = Counter({(location, int(year), code): count for location, year, code, count in rows})
    if actual != expected:
        raise ImportRejected("The inserted totals do not match the approved selection. The import was rolled back.")
    return actual


def load_selection(path: Path, source: Source, mappings: Mappings, database: Path) -> list[int]:
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ImportRejected("The selection file could not be read as JSON.") from None
    if not isinstance(document, dict) or any((
        document.get("source_sha256") != source.fingerprint, document.get("mappings") != asdict(mappings),
        document.get("database") != str(database),
    )):
        raise ImportRejected("The selection does not match the source file, mappings or database from the dry run.")
    lines = document.get("lines")
    if not isinstance(lines, list) or not lines or any(type(line) is not int or line < 2 for line in lines):
        raise ImportRejected("The selection must contain at least one valid CSV line number.")
    if len(set(lines)) != len(lines):
        raise ImportRejected("The selection contains duplicate line numbers.")
    return lines


def write_selection(path: Path, source: Source, mappings: Mappings, database: Path, plan: Plan) -> None:
    try:
        with path.open("x", encoding="utf-8") as output:
            json.dump({
                "source_sha256": source.fingerprint, "mappings": asdict(mappings), "database": str(database),
                "lines": sorted(plan.valid),
            }, output, indent=2)
            output.write("\n")
    except OSError:
        raise ImportRejected("The selection file could not be created. Choose a new file name.") from None


def backup_database(database: Path, backup_path: Path) -> None:
    try:
        backup_path.touch(exist_ok=False)
    except OSError:
        raise ImportRejected("The backup file could not be created. Choose a new file name.") from None
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(backup_path)) as backup:
            source.backup(backup)
            if backup.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ImportRejected("The database backup did not pass the integrity check.")


def report(plan: Plan) -> None:
    counts = Counter(plan.status.values())
    print(f"Candidates: {len(plan.status)}")
    print(f"Valid: {counts['valid']}; already imported: {counts['already_imported']}; "
          f"unmatched: {counts['unmatched_employee']}")
    for category in ("unsupported", "unconfirmed", "conflict", "invalid"):
        reasons = {status: count for status, count in sorted(counts.items()) if status.startswith(category + "_")}
        print(f"{category.capitalize()}: {sum(reasons.values())}")
        for reason, count in reasons.items():
            print(f"  {reason}: {count}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Review and import historical absence cells into the local planning database")
    parser.add_argument("--source", required=True, type=Path, metavar="ABSENCES_CSV")
    parser.add_argument("--database", required=True, type=Path, metavar="SQLITE_FILE")
    parser.add_argument("--wal-regular-as-f", action="store_true")
    parser.add_argument("--bon-vacation", choices=("F", "PF"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="validate without changing the database (default)")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--selection-out", type=Path, help="create a review file with eligible CSV line numbers")
    parser.add_argument("--selection", type=Path, help="selection reviewed and approved for apply")
    parser.add_argument("--backup", type=Path, help="new backup file to create immediately before apply")
    parser.add_argument("--confirm-approved", action="store_true", help="confirm approval of this selection and its mappings")
    args = parser.parse_args()
    if args.apply and (args.selection is None or args.backup is None or not args.confirm_approved or args.selection_out):
        parser.error("--apply requires --selection, --backup and --confirm-approved")

    try:
        database = args.database.resolve()
        source = read_source(args.source)
        mappings = Mappings(args.wal_regular_as_f, args.bon_vacation)
        selected = load_selection(args.selection, source, mappings, database) if args.apply else []
        totals: Counter[tuple[str, int, str]] = Counter()
        mode = "rw" if args.apply else "ro"
        with closing(sqlite3.connect(f"{database.as_uri()}?mode={mode}", uri=True)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
            if not has_master_directory(db):
                raise ImportRejected("Historical absences require the initialized master data database.")
            plan = build_plan(db, source, mappings)
            report(plan)
            if args.apply:
                if any(plan.status.get(line) not in {"valid", "already_imported"} for line in selected):
                    raise ImportRejected("At least one approved line is no longer eligible. No entries were written. Run a new dry run.")
                entries = [plan.valid[line] for line in selected if line in plan.valid]
                if entries:
                    backup_database(database, args.backup)
                    save_entries(db, entries)
                    totals = verify_entries(db, entries)
            elif args.selection_out:
                write_selection(args.selection_out, source, mappings, database, plan)

        if args.apply:
            print(f"Imported: {len(entries)}; previously imported in selection: {len(selected) - len(entries)}; "
                  f"outside selection: {len(plan.status) - len(selected)}")
            for (location, year, code), count in sorted(totals.items()):
                print(f"  {location} {year} {code}: {count}")
    except ImportRejected as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("The database operation failed. No changes from this transaction were committed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
