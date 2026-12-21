from dataclasses import dataclass, replace
from hmac import compare_digest
from ipaddress import ip_address
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from .auth_settings import AuthSettings
from .entra import EntraProvider
from .identity_store import DEMO_ACCOUNTS, IdentityStore, Session, User


SESSION_COOKIE = "syncer_session"
FLOW_COOKIE = "syncer_login"
router = APIRouter(prefix="/auth")


class DevelopmentProvider:
    def authenticate(self, account: str) -> str | None:
        return account if account in DEMO_ACCOUNTS else None


@dataclass(frozen=True)
class AuthContext:
    settings: AuthSettings
    store: IdentityStore
    provider: DevelopmentProvider | EntraProvider

    def cookie_name(self, name: str) -> str:
        return f"__Host-{name}" if self.settings.secure_cookie else name

    def can_view_master(self, session: Session) -> bool:
        return (
            self.settings.environment == "development" and isinstance(self.provider, DevelopmentProvider)
            and self.settings.master_source_dir is not None
            and session.user.id == "demo-all" and session.user.role == "supervisor"
        )


def is_local_request(request: Request) -> bool:
    if request.url.hostname != "localhost" or request.client is None:
        return False
    try:
        return ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def get_auth(request: Request) -> AuthContext:
    auth = cast(AuthContext, request.app.state.auth)
    if isinstance(auth.provider, DevelopmentProvider) and not is_local_request(request):
        raise HTTPException(403, "Development authentication requires localhost")
    return auth


Auth = Annotated[AuthContext, Depends(get_auth)]


def require_origin(request: Request, auth: AuthContext) -> None:
    if request.headers.get("origin") != auth.settings.frontend_origin:
        raise HTTPException(403, "Invalid request origin")


def current_session(request: Request, auth: Auth) -> Session:
    token = request.cookies.get(auth.cookie_name(SESSION_COOKIE), "")
    session = auth.store.get_session(token) if token else None
    if session is None:
        raise HTTPException(401, "Valid session required")
    demo_lead = isinstance(auth.provider, DevelopmentProvider) and session.user.id == "demo-all"
    local_entra_lead = (
        isinstance(auth.provider, EntraProvider)
        and auth.settings.environment == "development"
        and session.user.id == auth.settings.local_entra_planning_account_id
        and is_local_request(request)
    )
    if auth.settings.local_planning_edit_all and (demo_lead or local_entra_lead):
        return replace(session, unrestricted_planning=True)
    return session


CurrentSession = Annotated[Session, Depends(current_session)]


def require_supervisor(session: CurrentSession) -> Session:
    if session.user.role != "supervisor":
        raise HTTPException(403, "Planning access is not assigned to this role")
    return session


PlanningSession = Annotated[Session, Depends(require_supervisor)]


def require_csrf(request: Request, auth: AuthContext, session: Session) -> None:
    require_origin(request, auth)
    supplied = request.headers.get("x-csrf-token", "")
    if not compare_digest(supplied.encode(), session.csrf.encode()):
        raise HTTPException(403, "Invalid CSRF token")


class SessionView(BaseModel):
    user: User
    csrf_token: str
    master_view: bool


class DevelopmentLogin(BaseModel):
    account: str


def new_session(response: Response, request: Request, auth: AuthContext, token: str) -> None:
    name = auth.cookie_name(SESSION_COOKIE)
    previous = request.cookies.get(name)
    if previous:
        auth.store.delete_session(previous)
    response.set_cookie(
        name, token, httponly=True, secure=auth.settings.secure_cookie,
        samesite="lax", max_age=auth.settings.session_seconds, path="/",
    )


@router.get("/config")
def auth_config(auth: Auth) -> dict:
    profiles = [
        {"id": key, "name": values[0]} for key, values in DEMO_ACCOUNTS.items()
    ] if isinstance(auth.provider, DevelopmentProvider) else []
    return {"provider": auth.settings.provider, "profiles": profiles}


@router.get("/session")
def session_info(session: CurrentSession, auth: Auth) -> SessionView:
    return SessionView(user=session.user, csrf_token=session.csrf, master_view=auth.can_view_master(session))


@router.post("/development", status_code=204)
def development_login(request: Request, entry: DevelopmentLogin, auth: Auth) -> Response:
    if not isinstance(auth.provider, DevelopmentProvider):
        raise HTTPException(403, "Development authentication is disabled")
    require_origin(request, auth)
    account = auth.provider.authenticate(entry.account)
    token = auth.store.create_session(duration=auth.settings.session_seconds, demo_id=account) if account else None
    if not token:
        raise HTTPException(403, "Account is not enabled")
    response = Response(status_code=204)
    new_session(response, request, auth, token)
    return response


@router.get("/login")
def entra_login(auth: Auth) -> RedirectResponse:
    if not isinstance(auth.provider, EntraProvider):
        raise HTTPException(403, "Microsoft authentication is disabled")
    try:
        flow = auth.provider.start()
        response = RedirectResponse(flow["auth_uri"], status_code=303)
        response.set_cookie(
            auth.cookie_name(FLOW_COOKIE), auth.store.save_flow(flow), httponly=True, secure=auth.settings.secure_cookie,
            samesite="lax", max_age=600, path="/",
        )
        return response
    except Exception:
        raise HTTPException(503, "Authentication provider unavailable") from None


@router.get("/callback")
def entra_callback(request: Request, auth: Auth) -> RedirectResponse:
    if not isinstance(auth.provider, EntraProvider):
        raise HTTPException(403, "Microsoft authentication is disabled")
    name = auth.cookie_name(FLOW_COOKIE)
    key = request.cookies.get(name)
    flow = auth.store.consume_flow(key) if key else None
    state = request.query_params.getlist("state")
    code = request.query_params.getlist("code")
    token = None
    failure = "#login-fehler"
    if (flow and len(state) == len(code) == 1 and "error" not in request.query_params
            and compare_digest(state[0].encode(), flow["state"].encode())):
        try:
            tenant, subject = auth.provider.finish(flow, {"state": state[0], "code": code[0]})
            token = auth.store.create_session(
                duration=auth.settings.session_seconds, tenant_id=tenant, object_id=subject,
            )
            if token is None and auth.settings.environment == "development":
                failure = "#konto-nicht-freigeschaltet"
        except Exception:
            # Provider failures must never disclose a code, token, ID or upstream response.
            token = None
    response = RedirectResponse(auth.settings.frontend_origin + ("/" if token else f"/{failure}"), status_code=303)
    response.delete_cookie(name, path="/", secure=auth.settings.secure_cookie, httponly=True)
    if token:
        new_session(response, request, auth, token)
    return response


@router.post("/logout", status_code=204)
def logout(request: Request, auth: Auth, session: CurrentSession) -> Response:
    require_csrf(request, auth, session)
    name = auth.cookie_name(SESSION_COOKIE)
    auth.store.delete_session(request.cookies[name])
    response = Response(status_code=204)
    response.delete_cookie(name, path="/", secure=auth.settings.secure_cookie, httponly=True)
    return response
