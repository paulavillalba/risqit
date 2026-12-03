"""Shared dependencies: database session, authentication and per-permission authorization.

Every route declares exactly one guard: `require_session` (any authenticated user) or
`require_permission(...)` (authenticated user whose active profile grants one of the codes).
Public routes are listed in PUBLIC_ROUTES; a test walks the app and enforces this.
"""

from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.enums import EventType, Permission
from app.db.session import get_engine
from app.security import tokens
from app.services import audit
from app.services.auth import AuthContext, resolve_session

PUBLIC_ROUTES = {
    ("GET", "/api/health"),
    ("POST", "/api/auth/login"),
    # Password recovery (contract 2.4.0): generic answers, rate-limited, audited.
    ("POST", "/api/auth/recovery"),
    ("POST", "/api/auth/reset"),
    # Self-registration (contract 3.1.0): the mode (to show "Crear cuenta") and the form;
    # rate-limited per IP and audited, 403 when the installation closed it.
    ("GET", "/api/auth/registration"),
    ("POST", "/api/auth/register"),
    # "Continuar con Google" (contract 3.2.0): the redirect to Google, its callback (state,
    # PKCE and the ID token are verified), the identity waiting in this browser and the
    # sign-up that only asks for the reason. 404 when it is not configured.
    ("GET", "/api/auth/google/start"),
    ("GET", "/api/auth/google/callback"),
    ("GET", "/api/auth/google/pending"),
    ("POST", "/api/auth/google/register"),
}
GUARD_MARK = "__risqit_guard__"

UNAUTHENTICATED = "Tenés que iniciar sesión."
PASSWORD_CHANGE_REQUIRED = "cambio_contrasena_requerido"
PASSWORD_CHANGE_MESSAGE = "Tenés que elegir tu contraseña antes de seguir."
# The only routes a user with a password set by an administrator can reach (contract 2.5.0).
ALLOWED_WHILE_FORCED = {
    ("GET", "/api/auth/me"),
    ("POST", "/api/auth/password"),
    ("POST", "/api/auth/logout"),
}


class CodedHTTPError(HTTPException):
    """An error whose body carries a stable `code` for the interface (see app.main's handler)."""

    def __init__(self, status_code: int, detail: str, code: str) -> None:
        super().__init__(status_code, detail)
        self.code = code


class PasswordChangeRequiredError(CodedHTTPError):
    """403 with `code` = cambio_contrasena_requerido."""

    def __init__(self) -> None:
        super().__init__(
            status.HTTP_403_FORBIDDEN, PASSWORD_CHANGE_MESSAGE, PASSWORD_CHANGE_REQUIRED
        )


FORBIDDEN = "No tenés permiso para esta acción."


@lru_cache
def _session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_db(engine: Annotated[Engine, Depends(get_engine)]) -> Iterator[Session]:
    db = _session_factory(engine)()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


DB = Annotated[Session, Depends(get_db)]


def require_session(request: Request, db: DB) -> AuthContext:
    token = tokens.unsign(get_settings().session_secret, request.cookies.get(tokens.COOKIE_NAME))
    ctx = resolve_session(db, token) if token else None
    db.commit()  # persists the refreshed activity, or the revocation of an idle session
    if ctx is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, UNAUTHENTICATED)
    if ctx.user.must_change_password and (
        (request.method, request.url.path) not in ALLOWED_WHILE_FORCED
    ):
        audit.record(
            db,
            EventType.ACCESS_DENIED,
            user_id=ctx.user.id,
            request=request,
            detail={
                "motivo": PASSWORD_CHANGE_REQUIRED,
                "metodo": request.method,
                "ruta": request.url.path,
            },
        )
        db.commit()
        raise PasswordChangeRequiredError()
    return ctx


setattr(require_session, GUARD_MARK, True)
CurrentSession = Annotated[AuthContext, Depends(require_session)]


def require_permission(*codes: Permission) -> Callable[..., AuthContext]:
    """Allow the request if the user's active profile grants any of `codes`."""
    if not codes:
        raise ValueError("require_permission needs at least one permission code")
    wanted = {c.value for c in codes}

    def checker(request: Request, ctx: CurrentSession, db: DB) -> AuthContext:
        if ctx.permissions.isdisjoint(wanted):
            audit.record(
                db,
                EventType.ACCESS_DENIED,
                user_id=ctx.user.id,
                request=request,
                detail={
                    "motivo": "permiso",
                    "permisos": sorted(wanted),
                    "metodo": request.method,
                    "ruta": request.url.path,
                },
            )
            db.commit()
            raise HTTPException(status.HTTP_403_FORBIDDEN, FORBIDDEN)
        return ctx

    setattr(checker, GUARD_MARK, True)
    checker.required_permissions = frozenset(wanted)  # type: ignore[attr-defined]
    return checker
