import sqlite3
from contextlib import closing
from dataclasses import replace

from fastapi.testclient import TestClient

from app.auth_settings import AuthSettings
from app.directory import initialize_master_directory
from app.import_master_data import import_master_data, load_employee_list
from app.main import create_app


def test_open_local_planning_allows_edits_without_a_department(tmp_path):
    source = tmp_path / "employees.CSV"
    source.write_text(
        "Neue Personalnummer;Nachname;Vorname;Firma;Abteilung;Standort\n"
        "0007;Test;Anna;Test AG;;Nord\n"
        "0008;Muster;Luca;Test AG;Büro;Süd\n",
        encoding="utf-8",
    )
    target = tmp_path / "master.sqlite3"
    import_master_data(load_employee_list(source), target, apply=True)
    settings = AuthSettings("development", "development", planning_database_path=target, local_planning_edit_all=True)
    headers = {"Origin": settings.frontend_origin}
    absence = "/api/planning/employees/0007/absences/2026-12-08"
    local = {"base_url": "http://localhost:8000", "client": ("127.0.0.1", 50000)}

    with TestClient(create_app(settings=settings), **local) as client:
        assert client.post("/auth/development", headers=headers, json={"account": "demo-all"}).status_code == 204
        assert all(person["editable"] for person in client.get("/api/planning").json()["employees"])
        csrf = client.get("/auth/session").json()["csrf_token"]
        write_headers = {**headers, "X-CSRF-Token": csrf}
        assert client.post(absence, headers=write_headers, json={"code": "PF"}).status_code == 201
        changed = client.patch(absence, headers=write_headers, json={"code": "F", "expected_revision": 1})
        assert changed.status_code == 200 and changed.json()["revision"] == 2
        assert client.get("/api/planning/history").json()["events"][0]["new_code"] == "F"

        assert client.post("/auth/development", headers=headers, json={"account": "demo-walenstadt"}).status_code == 204
        assert all(not person["editable"] for person in client.get("/api/planning").json()["employees"])

    restricted = replace(settings, local_planning_edit_all=False)
    with TestClient(create_app(settings=restricted), **local) as client:
        assert client.post("/auth/development", headers=headers, json={"account": "demo-all"}).status_code == 204
        assert all(not person["editable"] for person in client.get("/api/planning").json()["employees"])


def test_employee_list_preserves_company_empty_department_and_employee_number(tmp_path):
    source = tmp_path / "employees.CSV"
    source.write_text(
        "Neue Personalnummer;Nachname;Vorname;Firma;Abteilung;Standort\n"
        "0007;Müller;Anna;Test AG;;Nord\n"
        "0008;Muster;Luca;Test AG;Büro;Nord\n"
        "0009;Beispiel;Nora;Muster AG;Montage;Nord\n",
        encoding="cp1252",
    )
    target = tmp_path / "master.sqlite3"
    rows = load_employee_list(source)
    assert len(import_master_data(rows, target, apply=False).employees) == 3
    assert not target.exists()
    assert len(import_master_data(rows, target, apply=True).employees) == 3
    assert not import_master_data(rows, target, apply=True).employees

    settings = AuthSettings("development", "development", planning_database_path=target)
    with TestClient(create_app(settings=settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        assert client.post("/auth/development", headers={"Origin": settings.frontend_origin},
                           json={"account": "demo-all"}).status_code == 204
        employees = client.get("/api/planning").json()["employees"]
        assert [(person["employee_number"], person["company"], person["department"]) for person in employees] == [
            ("0007", "Test AG", ""), ("0008", "Test AG", "Büro"), ("0009", "Muster AG", "Montage"),
        ]
        assert employees[0]["last_name"] == "Müller"
        for filters, expected in (({"company": "Test AG"}, 2), ({"company": "Test AG", "department": "Büro"}, 1)):
            report = client.get("/api/planning/capacity", params=filters).json()
            assert report["selected_people"] == expected
            assert report["departments"] == ["Büro", "Montage"]
            assert {entry["company"] for entry in report["organizations"]} == {"Test AG", "Muster AG"}


def test_old_directory_upgrade_keeps_employee_ids_and_foreign_keys(tmp_path):
    target = tmp_path / "master.sqlite3"
    with closing(sqlite3.connect(target)) as db, db:
        initialize_master_directory(db)
        db.execute("DROP TABLE planning_employees")
        db.execute("""
            CREATE TABLE planning_employees (
                id TEXT PRIMARY KEY, employee_number TEXT NOT NULL UNIQUE, first_name TEXT NOT NULL, last_name TEXT NOT NULL,
                location_id TEXT NOT NULL REFERENCES planning_locations(id),
                department_id TEXT NOT NULL REFERENCES planning_departments(id)
            )
        """)
        db.execute("INSERT INTO planning_locations VALUES ('site-id', 'TEST', 'Testort')")
        db.execute("INSERT INTO planning_departments VALUES ('department-id', 'TEST-ADM', 'Büro', 'site-id')")
        db.execute("INSERT INTO planning_employees VALUES ('person-id', '0007', 'Anna', 'Test', 'site-id', 'department-id')")
        db.execute("CREATE TABLE historical_absence_imports (employee_id TEXT REFERENCES planning_employees(id))")
        db.execute("INSERT INTO historical_absence_imports VALUES ('person-id')")

    settings = AuthSettings("development", "development", planning_database_path=target)
    with TestClient(create_app(settings=settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)):
        with closing(sqlite3.connect(target)) as db:
            assert db.execute("SELECT id, company FROM planning_employees").fetchone() == ("person-id", "")
            assert db.execute("SELECT employee_id FROM historical_absence_imports").fetchone() == ("person-id",)
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert {col[1]: col[3] for col in db.execute("PRAGMA table_info(planning_employees)")}["department_id"] == 0
