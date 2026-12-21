import argparse
import sqlite3
from contextlib import closing
from uuid import UUID, uuid4

from .auth_settings import AuthSettings
from .identity_store import IdentityStore
from .planning_store import PlanningStore


def grant_local_planning(db: sqlite3.Connection) -> None:
    profile = db.execute("""
        SELECT id FROM app_users WHERE id = 'demo-all' AND role = 'supervisor' AND enabled = 1 AND tenant_id IS NULL
    """).fetchone()
    if profile is None:
        raise ValueError("The cross-location development profile is unavailable")
    db.execute("""
        INSERT OR IGNORE INTO app_scopes (user_id, location_id, department_id)
        SELECT ?, location_id, id FROM planning_departments
    """, profile)


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage application access")
    commands = parser.add_subparsers(dest="command", required=True)
    provision = commands.add_parser("provision")
    provision.add_argument("object_id", type=UUID)
    provision.add_argument("--name", required=True)
    provision.add_argument("--role", choices=("supervisor", "hr", "administrator"), required=True)
    provision.add_argument("--scope", action="append", default=[], metavar="STANDORT:ABTEILUNG")
    for action in ("enable", "disable"):
        commands.add_parser(action).add_argument("object_id", type=UUID)
    commands.add_parser("grant-local-planning", help="allow the cross-location test profile to edit imported planning data")
    args = parser.parse_args()
    config = AuthSettings.from_env()
    try:
        config.validate()
        store = PlanningStore.from_settings(config)
        local_grant = args.command == "grant-local-planning"
        if local_grant:
            if config.provider != "development" or not store.master_data:
                raise ValueError("Local planning access requires development authentication and an imported database")
        elif config.provider != "entra":
            raise ValueError("Configure Entra before provisioning an account")
        store.initialize()
        IdentityStore(store.database_path, config.realm, seed_demo_scopes=not store.master_data).initialize()
        with closing(sqlite3.connect(store.database_path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            if local_grant:
                grant_local_planning(db)
            elif args.command == "provision":
                account_id = str(uuid4())
                if not args.name.strip():
                    raise ValueError("Display name must not be blank")
                db.execute("INSERT INTO app_users VALUES (?, ?, ?, 1, ?, ?)", (
                    account_id, args.name.strip(), args.role, config.tenant_id, str(args.object_id),
                ))
                for scope in set(args.scope):
                    location, department = scope.split(":", maxsplit=1)
                    scope_query = """
                        SELECT l.id, d.id FROM planning_locations l, planning_departments d
                        WHERE l.name = ? AND d.name = ?
                    """
                    if store.master_data:
                        scope_query += " AND d.location_id = l.id"
                    ids = db.execute(scope_query, (location, department)).fetchone()
                    if ids is None:
                        raise ValueError("Unknown location or department")
                    db.execute("INSERT INTO app_scopes VALUES (?, ?, ?)", (account_id, *ids))
            else:
                account = db.execute(
                    "SELECT id FROM app_users WHERE tenant_id = ? AND object_id = ?", (config.tenant_id, str(args.object_id))
                ).fetchone()
                if account is None:
                    raise ValueError("Unknown application account")
                db.execute("UPDATE app_users SET enabled = ? WHERE id = ?", (args.command == "enable", account[0]))
                if args.command == "disable":
                    db.execute("DELETE FROM app_sessions WHERE user_id = ?", (account[0],))
    except (ValueError, sqlite3.Error) as error:
        parser.error(str(error))
    print("Application account updated.")


if __name__ == "__main__":
    main()
