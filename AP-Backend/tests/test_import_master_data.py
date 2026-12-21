import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import accounts
from app.auth_settings import AuthSettings
from app.entra import EntraProvider
from app.import_master_data import import_master_data, load_rows, main
from app.main import create_app


@pytest.fixture
def source(tmp_path: Path) -> Path:
    folder = tmp_path / "synthetic-csv"
    folder.mkdir()
    (folder / "locations.csv").write_text(
        "location_code,name\nTEST-A,Walenstadt\nTEST-B,Testort Nord\n", encoding="utf-8-sig",
    )
    (folder / "departments.csv").write_text(
        "department_code,location_code,name\nTEST-A-ADM,TEST-A,Administration\n"
        "TEST-B-ADM,TEST-B,Administration\nTEST-B-IT,TEST-B,Test-IT\n", encoding="utf-8-sig",
    )
    (folder / "employees.csv").write_text(
        "employee_number,first_name,last_name,location_code,department_code\n"
        "0007,Änne,Testperson,TEST-A,TEST-A-ADM\n1001,Änne,Testperson,TEST-B,TEST-B-ADM\n", encoding="utf-8-sig",
    )
    return folder


@pytest.fixture
def run_import(source, database_path, monkeypatch):
    def run(*args: str) -> int:
        monkeypatch.setattr(sys, "argv", ["import_master_data", "--source", str(source), "--database", str(database_path), *args])
        return main()

    return run


def append_csv(source: Path, filename: str, row: str) -> None:
    with (source / filename).open("a", encoding="utf-8") as file:
        file.write(row + "\n")


