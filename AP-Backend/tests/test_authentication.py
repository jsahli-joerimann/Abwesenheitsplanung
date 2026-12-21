import base64
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import jwt
import msal
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.auth_settings import AuthSettings
from app.directory import stable_id
from app.entra import EntraProvider
from app.main import create_app
from conftest import DEV_SETTINGS, authorized_client


TENANT = "11111111-1111-4111-8111-111111111111"
CLIENT_ID = "22222222-2222-4222-8222-222222222222"
SUBJECT = "33333333-3333-4333-8333-333333333333"
PRODUCTION = AuthSettings(
    "production", "entra", "https://planner.test", TENANT, CLIENT_ID, "synthetic-test-credential",
    "https://planner.test/auth/callback",
)


def anonymous(database: Path, settings: AuthSettings = DEV_SETTINGS) -> TestClient:
    return TestClient(
        create_app(database, settings),
        base_url="https://planner.test" if settings.secure_cookie else "http://localhost:8000",
        client=("127.0.0.1", 50000), follow_redirects=False,
    )


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/planning"),
    ("GET", "/api/planning/capacity"),
    ("GET", "/api/planning/history"),
    ("POST", "/api/planning/employees/1001/absences/2026-12-01"),
    ("POST", "/api/planning/employees/1001/absence-periods"),
    ("POST", "/api/planning/employees/1001/vacation-approvals"),
    ("PATCH", "/api/planning/employees/1001/absence-periods"),
    ("PATCH", "/api/planning/employees/1001/absences/2026-12-01"),
    ("DELETE", "/api/planning/employees/1001/absences/2026-12-01"),
])
def test_planning_endpoints_require_an_authenticated_session(database_path: Path, method: str, path: str) -> None:
    with anonymous(database_path) as client:
        response = client.request(method, path)
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("settings", [
    AuthSettings("", "development"),
    AuthSettings("production", "development"),
    AuthSettings("production", "entra", "https://planner.test"),
    AuthSettings("development", "development", "http://example.test"),
])
def test_invalid_configuration_fails_before_opening_database(database_path: Path, settings: AuthSettings) -> None:
    with pytest.raises(ValueError), anonymous(database_path, settings):
        pass
    assert not database_path.exists()


def test_demo_login_only_on_loopback_with_expected_origin(database_path: Path) -> None:
    with anonymous(database_path) as client:
        path = "/auth/development"
        payload = {"account": "demo-all"}
        assert client.post(path, json=payload).status_code == 403
        assert client.post(path, json=payload, headers={"Origin": "http://evil.test"}).status_code == 403
        response = client.post(path, json=payload, headers={"Origin": DEV_SETTINGS.frontend_origin})
        assert response.status_code == 204
        assert "HttpOnly" in response.headers["set-cookie"]
        assert "SameSite=lax" in response.headers["set-cookie"]
    remote = TestClient(create_app(database_path, DEV_SETTINGS), base_url="http://localhost:8000",
                        client=("192.0.2.5", 50000))
    with remote:
        assert remote.get("/auth/config").status_code == 403


def test_entra_development_callback_on_frontend_origin(database_path: Path, monkeypatch) -> None:
    settings = replace(PRODUCTION, environment="development", frontend_origin="http://localhost:5174",
                       redirect_uri="http://localhost:5174/auth/callback")
    with authorized_client(database_path) as demo:
        demo_cookie = demo.cookies.get("syncer_session")

    monkeypatch.setattr(EntraProvider, "start", lambda self: {
        "auth_uri": f"{self.authority}/oauth2/v2.0/authorize?state=local-state", "state": "local-state",
    })
    monkeypatch.setattr(EntraProvider, "finish", lambda self, flow, response: (TENANT, SUBJECT))
    with TestClient(create_app(database_path, settings), base_url=settings.frontend_origin,
                    client=("127.0.0.1", 50000), follow_redirects=False) as client:
        client.cookies.set("syncer_session", demo_cookie)
        assert client.get("/auth/config").json() == {"provider": "entra", "profiles": []}
        assert client.get("/auth/session").status_code == 401
        assert client.post("/auth/development", json={"account": "demo-all"}).status_code == 403
        assert client.get("/auth/login").status_code == 303
        unassigned = client.get("/auth/callback", params={"state": "local-state", "code": "synthetic"})
        assert unassigned.headers["location"] == settings.frontend_origin + "/#konto-nicht-freigeschaltet"
        assert client.get("/auth/session").status_code == 401
        with closing(sqlite3.connect(database_path)) as db, db:
            db.execute("INSERT INTO app_users VALUES ('entra-dev', 'Test Entra DEV', 'supervisor', 1, ?, ?)",
                       (TENANT, SUBJECT))
        assert client.get("/auth/login").status_code == 303
        callback = client.get("/auth/callback", params={"state": "local-state", "code": "synthetic"})
        assert callback.headers["location"] == settings.frontend_origin + "/"
        assert client.get("/auth/session").json()["user"]["id"] == "entra-dev"


