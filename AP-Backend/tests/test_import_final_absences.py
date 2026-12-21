import sqlite3
import sys
from contextlib import closing
from xml.etree.ElementTree import Element, SubElement, tostring
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app.auth_settings import AuthSettings
from app.import_final_absences import MAIN, RELATIONSHIPS, main
from app.import_master_data import import_master_data, load_employee_list
from app.main import create_app


def write_workbook(path):
    book = Element(MAIN + "workbook")
    sheets = SubElement(book, MAIN + "sheets")
    SubElement(sheets, MAIN + "sheet", {"name": "Absenzen final", RELATIONSHIPS + "id": "rId1"})
    SubElement(sheets, MAIN + "sheet", {"name": "Prüfprotokoll", RELATIONSHIPS + "id": "rId2"})
    relations = Element("Relationships")
    SubElement(relations, "Relationship", {"Id": "rId1", "Target": "worksheets/sheet1.xml"})
    SubElement(relations, "Relationship", {"Id": "rId2", "Target": "worksheets/sheet2.xml"})
    sheet = Element(MAIN + "worksheet")
    data = SubElement(sheet, MAIN + "sheetData")
    keys = ("Datum", "Neue Personalnummer", "Standort", "Status", "Tage", "Geltungsbereich", "Kalenderstandort",
            "Quelldatei", "Reiter", "Zelle", "Originaleintrag")
    entries = [
        ("2026-12-07", "0007", "Testort", "Halber Ferientag", "0.5", "Mitarbeiter", "Testort"),
        ("2026-12-08", "", "Testort", "Feiertag", "1", "Standort", "Testort"),
        ("2026-12-09", "", "Testort", "Genehmigte Ferien", "1", "Standort", "Testort"),
    ]
    entries = [keys, *(entry + ("sample.xlsx", "Kalender", "B7", "mark") for entry in entries)]
    for index, values in enumerate(entries, 1):
        row = SubElement(data, MAIN + "row", {"r": str(index)})
        for column, value in zip("ABCDEFGHIJK", values):
            cell = SubElement(row, MAIN + "c", {"r": f"{column}{index}", "t": "str"})
            SubElement(cell, MAIN + "v").text = value
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", tostring(book))
        archive.writestr("xl/_rels/workbook.xml.rels", tostring(relations))
        archive.writestr("xl/worksheets/sheet1.xml", tostring(sheet))
        archive.writestr("xl/worksheets/sheet2.xml", "this review sheet is deliberately invalid")


def test_final_workbook_keeps_site_scope_and_personal_half_days(tmp_path, monkeypatch):
    csv_file = tmp_path / "employees.csv"
    csv_file.write_text(
        "Neue Personalnummer;Nachname;Vorname;Firma;Abteilung;Standort\n0007;Test;Anna;Firma;Büro;Testort\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "planning.sqlite3"
    import_master_data(load_employee_list(csv_file), db_path, apply=True)
    settings = AuthSettings("development", "development", planning_database_path=db_path, local_planning_edit_all=True)
    book = tmp_path / "test.xlsx"
    backup = tmp_path / "backup.sqlite3"
    write_workbook(book)
    options = ["import_final_absences", "--workbook", str(book), "--database", str(db_path)]
    with TestClient(create_app(settings=settings), base_url="http://localhost:8000", client=("127.0.0.1", 50000)) as client:
        before = db_path.read_bytes()
        monkeypatch.setattr(sys, "argv", [*options, "--dry-run"])
        assert main() == 0 and db_path.read_bytes() == before
        monkeypatch.setattr(sys, "argv", [*options, "--apply", "--backup", str(backup)])
        assert main() == 0 and backup.exists()
        assert main() == 0
        assert client.post("/auth/development", headers={"Origin": settings.frontend_origin},
                           json={"account": "demo-all"}).status_code == 204
        plan = client.get("/api/planning").json()
        assert plan["employees"][0]["absences"] == {"2026-12-07": "HF"}
        assert plan["site_absences"] == {"Testort": {"2026-12-08": "FT", "2026-12-09": "F"}}
        history = client.get("/api/planning/history").json()["events"]
        assert len(history) == 1 and history[0]["source"] == "excel_import" and history[0]["new_code"] == "HF"
        report = client.get("/api/planning/capacity", params={"start_day": "2026-12-07", "end_day": "2026-12-09"}).json()
        assert [day["available_person_days"] for day in report["days"]] == [0.5, 0, 0]
        assert [day["scheduled_person_days"] for day in report["days"]] == [1, 0, 1]

    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("SELECT COUNT(*) FROM manual_absences").fetchone() == (0,)
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT COUNT(*) FROM planning_site_absences").fetchone() == (2,)
