import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

from .auth_settings import AuthSettings
from .directory import EMPLOYEE_DIRECTORY_SQL, has_master_directory, initialize_directory, upgrade_master_employees
from .planning_models import (
    BASE_ABSENCE_REVISION,
    AbsenceCode,
    AbsenceHistoryEvent,
    AbsenceHistoryPage,
    AbsenceState,
    EmployeePlanning,
    ManualAbsence,
    PlanningResponse,
)
from .sample_planning import SAMPLE_PLANNING


DEMO_DATABASE_PATH = Path(__file__).resolve().parents[1] / ".data" / "planning.sqlite3"
CREATE_HISTORY_TABLE = """
    CREATE TABLE IF NOT EXISTS manual_absence_history (
        employee_number TEXT NOT NULL,
        day TEXT NOT NULL,
        revision INTEGER NOT NULL,
        previous_code TEXT,
        new_code TEXT,
        source TEXT NOT NULL DEFAULT 'local_demo',
        recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (employee_number, day, revision)
    )
"""


class StoredAbsence(ManualAbsence):
    is_deleted: bool


@dataclass(frozen=True)
class OccupiedDays:
    days: tuple[date, ...]


@dataclass(frozen=True)
class BatchChangeConflict:
    days: tuple[date, ...]


def _save_change(
    connection: sqlite3.Connection, entry: StoredAbsence, previous_code: AbsenceCode | None, actor_id: str,
) -> None:
    key = (entry.employee_number, entry.day.isoformat())
    connection.execute(
        """
        INSERT INTO manual_absences (employee_number, day, code, revision, is_deleted)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (employee_number, day) DO UPDATE
        SET code = excluded.code, revision = excluded.revision, is_deleted = excluded.is_deleted
        """,
        (*key, entry.code, entry.revision, entry.is_deleted),
    )
    _record_history(connection, entry, previous_code, actor_id)


