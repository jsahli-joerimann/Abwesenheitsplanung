import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from dotenv import dotenv_values


DIRECT_DEV_CALLBACK = "http://localhost:8000/auth/callback"


@dataclass(frozen=True)
class AuthSettings:
    environment: str
    provider: str
    frontend_origin: str = "http://localhost:5173"
    tenant_id: str = ""
    client_id: str = ""
    client_secret: str = field(default="", repr=False)
    redirect_uri: str = DIRECT_DEV_CALLBACK
    session_seconds: int = 8 * 60 * 60
    planning_database_path: Path | None = None
    master_source_dir: Path | None = None
    local_planning_edit_all: bool = False
    local_entra_planning_account_id: str = ""

    @classmethod
    def from_env(cls) -> "AuthSettings":
        values = {**dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False), **os.environ}
        database_path = values.get("PLANNING_DATABASE_PATH")
        master_source_dir = values.get("LOCAL_MASTER_SOURCE_DIR")
        return cls(
            environment=values.get("APP_ENV") or "",
            provider=values.get("AUTH_PROVIDER") or "entra",
            frontend_origin=values.get("APP_ORIGIN") or "http://localhost:5173",
            tenant_id=(values.get("ENTRA_TENANT_ID") or "").lower(),
            client_id=(values.get("ENTRA_CLIENT_ID") or "").lower(),
            client_secret=values.get("ENTRA_CLIENT_SECRET") or "",
            redirect_uri=values.get("ENTRA_REDIRECT_URI") or DIRECT_DEV_CALLBACK,
            planning_database_path=Path(database_path).expanduser().resolve() if database_path else None,
            master_source_dir=Path(master_source_dir).expanduser().resolve() if master_source_dir else None,
            local_planning_edit_all=values.get("LOCAL_PLANNING_EDIT_ALL") == "1",
            local_entra_planning_account_id=values.get("LOCAL_ENTRA_PLANNING_ACCOUNT_ID") or "",
        )

    def validate(self) -> None:
        if self.environment not in {"development", "production"} or self.provider not in {"development", "entra"}:
            raise ValueError("Set APP_ENV and configure an authentication provider")
        origin = urlsplit(self.frontend_origin)
        if (not origin.hostname or origin.username or origin.password or origin.path
                or origin.query or origin.fragment or origin.scheme not in {"http", "https"}):
            raise ValueError("APP_ORIGIN must be an absolute origin without a trailing slash")
        if self.environment == "production" and (self.provider != "entra" or origin.scheme != "https"):
            raise ValueError("Production requires Entra and an HTTPS origin")
        if self.environment == "development" and origin.hostname != "localhost":
            raise ValueError("Development requires a localhost origin")
        if self.provider == "entra":
            for value in (self.tenant_id, self.client_id):
                if str(UUID(value)) != value:
                    raise ValueError("Entra tenant and client IDs must be canonical UUIDs")
            if not self.client_secret.strip():
                raise ValueError("ENTRA_CLIENT_SECRET is required")
            frontend_callback = self.frontend_origin + "/auth/callback"
            direct_dev_callback = self.environment == "development" and self.redirect_uri == DIRECT_DEV_CALLBACK
            if self.redirect_uri != frontend_callback and not direct_dev_callback:
                raise ValueError("ENTRA_REDIRECT_URI does not match the application callback")
        if self.session_seconds < 1:
            raise ValueError("Session duration must be positive")

    @property
    def realm(self) -> str:
        return "development" if self.provider == "development" else f"entra:{self.tenant_id}:{self.client_id}"

    @property
    def secure_cookie(self) -> bool:
        return self.environment == "production"
