import argparse
import csv
import io
import json
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from .directory import employee_columns, has_master_directory, initialize_master_directory, upgrade_master_employees
from .planning_store import DEMO_DATABASE_PATH


class ImportRejected(ValueError):
    pass


@dataclass(frozen=True)
class CsvRow:
    line: int
    fields: tuple[str, ...]


@dataclass(frozen=True)
class DirectoryRows:
    locations: dict[str, CsvRow]
    departments: dict[str, CsvRow]
    employees: dict[str, CsvRow]


@dataclass
class ImportPlan:
    locations: list[tuple[str, ...]] = field(default_factory=list)
    departments: list[tuple[str, ...]] = field(default_factory=list)
    employees: list[tuple[str | None, ...]] = field(default_factory=list)


def read_csv(folder: Path, filename: str, columns: tuple[str, ...], errors: list[str]) -> dict[str, CsvRow]:
    rows: dict[str, CsvRow] = {}
    try:
        with (folder / filename).open(encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, strict=True)
            if tuple(next(reader, [])) != columns:
                errors.append(f"{filename}:1: expected header {','.join(columns)}")
                return rows

            for values in reader:
                line = reader.line_num
                if not values:
                    continue
                if len(values) != len(columns):
                    errors.append(f"{filename}:{line}: wrong number of columns")
                    continue
                key, *fields = (value.strip() for value in values)
                invalid = [
                    column for column, value in zip(columns, (key, *fields))
                    if not value or not value.isprintable()
                ]
                if invalid:
                    errors.append(f"{filename}:{line}: invalid or missing fields: {', '.join(invalid)}")
                elif filename == "employees.csv" and (key in {".", ".."} or "/" in key or "\\" in key):
                    errors.append(f"{filename}:{line}: employee number cannot be used in a planning URL")
                elif key in rows:
                    errors.append(f"{filename}:{line}: duplicate {columns[0]} (first at line {rows[key].line})")
                else:
                    rows[key] = CsvRow(line, tuple(fields))
    except (OSError, UnicodeError):
        errors.append(f"{filename}: file cannot be read as UTF-8")
    except csv.Error:
        errors.append(f"{filename}:{reader.line_num}: invalid CSV syntax")
    return rows


def load_rows(folder: Path) -> DirectoryRows:
    errors: list[str] = []
    locations = read_csv(folder, "locations.csv", ("location_code", "name"), errors)
    departments = read_csv(folder, "departments.csv", ("department_code", "location_code", "name"), errors)
    employees = read_csv(
        folder, "employees.csv", ("employee_number", "first_name", "last_name", "location_code", "department_code"), errors,
    )
    if not employees and not errors:
        errors.append("employees.csv: at least one employee is required")
    if errors:
        raise ImportRejected("\n".join(errors))

    for row in departments.values():
        if row.fields[0] not in locations:
            errors.append(f"departments.csv:{row.line}: location_code is missing from locations.csv")
    for row in employees.values():
        _, _, location, department = row.fields
        if location not in locations:
            errors.append(f"employees.csv:{row.line}: location_code is missing from locations.csv")
        if department not in departments:
            errors.append(f"employees.csv:{row.line}: department_code is missing from departments.csv")
        elif departments[department].fields[0] != location:
            errors.append(f"employees.csv:{row.line}: department belongs to a different location")
    if errors:
        raise ImportRejected("\n".join(errors))
    employees = {number: CsvRow(row.line, (*row.fields, "")) for number, row in employees.items()}
    return DirectoryRows(locations, departments, employees)


def load_employee_list(path: Path) -> DirectoryRows:
    locations: dict[str, CsvRow] = {}
    departments: dict[str, CsvRow] = {}
    employees: dict[str, CsvRow] = {}
    errors: list[str] = []
    content = path.read_bytes()
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeError:
        decoded = content.decode("cp1252")
    reader = csv.reader(io.StringIO(decoded, newline=""), delimiter=";", strict=True)
    columns = ("Neue Personalnummer", "Nachname", "Vorname", "Firma", "Abteilung", "Standort")
    if tuple(next(reader, [])) != columns:
        raise ImportRejected("Employee list: unexpected header or delimiter")
    for row in reader:
        if not row:
            continue
        line = reader.line_num
        if len(row) != len(columns):
            errors.append(f"Employee list:{line}: wrong number of columns")
            continue
        number, last, first, company, department, location = (value.strip() for value in row)
        if not all((number, last, first, company, location)) or any(value and not value.isprintable() for value in row):
            errors.append(f"Employee list:{line}: invalid or missing fields")
            continue
        if number in employees or number in {".", ".."} or "/" in number or "\\" in number:
            errors.append(f"Employee list:{line}: duplicate or invalid employee number")
            continue
        locations.setdefault(location, CsvRow(line, (location,)))
        department_code = ""
        if department:
            department_code = json.dumps((location, department), ensure_ascii=False, separators=(",", ":"))
            departments.setdefault(department_code, CsvRow(line, (location, department)))
        employees[number] = CsvRow(line, (first, last, location, department_code, company))
    if errors:
        raise ImportRejected("\n".join(errors))
    if not employees:
        raise ImportRejected("Employee list: at least one employee is required")
    return DirectoryRows(locations, departments, employees)


