from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from conftest import authorized_client


def absence_url(employee_number: str, day: str) -> str:
    return f"/api/planning/employees/{employee_number}/absences/{day}"


def get_entries(client: TestClient) -> dict[str, str]:
    employees = client.get("/api/planning").json()["employees"]
    return next(item["absences"] for item in employees if item["employee_number"] == "1001")


def test_create_absence_visible_on_next_read(client: TestClient) -> None:
    day = "2026-12-01"
    response = client.post(absence_url("1001", day), json={"code": "HF"})
    assert response.status_code == 201
    assert response.json() == {"employee_number": "1001", "day": day, "code": "HF", "revision": 1}
    assert get_entries(client)[day] == "HF"


def test_demo_entry_cannot_replace_sample_absence(client: TestClient) -> None:
    response = client.post(absence_url("1001", "2026-12-02"), json={"code": "PF"})
    assert response.status_code == 409
    assert get_entries(client)["2026-12-02"] == "F"


def test_entry_survives_app_restart(database_path: Path) -> None:
    day = "2026-12-01"
    url = absence_url("1001", day)

    with authorized_client(database_path) as before_restart:
        assert before_restart.post(url, json={"code": "HF"}).status_code == 201

    with authorized_client(database_path) as after_restart:
        assert get_entries(after_restart)[day] == "HF"
        assert after_restart.post(url, json={"code": "KS"}).status_code == 409
        assert get_entries(after_restart)[day] == "HF"


def test_concurrent_apps_cannot_overwrite_manual_entry(
    client: TestClient, database_path: Path
) -> None:
    url = absence_url("1001", "2026-12-01")
    barrier = Barrier(2, timeout=5)

    def submit_entry(target: TestClient, code: str):
        barrier.wait()
        return target.post(url, json={"code": code})

    with authorized_client(database_path) as second_client:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(submit_entry, client, "PF")
            second = executor.submit(submit_entry, second_client, "UA")
            responses = [first.result(), second.result()]

    assert sorted(response.status_code for response in responses) == [201, 409]
    created = next(response.json() for response in responses if response.status_code == 201)
    assert get_entries(client)["2026-12-01"] == created["code"]


@pytest.mark.parametrize(
    ("employee_number", "day", "code", "status"),
    [
        ("unknown", "2026-12-01", "F", 404),
        ("1001", "2028-01-01", "F", 404),
        ("1001", "2026-12-32", "F", 422),
        ("1001", "2026-12-01", "UNKNOWN", 422),
    ],
)
def test_invalid_targets_and_codes_are_rejected(
    client: TestClient, employee_number: str, day: str, code: str, status: int
) -> None:
    before = get_entries(client)
    response = client.post(absence_url(employee_number, day), json={"code": code})
    assert response.status_code == status
    assert get_entries(client) == before
