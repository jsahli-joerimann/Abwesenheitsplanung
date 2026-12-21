import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .directory import stable_id


Role = Literal["supervisor", "hr", "administrator"]
DEMO_ACCOUNTS = {
    "demo-walenstadt": ("Demo · Leitung Walenstadt", "supervisor"),
    "demo-sargans": ("Demo · Leitung Sargans", "supervisor"),
    "demo-all": ("Demo · Standortübergreifende Leitung", "supervisor"),
    "demo-hr": ("Demo · HR", "hr"),
    "demo-admin": ("Demo · Administration", "administrator"),
}


class User(BaseModel):
    id: str
    display_name: str
    role: Role


@dataclass(frozen=True)
class Session:
    user: User
    csrf: str
    scopes: frozenset[tuple[str, str]]
    unrestricted_planning: bool = False

    def can_edit(self, location_id: str, department_id: str) -> bool:
        return self.user.role == "supervisor" and (self.unrestricted_planning or (location_id, department_id) in self.scopes)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class IdentityStore:
    def __init__(self, path: Path, realm: str, *, seed_demo_scopes: bool = True) -> None:
        self.path = path
        self.realm = realm
        self.seed_demo_scopes = seed_demo_scopes

    def initialize(self) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS app_users (
                    id TEXT PRIMARY KEY, display_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('supervisor', 'hr', 'administrator')),
                    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
                    tenant_id TEXT, object_id TEXT, UNIQUE (tenant_id, object_id),
                    CHECK ((tenant_id IS NULL) = (object_id IS NULL))
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS app_scopes (
                    user_id TEXT NOT NULL REFERENCES app_users(id),
                    location_id TEXT NOT NULL REFERENCES planning_locations(id),
                    department_id TEXT NOT NULL REFERENCES planning_departments(id),
                    PRIMARY KEY (user_id, location_id, department_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS app_sessions (
                    key_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES app_users(id),
                    realm TEXT NOT NULL, csrf TEXT NOT NULL, expiry INTEGER NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS oidc_flows (
                    key_hash TEXT PRIMARY KEY, realm TEXT NOT NULL, payload TEXT NOT NULL, expiry INTEGER NOT NULL
                )
            """)
            if self.realm == "development":
                for key, (name, role) in DEMO_ACCOUNTS.items():
                    inserted = db.execute(
                        "INSERT OR IGNORE INTO app_users VALUES (?, ?, ?, 1, NULL, NULL)", (key, name, role)
                    )
                    if not self.seed_demo_scopes or inserted.rowcount != 1 or role != "supervisor":
                        continue
                    location = {"demo-walenstadt": "Walenstadt", "demo-sargans": "Sargans"}.get(key)
                    db.execute("""
                        INSERT OR IGNORE INTO app_scopes
                        SELECT ?, location_id, department_id FROM planning_employees
                        WHERE ? IS NULL OR location_id = ?
                    """, (key, location, stable_id("location", location) if location else None))

    def create_session(
        self, *, duration: int, demo_id: str | None = None, tenant_id: str | None = None,
        object_id: str | None = None,
    ) -> str | None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self.realm == "development" and demo_id in DEMO_ACCOUNTS:
                row = db.execute(
                    "SELECT id FROM app_users WHERE id = ? AND enabled = 1 AND tenant_id IS NULL", (demo_id,)
                ).fetchone()
            elif self.realm.startswith(f"entra:{tenant_id}:") and object_id:
                row = db.execute(
                    "SELECT id FROM app_users WHERE tenant_id = ? AND object_id = ? AND enabled = 1",
                    (tenant_id, object_id),
                ).fetchone()
            else:
                return None
            if row is None:
                return None
            now = int(time.time())
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM app_sessions WHERE expiry <= ?", (now,))
            db.execute("INSERT INTO app_sessions VALUES (?, ?, ?, ?, ?)", (
                digest(token), row[0], self.realm, secrets.token_urlsafe(32), now + duration,
            ))
            return token

    def get_session(self, token: str) -> Session | None:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            row = db.execute("""
                SELECT u.id, u.display_name, u.role, s.csrf
                FROM app_sessions AS s JOIN app_users AS u ON u.id = s.user_id
                WHERE s.key_hash = ? AND s.realm = ? AND s.expiry > ? AND u.enabled = 1
            """, (digest(token), self.realm, int(time.time()))).fetchone()
            if row is None:
                return None
            scopes = db.execute(
                "SELECT location_id, department_id FROM app_scopes WHERE user_id = ?", (row["id"],)
            )
            return Session(User.model_validate(dict(row)), row["csrf"], frozenset(tuple(scope) for scope in scopes))

    def delete_session(self, token: str) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM app_sessions WHERE key_hash = ? AND realm = ?", (digest(token), self.realm))

    def save_flow(self, flow: dict) -> str:
        key = secrets.token_urlsafe(32)
        now = int(time.time())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM oidc_flows WHERE expiry <= ?", (now,))
            db.execute("INSERT INTO oidc_flows VALUES (?, ?, ?, ?)", (digest(key), self.realm, json.dumps(flow), now + 600))
        return key

    def consume_flow(self, key: str) -> dict | None:
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute(
                "DELETE FROM oidc_flows WHERE key_hash = ? AND realm = ? RETURNING payload, expiry",
                (digest(key), self.realm),
            ).fetchone()
            return json.loads(row[0]) if row and row[1] > int(time.time()) else None