@pytest.mark.parametrize("callback", ["http://localhost:5175/auth/callback", "http://localhost:5174/other", "https://example.test/auth/callback"])
def test_entra_dev_rejects_unserved_callback(callback: str) -> None:
    settings = replace(PRODUCTION, environment="development", frontend_origin="http://localhost:5174", redirect_uri=callback)
    with pytest.raises(ValueError, match="does not match the application callback"):
        settings.validate()


@pytest.mark.parametrize(("local_dev", "client_host", "configured_account", "edit_all", "editable"), [
    (True, "127.0.0.1", "entra-lead", True, True),
    (True, "127.0.0.1", "other-account", True, False),
    (True, "127.0.0.1", "entra-lead", False, False),
    (True, "192.0.2.5", "entra-lead", True, False),
    (False, "127.0.0.1", "entra-lead", True, False),
])
def test_entra_edit_all_applies_only_to_the_configured_local_account(
    database_path: Path, local_dev: bool, client_host: str, configured_account: str, edit_all: bool, editable: bool,
) -> None:
    settings = replace(PRODUCTION, local_planning_edit_all=edit_all, local_entra_planning_account_id=configured_account)
    if local_dev:
        settings = replace(settings, environment="development", frontend_origin="http://localhost:5175",
                           redirect_uri="http://localhost:5175/auth/callback")
    app = create_app(database_path, settings)
    with TestClient(app, base_url=settings.frontend_origin, client=(client_host, 50000)) as client:
        with closing(sqlite3.connect(database_path)) as db, db:
            db.execute("INSERT INTO app_users VALUES ('entra-lead', 'Test Entra lead', 'supervisor', 1, ?, ?)",
                       (TENANT, SUBJECT))
        auth = app.state.auth
        token = auth.store.create_session(duration=60, tenant_id=TENANT, object_id=SUBJECT)
        assert token
        client.cookies.set(auth.cookie_name("syncer_session"), token)
        response = client.get("/api/planning")
        assert response.status_code == 200
        assert {employee["editable"] for employee in response.json()["employees"]} == {editable}


def test_csrf_logout_and_server_side_expiry(database_path: Path) -> None:
    path = "/api/planning/employees/1001/absences/2026-12-01"
    with authorized_client(database_path) as client:
        cookie = client.cookies.get("syncer_session")
        assert client.post(path, json={"code": "HF"}, headers={"X-CSRF-Token": ""}).status_code == 403
        assert client.post(path, json={"code": "HF"}, headers={"Origin": "http://evil.test"}).status_code == 403
        assert client.post("/auth/logout", headers={"X-CSRF-Token": ""}).status_code == 403
        assert client.post("/auth/logout").status_code == 204
        client.cookies.set("syncer_session", cookie)
        assert client.get("/api/planning").status_code == 401

    with authorized_client(database_path) as client:
        with closing(sqlite3.connect(database_path)) as db, db:
            db.execute("UPDATE app_sessions SET expiry = ?", (int(time.time()) - 1,))
        assert client.get("/api/planning").status_code == 401


@pytest.mark.parametrize("account", ["demo-hr", "demo-admin"])
def test_unconfirmed_roles_have_no_planning_access(database_path: Path, account: str) -> None:
    with authorized_client(database_path, account=account) as client:
        assert client.get("/auth/session").status_code == 200
        for path in ("/api/planning", "/api/planning/capacity", "/api/planning/history"):
            assert client.get(path).status_code == 403


