import sqlite3
from uuid import NAMESPACE_URL, uuid5

from .planning_models import EmployeePlanning


CREATE_EMPLOYEES = """
    CREATE TABLE IF NOT EXISTS {table} (
        id TEXT PRIMARY KEY, employee_number TEXT NOT NULL UNIQUE,
        first_name TEXT NOT NULL, last_name TEXT NOT NULL,
        location_id TEXT NOT NULL REFERENCES planning_locations(id),
        department_id TEXT {department_required} REFERENCES planning_departments(id),
        company TEXT NOT NULL DEFAULT ''
        {location_constraint}
    )
"""


def stable_id(kind: str, key: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"syncer:demo:{kind}:{key}"))


def initialize_directory(connection: sqlite3.Connection, samples: list[EmployeePlanning]) -> None:
    connection.execute("CREATE TABLE IF NOT EXISTS planning_locations (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
    connection.execute("CREATE TABLE IF NOT EXISTS planning_departments (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
    connection.execute(CREATE_EMPLOYEES.format(table="planning_employees", department_required="NOT NULL", location_constraint=""))
    if "company" not in employee_columns(connection):
        connection.execute("ALTER TABLE planning_employees ADD COLUMN company TEXT NOT NULL DEFAULT ''")
    for person in samples:
        location = stable_id("location", person.location)
        department = stable_id("department", person.department)
        connection.execute("INSERT OR IGNORE INTO planning_locations VALUES (?, ?)", (location, person.location))
        connection.execute("INSERT OR IGNORE INTO planning_departments VALUES (?, ?)", (department, person.department))
        connection.execute(
            """INSERT OR IGNORE INTO planning_employees (id, employee_number, first_name, last_name, location_id, department_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (stable_id("employee", person.employee_number), person.employee_number, person.first_name,
             person.last_name, location, department),
        )


def has_master_directory(connection: sqlite3.Connection) -> bool:
    return connection.execute("""
        SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'master_data_imports'
    """).fetchone() is not None


def initialize_master_directory(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE planning_locations (
            id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL UNIQUE
        )
    """)
    connection.execute("""
        CREATE TABLE planning_departments (
            id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
            location_id TEXT NOT NULL REFERENCES planning_locations(id),
            UNIQUE (location_id, name), UNIQUE (id, location_id)
        )
    """)
    create_master_employees(connection, "planning_employees")
    connection.execute("""
        CREATE TABLE master_data_imports (
            id INTEGER PRIMARY KEY, actor TEXT NOT NULL, recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            locations_added INTEGER NOT NULL, departments_added INTEGER NOT NULL, employees_added INTEGER NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE master_data_import_items (
            import_id INTEGER NOT NULL REFERENCES master_data_imports(id),
            entity TEXT NOT NULL CHECK (entity IN ('location', 'department', 'employee')),
            entity_id TEXT NOT NULL, PRIMARY KEY (import_id, entity, entity_id)
        )
    """)


def employee_columns(connection: sqlite3.Connection) -> dict[str, tuple]:
    return {column[1]: column for column in connection.execute("PRAGMA table_info(planning_employees)")}


def create_master_employees(connection: sqlite3.Connection, table: str) -> None:
    connection.execute(CREATE_EMPLOYEES.format(
        table=table, department_required="",
        location_constraint=", FOREIGN KEY (department_id, location_id) REFERENCES planning_departments(id, location_id)",
    ))


def upgrade_master_employees(connection: sqlite3.Connection) -> None:
    columns = employee_columns(connection)
    if not columns["department_id"][3]:
        if "company" not in columns:
            connection.execute("ALTER TABLE planning_employees ADD COLUMN company TEXT NOT NULL DEFAULT ''")
        return
    # Keep the public table name for existing foreign keys in the import audit.
    create_master_employees(connection, "next_planning_employees")
    company = "company" if "company" in columns else "''"
    connection.execute(f"""
        INSERT INTO next_planning_employees (id, employee_number, first_name, last_name, location_id, department_id, company)
        SELECT id, employee_number, first_name, last_name, location_id, department_id, {company} FROM planning_employees
    """)
    connection.execute("DROP TABLE planning_employees")
    connection.execute("ALTER TABLE next_planning_employees RENAME TO planning_employees")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise sqlite3.IntegrityError("Employee schema upgrade would leave an invalid reference")


EMPLOYEE_DIRECTORY_SQL = """
    SELECT e.id AS employee_id, e.employee_number, e.first_name, e.last_name, e.location_id,
           COALESCE(e.department_id, '') AS department_id, e.company,
           l.name AS location, COALESCE(d.name, '') AS department
    FROM planning_employees AS e
    JOIN planning_locations AS l ON l.id = e.location_id
    LEFT JOIN planning_departments AS d ON d.id = e.department_id
"""
