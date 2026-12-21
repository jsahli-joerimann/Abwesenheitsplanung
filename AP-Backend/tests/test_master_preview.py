import csv

from fastapi.testclient import TestClient

from app.auth_settings import AuthSettings
from app.main import create_app
from app.master_preview import DAY_FIELDS, EMPLOYEE_FIELDS, MARK_FIELDS


def write_csv(path, header, *rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def test_master_preview_preserves_raw_values_for_cross_location_local_profile_only(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    write_csv(source / "employees_master.csv", (*EMPLOYEE_FIELDS, "old_employee_number"),
              ("0007", "Test", "Person", "", "", "", "private-reference"))
    write_csv(source / "absences_candidates.csv", DAY_FIELDS,
              ("0007", "WAL", "2026-04-13", "M", "FULL_DAY", "NOT_SPECIFIED", "REVIEW"))
    write_csv(source / "master.csv", ("record_type", "classification", "employee_number", *MARK_FIELDS),
              ("SOURCE_MARK", "REVIEW_IDENTITY", "", "SAG", "2027-01-01", "F", "Fill", "Test Sheet", "A7"),
              ("SOURCE_MARK", "HOLIDAY", "", "SAG", "2027-01-01", "FT", "Mark", "Test Sheet", "C1"))

    settings = AuthSettings("development", "development", master_source_dir=source)
    app = create_app(tmp_path / "synthetic.sqlite3", settings)
    url = "/api/planning/master-preview"
    headers = {"Origin": settings.frontend_origin}
    with TestClient(app, base_url="http://localhost:8000", client=("127.0.0.1", 51000)) as client:
        assert client.get(url).status_code == 401
        assert client.post("/auth/development", headers=headers, json={"account": "demo-walenstadt"}).status_code == 204
        assert client.get("/auth/session").json()["master_view"] is False
        assert client.get(url).status_code == 403
        assert client.post("/auth/development", headers=headers, json={"account": "demo-all"}).status_code == 204
        assert client.get("/auth/session").json()["master_view"] is True
        response = client.get(url)
        assert response.headers["cache-control"] == "no-store"
        data = response.json()
        assert data["employees"][0]["employee_number"] == "0007"
        assert data["employees"][0]["department_code"] == ""
        assert "old_employee_number" not in data["employees"][0]
        assert data["days"][0]["absence_code"] == "M"
        assert data["days"][0]["approval_status"] == "NOT_SPECIFIED"
        assert [row["source_cell"] for row in data["unresolved"]] == ["A7"]
    with TestClient(app, base_url="http://localhost:8000", client=("192.0.2.1", 51000)) as client:
        assert client.get(url).status_code == 403