def test_scope_redacts_reasons_and_history_and_denies_writes(database_path: Path) -> None:
    with authorized_client(database_path, account="demo-sargans") as sargans:
        assert sargans.post("/api/planning/employees/1007/absences/2026-12-02", json={"code": "UK"}).status_code == 201
    with authorized_client(database_path, account="demo-walenstadt") as client:
        people = {employee["employee_number"]: employee for employee in client.get("/api/planning").json()["employees"]}
        assert people["1001"]["editable"]
        assert not people["1007"]["editable"]
        assert people["1007"]["absences"] == people["1007"]["manual_absence_revisions"] == {}
        assert "2026-12-02" in people["1007"]["unavailable_days"]
        assert people["1007"]["employee_id"] == stable_id("employee", "1007")
        assert client.post("/api/planning/employees/1007/absences/2026-12-02", json={"code": "F"}).status_code == 403
        assert client.patch("/api/planning/employees/1007/absence-periods", json={
            "days": [{"day": "2026-12-02", "expected_revision": 1}], "code": None,
        }).status_code == 403
        capacity = client.get("/api/planning/capacity", params={
            "location": "Sargans", "start_day": "2026-12-09", "end_day": "2026-12-09",
        }).json()["days"][0]
        assert capacity["available_people"] < capacity["scheduled_person_days"]
        assert capacity["provisional_days"] == capacity["approved_vacation_days"] == 0
        assert client.post("/api/planning/employees/1001/absences/2026-12-01", json={"code": "HF"}).status_code == 201
        history = client.get("/api/planning/history").json()["events"]
        assert len(history) == 1
        assert history[0]["employee_number"] == "1001"
        assert history[0]["actor_name"] == "Demo · Leitung Walenstadt"


def test_responsibilities_use_exact_location_department_pairs(database_path: Path) -> None:
    with authorized_client(database_path, account="demo-walenstadt") as client:
        with closing(sqlite3.connect(database_path)) as db, db:
            db.execute("DELETE FROM app_scopes WHERE user_id = 'demo-walenstadt'")
            for location, department in (("Walenstadt", "Produktion"), ("Sargans", "Logistik")):
                db.execute("INSERT INTO app_scopes VALUES (?, ?, ?)", (
                    "demo-walenstadt", stable_id("location", location), stable_id("department", department),
                ))
        flags = {person["employee_number"]: person["editable"] for person in client.get("/api/planning").json()["employees"]}
        assert flags["1001"] and flags["1009"]
        assert not flags["1004"] and not flags["1007"]


def test_msal_exchanges_the_code_with_pkce_and_validates_nonce(monkeypatch) -> None:
    provider = EntraProvider(PRODUCTION)
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    key["kid"] = "flow-key"
    monkeypatch.setattr(provider.keys, "fetch_data", lambda: {"keys": [key]})
    now = int(time.time())
    issuer = provider.authority + "/v2.0"
    claims = {
        "iss": issuer, "aud": CLIENT_ID, "tid": TENANT, "oid": SUBJECT, "sub": "synthetic-subject",
        "exp": now + 90, "iat": now - 1, "nbf": now - 1,
    }
    sent = []

    def response(body: dict):
        return SimpleNamespace(status_code=200, text=json.dumps(body), headers={}, json=lambda: body)

    def get(url, **kwargs):
        assert url == f"{issuer}/.well-known/openid-configuration"
        return response({
            "issuer": issuer, "authorization_endpoint": provider.authority + "/oauth2/v2.0/authorize",
            "token_endpoint": provider.authority + "/oauth2/v2.0/token",
        })

    def post(url, data, **kwargs):
        assert url == provider.authority + "/oauth2/v2.0/token"
        sent.append(data)
        return response({
            "id_token": jwt.encode(claims, private, algorithm="RS256", headers={"kid": "flow-key"}),
            "access_token": "synthetic-access-token", "expires_in": 60,
            "token_type": "Bearer", "scope": "openid profile",
        })

    factory = msal.ConfidentialClientApplication
    monkeypatch.setattr(msal, "ConfidentialClientApplication", lambda *args, **kwargs: factory(
        *args, **kwargs, http_client=SimpleNamespace(get=get, post=post), instance_discovery=False,
    ))
    flow = provider.start()
    query = parse_qs(urlsplit(flow["auth_uri"]).query)
    assert set(query["scope"][0].split()) == {"openid", "profile"}
    assert query["code_challenge_method"] == ["S256"]
    expected_challenge = base64.urlsafe_b64encode(hashlib.sha256(flow["code_verifier"].encode()).digest()).decode().rstrip("=")
    assert query["code_challenge"] == [expected_challenge]
    claims["nonce"] = query["nonce"][0]
    assert provider.finish(flow, {"code": "synthetic-code", "state": flow["state"]}) == (TENANT, SUBJECT)
    assert sent[0]["code_verifier"] == flow["code_verifier"]
    claims["nonce"] = "wrong-nonce"
    with pytest.raises((ValueError, RuntimeError)):
        provider.finish(flow, {"code": "second-synthetic-code", "state": flow["state"]})