def build_plan(rows: DirectoryRows, db: sqlite3.Connection | None) -> ImportPlan:
    existing_locations = {} if db is None else {
        code: (id_, name) for code, id_, name in db.execute("SELECT code, id, name FROM planning_locations")
    }
    existing_departments = {} if db is None else {
        code: (id_, location_id, name) for code, id_, location_id, name in db.execute(
            "SELECT code, id, location_id, name FROM planning_departments"
        )
    }
    existing_employees = {}
    if db is not None:
        company_column = "company" if "company" in employee_columns(db) else "''"
        existing_employees = {number: (first, last, location_id, department_id, company)
                              for number, first, last, location_id, department_id, company in db.execute(f"""
            SELECT employee_number, first_name, last_name, location_id, department_id, {company_column} FROM planning_employees
        """)}
    location_names = {name for _, name in existing_locations.values()}
    department_names = {(location_id, name) for _, location_id, name in existing_departments.values()}
    location_ids: dict[str, str] = {}
    department_ids: dict[str, str] = {}
    errors: list[str] = []
    plan = ImportPlan()

    for code, row in rows.locations.items():
        name, = row.fields
        existing = existing_locations.get(code)
        if existing:
            location_ids[code], stored_name = existing
            if name != stored_name:
                errors.append(f"locations.csv:{row.line}: location code has a different name in the database")
            continue
        if name in location_names:
            errors.append(f"locations.csv:{row.line}: location name already belongs to another code")
        location_names.add(name)
        location_ids[code] = str(uuid4())
        plan.locations.append((location_ids[code], code, name))

    for code, row in rows.departments.items():
        location, name = row.fields
        location_id = location_ids[location]
        existing = existing_departments.get(code)
        if existing:
            department_ids[code], stored_location, stored_name = existing
            if (location_id, name) != (stored_location, stored_name):
                errors.append(f"departments.csv:{row.line}: department code has different data in the database")
            continue
        name_at_location = (location_id, name)
        if name_at_location in department_names:
            errors.append(f"departments.csv:{row.line}: department name at this location already belongs to another code")
        department_names.add(name_at_location)
        department_ids[code] = str(uuid4())
        plan.departments.append((department_ids[code], code, location_id, name))

    for number, row in rows.employees.items():
        first, last, location, department, company = row.fields
        values = (first, last, location_ids[location], department_ids[department] if department else None, company)
        existing = existing_employees.get(number)
        if existing is None:
            plan.employees.append((str(uuid4()), number, *values))
        elif existing != values:
            errors.append(f"employees.csv:{row.line}: employee number has different data in the database")

    if errors:
        raise ImportRejected("\n".join(errors))
    return plan



def write_plan(db: sqlite3.Connection, plan: ImportPlan) -> None:
    if not (plan.locations or plan.departments or plan.employees):
        return
    db.executemany("INSERT INTO planning_locations (id, code, name) VALUES (?, ?, ?)", plan.locations)
    db.executemany("""
        INSERT INTO planning_departments (id, code, location_id, name) VALUES (?, ?, ?, ?)
    """, plan.departments)
    db.executemany("""
        INSERT INTO planning_employees (id, employee_number, first_name, last_name, location_id, department_id, company)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, plan.employees)
    audit = db.execute("""
        INSERT INTO master_data_imports (actor, locations_added, departments_added, employees_added)
        VALUES ('master_data_cli', ?, ?, ?)
    """, (len(plan.locations), len(plan.departments), len(plan.employees)))
    db.executemany("""
        INSERT INTO master_data_import_items (import_id, entity, entity_id) VALUES (?, ?, ?)
    """, (
        (audit.lastrowid, entity, record[0])
        for entity, records in (("location", plan.locations), ("department", plan.departments), ("employee", plan.employees))
        for record in records
    ))


def import_master_data(rows: DirectoryRows, database: Path, *, apply: bool) -> ImportPlan:
    database = database.resolve()
    if database == DEMO_DATABASE_PATH.resolve():
        raise ImportRejected("Choose a separate database for the master data import.")
    if not apply:
        try:
            database.stat()
        except FileNotFoundError:
            return build_plan(rows, None)

    mode = "rwc" if apply else "ro"
    with closing(sqlite3.connect(f"{database.as_uri()}?mode={mode}", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        has_directory = has_master_directory(db)
        if not has_directory and db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
            raise ImportRejected("The database is populated but has no master data schema. Choose a separate target.")
        plan = build_plan(rows, db if has_directory else None)
        if apply:
            if not has_directory:
                initialize_master_directory(db)
            else:
                upgrade_master_employees(db)
            write_plan(db, plan)
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ImportRejected("The import would leave an invalid database reference.")
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate or import an approved master data CSV set into SQLite")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--source", type=Path, metavar="DIRECTORY")
    source.add_argument("--employee-list", type=Path, metavar="CSV")
    parser.add_argument("--database", required=True, type=Path, metavar="FILE")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="validate without writing (default)")
    mode.add_argument("--apply", action="store_true", help="apply the whole import in one transaction")
    parser.add_argument("--hr-approved", action="store_true", help="confirm HR approval of the supplied candidates")
    args = parser.parse_args()
    if args.apply and not args.hr_approved:
        parser.error("--apply requires --hr-approved")

    try:
        rows = load_employee_list(args.employee_list) if args.employee_list else load_rows(args.source)
        plan = import_master_data(rows, args.database, apply=args.apply)
    except ImportRejected as error:
        print(error, file=sys.stderr)
        return 1
    except (UnicodeError, csv.Error):
        print("The employee list is not a valid UTF-8 or Windows-1252 CSV.", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("The database could not be opened or the transaction could not be completed.", file=sys.stderr)
        return 1

    added = "inserted" if args.apply else "would insert"
    for kind, records, incoming in (
        ("locations", plan.locations, rows.locations),
        ("departments", plan.departments, rows.departments),
        ("employees", plan.employees, rows.employees),
    ):
        new_count = len(records)
        unchanged = len(incoming) - new_count
        print(f"{kind}: {new_count} {added}, {unchanged} unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