def _record_history(
    connection: sqlite3.Connection, entry: StoredAbsence, previous_code: AbsenceCode | None,
    actor_id: str | None, *, source: str | None = None,
) -> None:
    if source is None:
        actor = connection.execute("""
            SELECT CASE WHEN tenant_id IS NULL THEN 'local_demo' ELSE 'manual' END FROM app_users WHERE id = ?
        """, (actor_id,)).fetchone()
        source = actor[0] if actor is not None else None
    connection.execute(
        """
        INSERT INTO manual_absence_history (employee_number, day, revision, previous_code, new_code, actor_id, source)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (entry.employee_number, entry.day.isoformat(), entry.revision, previous_code,
         None if entry.is_deleted else entry.code, actor_id, source),
    )


def create_imported_absence(
    connection: sqlite3.Connection, employee_number: str, day: date, code: AbsenceCode,
) -> None:
    entry = StoredAbsence(employee_number=employee_number, day=day, code=code, revision=1, is_deleted=False)
    connection.execute("""
        INSERT INTO manual_absences (employee_number, day, code, revision, is_deleted)
        VALUES (?, ?, ?, ?, ?)
    """, (entry.employee_number, entry.day.isoformat(), entry.code, entry.revision, entry.is_deleted))
    _record_history(connection, entry, None, None, source="excel_import")


def _get_current_absence(
    connection: sqlite3.Connection, employee: EmployeePlanning, day: date,
) -> tuple[AbsenceState | None, int]:
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        """
        SELECT employee_number, day, code, revision, is_deleted FROM manual_absences
        WHERE employee_number = ? AND day = ?
        """,
        (employee.employee_number, day.isoformat()),
    ).fetchone()
    if row is not None:
        entry = StoredAbsence.model_validate(dict(row))
        return (None if entry.is_deleted else entry), entry.revision

    original_code = employee.absences.get(day)
    if original_code is None:
        return None, BASE_ABSENCE_REVISION
    return AbsenceState(
        employee_number=employee.employee_number, day=day, code=original_code, revision=BASE_ABSENCE_REVISION
    ), BASE_ABSENCE_REVISION


class PlanningStore:
    def __init__(self, sample: PlanningResponse, database_path: Path, *, master_data: bool = False) -> None:
        self._sample = sample
        self._sample_employees = {} if master_data else {employee.employee_number: employee for employee in sample.employees}
        self._days = set(sample.days)
        self.database_path = database_path
        self.master_data = master_data

    @classmethod
    def from_settings(cls, settings: AuthSettings, demo_path: Path = DEMO_DATABASE_PATH) -> "PlanningStore":
        master_path = settings.planning_database_path
        return cls(SAMPLE_PLANNING, master_path or demo_path, master_data=master_path is not None)

    def initialize(self) -> None:
        if self.master_data:
            target = f"{self.database_path.resolve().as_uri()}?mode=rw"
        else:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            target = self.database_path
        with closing(sqlite3.connect(target, uri=self.master_data)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if self.master_data != has_master_directory(connection):
                raise ValueError("Import or configure the separate master data database before starting the application")
            if self.master_data:
                upgrade_master_employees(connection)
            else:
                initialize_directory(connection, self._sample.employees)
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS manual_absences (
                    employee_number TEXT NOT NULL,
                    day TEXT NOT NULL,
                    code TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
                    is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
                    PRIMARY KEY (employee_number, day)
                )
                """
            )
            columns = {column[1] for column in connection.execute("PRAGMA table_info(manual_absences)")}
            if "revision" not in columns:
                connection.execute(
                    "ALTER TABLE manual_absences ADD COLUMN revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1)"
                )
            if "is_deleted" not in columns:
                connection.execute(
                    "ALTER TABLE manual_absences ADD COLUMN is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1))"
                )
            self._initialize_history(connection)

    @staticmethod
    def _initialize_history(connection: sqlite3.Connection) -> None:
        connection.execute(CREATE_HISTORY_TABLE)
        columns = {column[1]: column for column in connection.execute("PRAGMA table_info(manual_absence_history)")}
        if columns["new_code"][3]:
            connection.execute("ALTER TABLE manual_absence_history RENAME TO previous_manual_absence_history")
            connection.execute(CREATE_HISTORY_TABLE)
            connection.execute(
                """
                INSERT INTO manual_absence_history (
                    employee_number, day, revision, previous_code, new_code, source, recorded_at
                )
                SELECT employee_number, day, revision, previous_code, new_code, source, recorded_at
                FROM previous_manual_absence_history
                """
            )
            connection.execute("DROP TABLE previous_manual_absence_history")
        if "actor_id" not in columns:
            connection.execute("ALTER TABLE manual_absence_history ADD COLUMN actor_id TEXT")

    def employees(self, employee_number: str | None = None) -> list[EmployeePlanning]:
        with closing(sqlite3.connect(self.database_path)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                EMPLOYEE_DIRECTORY_SQL + " WHERE (? IS NULL OR e.employee_number = ?) ORDER BY e.employee_number",
                (employee_number, employee_number),
            )
            result = []
            for row in rows:
                sample = self._sample_employees.get(row["employee_number"])
                result.append(EmployeePlanning.model_validate({**dict(row), "absences": sample.absences if sample else {}}))
            return result

    def employee(self, employee_number: str) -> EmployeePlanning | None:
        return next(iter(self.employees(employee_number)), None)

    def read(self, start_day: date | None = None, end_day: date | None = None) -> PlanningResponse:
        start = start_day or self._sample.calendar_start
        end = end_day or self._sample.calendar_end
        days = [day for day in self._sample.days if start <= day <= end]
        with closing(sqlite3.connect(self.database_path)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT employee_number, day, code, revision, is_deleted FROM manual_absences
                WHERE day BETWEEN ? AND ?
                """,
                (start.isoformat(), end.isoformat()),
            )
            manual_entries: dict[str, list[StoredAbsence]] = {}
            for row in rows:
                entry = StoredAbsence.model_validate(dict(row))
                manual_entries.setdefault(entry.employee_number, []).append(entry)
            site_absences: dict[str, dict[date, Literal["F", "FT"]]] = {}
            if connection.execute("SELECT 1 FROM sqlite_schema WHERE name = 'planning_site_absences' AND type = 'table'").fetchone():
                for location, day, code in connection.execute("""
                    SELECT l.name, a.day, a.code FROM planning_site_absences a
                    JOIN planning_locations l ON l.id = a.location_id WHERE a.day BETWEEN ? AND ?
                """, (start.isoformat(), end.isoformat())):
                    site_absences.setdefault(location, {})[date.fromisoformat(day)] = code

        employees = []
        for employee in self.employees():
            absences = {day: code for day, code in employee.absences.items() if start <= day <= end}
            revisions: dict[date, int] = {}
            for entry in manual_entries.get(employee.employee_number, []):
                if entry.is_deleted:
                    absences.pop(entry.day, None)
                    continue
                absences[entry.day] = entry.code
                revisions[entry.day] = entry.revision
            employees.append(
                employee.model_copy(update={
                    "absences": absences,
                    "manual_absence_revisions": revisions,
                })
            )
        return PlanningResponse(
            calendar_start=self._sample.calendar_start, calendar_end=self._sample.calendar_end,
            days=days, employees=employees, site_absences=site_absences,
        )

    def read_history(self, limit: int, before: int | None, employee_numbers: list[str]) -> AbsenceHistoryPage:
        with closing(sqlite3.connect(self.database_path)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT h.rowid, h.employee_number, h.day, h.revision, h.recorded_at, h.source,
                    h.previous_code, h.new_code, u.display_name AS actor_name,
                    CASE WHEN previous_code IS NULL THEN 'created'
                         WHEN new_code IS NULL THEN 'deleted'
                         ELSE 'changed' END AS action
                FROM manual_absence_history AS h LEFT JOIN app_users AS u ON u.id = h.actor_id
                WHERE h.source IN ('local_demo', 'manual', 'excel_import') AND (? IS NULL OR h.rowid < ?)
                    AND h.employee_number IN (SELECT value FROM json_each(?))
                ORDER BY h.rowid DESC
                LIMIT ?
                """,
                (before, before, json.dumps(employee_numbers), limit + 1),
            ).fetchall()

        events = []
        employees = {employee.employee_number: employee for employee in self.employees()}
        for row in rows[:limit]:
            event = dict(row)
            employee = employees.get(event["employee_number"])
            event["employee_name"] = f"{employee.first_name} {employee.last_name}" if employee else None
            event["recorded_at"] = datetime.fromisoformat(event["recorded_at"]).replace(tzinfo=timezone.utc)
            events.append(AbsenceHistoryEvent.model_validate(event))
        next_before = rows[limit - 1]["rowid"] if len(rows) > limit else None
        return AbsenceHistoryPage(events=events, next_before=next_before)

    def add_period(
        self, employee_number: str, start_day: date, end_day: date, code: AbsenceCode, actor_id: str,
    ) -> list[ManualAbsence] | OccupiedDays | Literal["not_found", "invalid_period"]:
        if end_day < start_day:
            return "invalid_period"
        employee = self.employee(employee_number)
        days = sorted(day for day in self._days if start_day <= day <= end_day)
        if employee is None or len(days) != (end_day - start_day).days + 1:
            return "not_found"

        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            current = [_get_current_absence(connection, employee, day) for day in days]
            occupied = tuple(day for day, (entry, _) in zip(days, current, strict=True) if entry is not None)
            if occupied:
                return OccupiedDays(occupied)

            entries: list[ManualAbsence] = []
            for day, (_, revision) in zip(days, current, strict=True):
                entry = StoredAbsence(
                    employee_number=employee_number, day=day, code=code, revision=revision + 1, is_deleted=False
                )
                _save_change(connection, entry, previous_code=None, actor_id=actor_id)
                entries.append(entry)
        return entries

    def change_batch(
        self, employee_number: str, expected_revisions: dict[date, int], code: AbsenceCode | None, actor_id: str,
        *, required_code: AbsenceCode | None = None,
    ) -> list[StoredAbsence] | BatchChangeConflict | Literal["not_found"]:
        employee = self.employee(employee_number)
        if employee is None or not expected_revisions.keys() <= self._days:
            return "not_found"

        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            conflicts: list[date] = []
            changes: list[tuple[StoredAbsence, AbsenceCode]] = []
            for day, expected_revision in sorted(expected_revisions.items()):
                current, revision = _get_current_absence(connection, employee, day)
                if (
                    current is None or revision != expected_revision
                    or (required_code is not None and current.code != required_code)
                ):
                    conflicts.append(day)
                    continue
                if current.code != code:
                    changed = StoredAbsence(
                        employee_number=employee_number, day=day, code=code or current.code,
                        revision=revision + 1, is_deleted=code is None,
                    )
                    changes.append((changed, current.code))

            if conflicts:
                return BatchChangeConflict(tuple(conflicts))
            for entry, previous in changes:
                _save_change(connection, entry, previous_code=previous, actor_id=actor_id)
        return [entry for entry, _ in changes]

    def change(
        self, employee_number: str, day: date, code: AbsenceCode | None, expected_revision: int, actor_id: str,
    ) -> AbsenceState | Literal["not_found", "stale"]:
        employee = self.employee(employee_number)
        if employee is None or day not in self._days:
            return "not_found"

        with closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            current, revision = _get_current_absence(connection, employee, day)
            if current is None:
                return "not_found"
            if revision != expected_revision:
                return "stale"
            if current.code == code:
                return current

            changed = StoredAbsence(
                employee_number=employee_number, day=day, code=code or current.code,
                revision=revision + 1, is_deleted=code is None,
            )
            _save_change(connection, changed, previous_code=current.code, actor_id=actor_id)
        return changed