def test_issuer_audience_tenant_nonce_expiry_and_signature_are_verified(monkeypatch) -> None:
    provider = EntraProvider(PRODUCTION)
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    key.update({"kid": "test-key", "issuer": provider.authority + "/v2.0"})
    monkeypatch.setattr(provider.keys, "fetch_data", lambda: {"keys": [key]})
    now = int(time.time())
    expected = {
        "iss": provider.authority + "/v2.0", "aud": CLIENT_ID, "tid": TENANT, "oid": SUBJECT, "sub": "test-subject",
        "nonce": "test-nonce", "exp": now + 60, "iat": now - 1, "nbf": now - 1,
    }

    def signed(claims: dict, signing_key=private) -> str:
        return jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "test-key"})

    assert provider.verify_identity(signed(expected), "test-nonce") == (TENANT, SUBJECT)
    for overrides in (
        {"iss": "https://untrusted.test"}, {"aud": SUBJECT}, {"tid": SUBJECT},
        {"nonce": "wrong"}, {"exp": now - 1},
    ):
        with pytest.raises((ValueError, jwt.InvalidTokenError)):
            provider.verify_identity(signed(expected | overrides), "test-nonce")
    wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(jwt.InvalidSignatureError):
        provider.verify_identity(signed(expected, wrong_key), "test-nonce")


def test_production_callback_binds_state_is_single_use_and_requires_enabled_identity(
    database_path: Path, monkeypatch,
) -> None:
    calls = []
    monkeypatch.setattr(EntraProvider, "start", lambda self: {
        "auth_uri": self.authority + "/oauth2/v2.0/authorize?state=expected&nonce=nonce", "state": "expected",
    })

    def exchange(self, flow, response):
        calls.append(response["code"])
        return TENANT, SUBJECT

    monkeypatch.setattr(EntraProvider, "finish", exchange)
    with anonymous(database_path, PRODUCTION) as client:
        assert client.post("/auth/development", json={"account": "demo-all"}).status_code == 403
        initiate = client.get("/auth/login")
        assert "Secure" in initiate.headers["set-cookie"] and "HttpOnly" in initiate.headers["set-cookie"]
        state = parse_qs(urlsplit(initiate.headers["location"]).query)["state"][0]
        assert client.get("/auth/callback", params={"state": "wrong", "code": "bad"}).headers["location"].endswith("#login-fehler")
        assert client.get("/auth/callback", params={"state": state, "code": "replay"}).headers["location"].endswith("#login-fehler")
        assert calls == []
        client.get("/auth/login")
        denied = client.get("/auth/callback", params={"state": state, "code": "not-assigned"})
        assert denied.headers["location"].endswith("#login-fehler")

        with closing(sqlite3.connect(database_path)) as db, db:
            db.execute("INSERT INTO app_users VALUES ('entra-test', 'Test mit SSO', 'supervisor', 1, ?, ?)", (TENANT, SUBJECT))
        client.get("/auth/login")
        accepted = client.get("/auth/callback", params={"state": state, "code": "assigned"})
        assert accepted.headers["location"] == "https://planner.test/"
        assert any("__Host-syncer_session" in cookie and "Secure" in cookie for cookie in accepted.headers.get_list("set-cookie"))
        assert client.get("/auth/session").json()["user"]["id"] == "entra-test"
        assert calls == ["not-assigned", "assigned"]
        with closing(sqlite3.connect(database_path)) as db, db:
            db.execute("UPDATE app_users SET enabled = 0 WHERE id = 'entra-test'")
        assert client.get("/auth/session").status_code == 401
