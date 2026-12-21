from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.auth_settings import AuthSettings


DEV_SETTINGS = AuthSettings("development", "development")


@contextmanager
def authorized_client(
    database_path: Path, *, raise_server_exceptions: bool = True, account: str = "demo-all",
) -> Iterator[TestClient]:
    with TestClient(
        create_app(database_path, DEV_SETTINGS), base_url="http://localhost:8000",
        client=("127.0.0.1", 50000), raise_server_exceptions=raise_server_exceptions,
    ) as client:
        client.headers["Origin"] = DEV_SETTINGS.frontend_origin
        response = client.post("/auth/development", json={"account": account})
        assert response.status_code == 204
        client.headers["X-CSRF-Token"] = client.get("/auth/session").json()["csrf_token"]
        yield client


@pytest.fixture
def database_path(tmp_path: Path) -> Path:
    return tmp_path / "planning.sqlite3"


@pytest.fixture
def client(database_path: Path) -> Iterator[TestClient]:
    with authorized_client(database_path) as client:
        yield client