def test_dry_run_and_atomic_apply_are_repeatable(database_path, run_import, capsys) -> None:
    assert run_import("--dry-run") == 0
    preview = capsys.readouterr().out
    assert "employees: 2 would insert, 0 unchanged" in preview
    assert all(value not in preview for value in ("Änne", "Testperson", "0007", "1001"))
    assert not database_path.exists()

    assert run_import("--apply", "--hr-approved") == 0
    original = database_path.read_bytes()
    with closing(sqlite3.connect(database_path)) as db:
        people = db.execute("SELECT id, employee_number FROM planning_employees ORDER BY employee_number").fetchall()
        assert [number for _, number in people] == ["0007", "1001"]
        assert len({id_ for id_, _ in people}) == 2
        assert all(id_ != number for id_, number in people)
        assert db.execute("""
            SELECT actor, locations_added, departments_added, employees_added FROM master_data_imports
        """).fetchall() == [("master_data_cli", 2, 3, 2)]
        assert db.execute("SELECT count(*) FROM master_data_import_items").fetchone() == (7,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT 1 FROM sqlite_schema WHERE name IN ('app_users', 'manual_absences')").fetchall() == []

    capsys.readouterr()
    assert run_import() == 0
    assert "employees: 0 would insert, 2 unchanged" in capsys.readouterr().out
    assert run_import("--apply", "--hr-approved") == 0
    assert "employees: 0 inserted, 2 unchanged" in capsys.readouterr().out
    assert database_path.read_bytes() == original


@pytest.mark.parametrize(("filename", "row", "message"), [
    ("locations.csv", "TEST-A,Doppelter Standort", "duplicate location_code"),
    ("departments.csv", "TEST-A-ADM,TEST-A,Doppelte Abteilung", "duplicate department_code"),
    ("employees.csv", "0007,Anna,Testperson,TEST-A,TEST-A-ADM", "duplicate employee_number"),
    ("employees.csv", "0008,Anna,,TEST-A,TEST-A-ADM", "invalid or missing fields: last_name"),
    ("employees.csv", "0008,Anna,Testperson,TEST-A,INVALID", "department_code is missing"),
    ("employees.csv", "0008,Anna,Testperson,INVALID,TEST-A-ADM", "location_code is missing"),
    ("employees.csv", "0008,Anna,Testperson,TEST-A,TEST-B-ADM", "department belongs to a different location"),
    ("departments.csv", "TEST-C-ADM,TEST-C,Verwaltung", "location_code is missing"),
    ("locations.csv", "TEST-C,Testort Nord", "location name already belongs to another code"),
    ("departments.csv", "TEST-B-OTHER,TEST-B,Administration", "department name at this location already belongs to another code"),
])
def test_rejects_invalid_csv_without_identifying_values(
    filename, row, message, source, database_path, run_import, capsys,
) -> None:
    append_csv(source, filename, row)
    assert run_import("--dry-run") == 1
    output = capsys.readouterr().err
    assert f"{filename}:" in output and message in output
    assert row not in output
    assert not database_path.exists()


def test_apply_requires_hr_approval_flag(database_path, run_import) -> None:
    with pytest.raises(SystemExit) as rejected:
        run_import("--apply")
    assert rejected.value.code == 2
    assert not database_path.exists()


@pytest.mark.parametrize(("filename", "original", "changed", "message"), [
    ("locations.csv", "Testort Nord", "Neuer Name", "location code has a different name"),
    ("departments.csv", "Test-IT", "Anderes Team", "department code has different data"),
    ("employees.csv", "Änne", "Andere Person", "employee number has different data"),
])
def test_conflicts_block_new_rows_and_preserve_database(
    filename, original, changed, message, source, database_path, run_import, capsys,
) -> None:
    assert run_import("--apply", "--hr-approved") == 0
    snapshot = database_path.read_bytes()
    path = source / filename
    path.write_text(path.read_text(encoding="utf-8-sig").replace(original, changed), encoding="utf-8-sig")
    append_csv(source, "employees.csv", "0008,Anna,Testperson,TEST-A,TEST-A-ADM")

    assert run_import("--dry-run") == 1
    assert run_import("--apply", "--hr-approved") == 1
    output = capsys.readouterr().err
    assert message in output
    assert changed not in output
    assert database_path.read_bytes() == snapshot


def test_failure_during_audit_write_rolls_back_data_and_audit(source, database_path, run_import, capsys) -> None:
    assert run_import("--apply", "--hr-approved") == 0
    with closing(sqlite3.connect(database_path)) as db, db:
        db.execute("""
            CREATE TRIGGER fail_audit BEFORE INSERT ON master_data_import_items
            BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END
        """)
    snapshot = database_path.read_bytes()
    append_csv(source, "locations.csv", "TEST-C,Testort Ost")
    append_csv(source, "departments.csv", "TEST-C-ADM,TEST-C,Administration")
    append_csv(source, "employees.csv", "0008,Anna,Testperson,TEST-C,TEST-C-ADM")
    assert run_import("--apply", "--hr-approved") == 1
    assert "transaction could not be completed" in capsys.readouterr().err
    assert database_path.read_bytes() == snapshot


def test_concurrent_retries_add_each_row_once(source, database_path, run_import) -> None:
    assert run_import("--apply", "--hr-approved") == 0
    with closing(sqlite3.connect(database_path)) as db:
        existing_id = db.execute("SELECT id FROM planning_employees WHERE employee_number = '0007'").fetchone()
    append_csv(source, "employees.csv", "0008,Anna,Testperson,TEST-A,TEST-A-ADM")
    rows = load_rows(source)
    with ThreadPoolExecutor(max_workers=2) as workers:
        jobs = [workers.submit(import_master_data, rows, database_path, apply=True) for _ in range(2)]
        assert sorted(len(job.result().employees) for job in jobs) == [0, 1]

    with closing(sqlite3.connect(database_path)) as db:
        assert db.execute("SELECT id FROM planning_employees WHERE employee_number = '0007'").fetchone() == existing_id
        assert db.execute("SELECT count(*) FROM planning_employees").fetchone() == (3,)
        assert db.execute("SELECT employees_added FROM master_data_imports ORDER BY id").fetchall() == [(2,), (1,)]


def test_import_refuses_demo_database(client, database_path, run_import, capsys) -> None:
    assert client.get("/api/planning").status_code == 200
    snapshot = database_path.read_bytes()
    assert run_import("--dry-run") == 1
    assert run_import("--apply", "--hr-approved") == 1
    assert "Choose a separate target" in capsys.readouterr().err
    assert database_path.read_bytes() == snapshot


def test_only_explicitly_granted_local_profile_can_edit_imported_data(database_path, run_import, monkeypatch) -> None:
    assert run_import("--apply", "--hr-approved") == 0
    settings = AuthSettings("development", "development", planning_database_path=database_path)
    application = create_app(settings=settings)
    origin = settings.frontend_origin
    with TestClient(application, base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/planning").status_code == 401
        with closing(sqlite3.connect(database_path)) as db, db:
            assert db.execute("SELECT count(*) FROM app_scopes").fetchone() == (0,)
            db.execute("""
                INSERT INTO manual_absences (employee_number, day, code) VALUES ('0007', '2026-12-02', 'F')
            """)
        login = client.post("/auth/development", headers={"Origin": origin}, json={"account": "demo-all"})
        assert login.status_code == 204
        response = client.get("/api/planning")
        assert response.status_code == 200
        people = response.json()["employees"]
        assert [(person["employee_number"], person["editable"]) for person in people] == [("0007", False), ("1001", False)]
        assert people[0]["absences"] == {}
        assert people[0]["unavailable_days"] == ["2026-12-02"]
        assert client.get("/api/planning/history").json()["events"] == []
        csrf = client.get("/auth/session").json()["csrf_token"]
        denied = client.post(
            "/api/planning/employees/0007/absences/2026-12-03", json={"code": "F"},
            headers={"Origin": origin, "X-CSRF-Token": csrf},
        )
        assert denied.status_code == 403

        monkeypatch.setattr(AuthSettings, "from_env", lambda: settings)
        monkeypatch.setattr(sys, "argv", ["accounts", "grant-local-planning"])
        accounts.main()
        accounts.main()
        with closing(sqlite3.connect(database_path)) as db:
            assert db.execute("SELECT user_id, count(*) FROM app_scopes GROUP BY user_id").fetchall() == [("demo-all", 3)]

        people = client.get("/api/planning").json()["employees"]
        assert all(person["editable"] for person in people)
        assert people[0]["absences"] == {"2026-12-02": "F"}
        saved = client.post(
            "/api/planning/employees/0007/absences/2026-12-03", json={"code": "F"},
            headers={"Origin": origin, "X-CSRF-Token": csrf},
        )
        assert saved.status_code == 201
        assert client.get("/api/planning/history").json()["events"][0]["new_code"] == "F"

        assert client.post("/auth/development", headers={"Origin": origin}, json={"account": "demo-walenstadt"}).status_code == 204
        people = client.get("/api/planning").json()["employees"]
        assert all(not person["editable"] and person["absences"] == {} for person in people)
        assert client.get("/api/planning/history").json()["events"] == []

    with TestClient(application, base_url="http://localhost:8000", client=("192.0.2.1", 50000)) as client:
        assert client.get("/api/planning").status_code == 403


def test_local_planning_grant_requires_imported_database(monkeypatch, capsys) -> None:
    monkeypatch.setattr(AuthSettings, "from_env", lambda: AuthSettings("development", "development"))
    monkeypatch.setattr(sys, "argv", ["accounts", "grant-local-planning"])
    with pytest.raises(SystemExit) as rejected:
        accounts.main()
    assert rejected.value.code == 2
    assert "requires development authentication and an imported database" in capsys.readouterr().err


def test_imported_planning_uses_entra_and_scope_pairs(database_path, run_import, monkeypatch, capsys) -> None:
    assert run_import("--apply", "--hr-approved") == 0
    settings = AuthSettings(
        "production", "entra", "https://planner.test",
        tenant_id="11111111-1111-1111-1111-111111111111", client_id="22222222-2222-2222-2222-222222222222",
        client_secret="synthetic-secret", redirect_uri="https://planner.test/auth/callback",
        planning_database_path=database_path,
    )
    subject = "33333333-3333-3333-3333-333333333333"
    with pytest.raises(ValueError, match="Production requires Entra"):
        with TestClient(create_app(settings=replace(settings, provider="development"))):
            pass
    with pytest.raises(ValueError, match="configure the separate master data database"):
        with TestClient(create_app(database_path, replace(settings, planning_database_path=None))):
            pass

    monkeypatch.setattr("app.auth_settings.dotenv_values", lambda *args, **kwargs: {})
    for name, value in {
        "APP_ENV": settings.environment, "AUTH_PROVIDER": settings.provider, "APP_ORIGIN": settings.frontend_origin,
        "ENTRA_TENANT_ID": settings.tenant_id, "ENTRA_CLIENT_ID": settings.client_id,
        "ENTRA_CLIENT_SECRET": settings.client_secret, "ENTRA_REDIRECT_URI": settings.redirect_uri,
        "PLANNING_DATABASE_PATH": str(database_path),
    }.items():
        monkeypatch.setenv(name, value)
    provision = ["accounts", "provision", subject, "--name", "Testleitung", "--role", "supervisor", "--scope"]
    monkeypatch.setattr(sys, "argv", [*provision, "Walenstadt:Test-IT"])
    with pytest.raises(SystemExit) as rejected:
        accounts.main()
    assert rejected.value.code == 2
    assert "Unknown location or department" in capsys.readouterr().err
    monkeypatch.setattr(sys, "argv", [*provision, "Walenstadt:Administration"])
    accounts.main()

    monkeypatch.setattr(EntraProvider, "start", lambda self: {"auth_uri": "https://login.test", "state": "test-state"})
    monkeypatch.setattr(EntraProvider, "finish", lambda self, flow, response: (settings.tenant_id, subject))
    with TestClient(create_app(), base_url=settings.frontend_origin) as client:
        assert client.get("/api/planning").status_code == 401
        assert client.post("/auth/development", json={"account": "demo-all"}).status_code == 403
        assert client.get("/auth/login", follow_redirects=False).status_code == 303
        assert client.get("/auth/callback", params={"state": "test-state", "code": "synthetic"}, follow_redirects=False).status_code == 303
        response = client.get("/api/planning")
        assert response.status_code == 200
        employees = response.json()["employees"]
        assert [(person["employee_number"], person["editable"], person["absences"]) for person in employees] == [
            ("0007", True, {}), ("1001", False, {}),
        ]
        assert all(not person["unavailable_days"] for person in employees)
        assert client.get("/api/planning/capacity", params={
            "start_day": "2026-12-25", "end_day": "2026-12-25",
        }).json()["days"][0]["holiday_locations"] == []
