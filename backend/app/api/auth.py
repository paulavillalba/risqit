from dataclasses import replace

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentSession
from app.api.errors import errors
from app.config import get_settings
from app.db.enums import EventType
from app.security import passwords, tokens
from app.security.constants import GENERIC_LOGIN_ERROR
from app.services import audit, auth, fullname
from app.services.auth import AuthContext

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


class ProfileRef(BaseModel):
    id: int
    name: str
    active: bool


class Me(BaseModel):
    id: int
    username: str
    full_name: str | None
    profile: ProfileRef
    permissions: list[str]


class MeUpdate(BaseModel):
    full_name: str | None = Field(
        default=None, max_length=200, description="Nombre completo; null o vacío lo borra."
    )


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    new_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


def _me(ctx: AuthContext) -> Me:
    profile = ctx.user.profile
    return Me(
        id=ctx.user.id,
        username=ctx.user.username,
        full_name=ctx.user.full_name,
        profile=ProfileRef(id=profile.id, name=profile.name, active=profile.active),
        permissions=sorted(ctx.permissions),
    )


def _set_cookie(response: Response, token: str) -> None:
    # Browser-session cookie (no Max-Age): the 30-minute inactivity limit is enforced on the
    # server, so an active session must not be dropped by the browser after 30 minutes.
    response.set_cookie(
        tokens.COOKIE_NAME,
        tokens.sign(get_settings().session_secret, token),
        path=tokens.COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )


@router.post("/login", response_model=Me, responses={401: {"description": GENERIC_LOGIN_ERROR}})
def login(body: LoginRequest, request: Request, response: Response, db: DB) -> Me:
    """Inicio de sesión. Cualquier falla responde 401 con el mismo mensaje genérico."""
    token = auth.authenticate(db, body.username, body.password, request)
    db.commit()
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)
    ctx = auth.resolve_session(db, token)
    db.commit()
    assert ctx is not None
    _set_cookie(response, token)
    return _me(ctx)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, ctx: CurrentSession, db: DB) -> None:
    """Cierra la sesión: la revoca en la base y borra la cookie."""
    db.merge(ctx.session).revoked_at = auth.now()
    audit.record(db, EventType.LOGOUT, user_id=ctx.user.id, request=request)
    db.commit()
    response.delete_cookie(
        tokens.COOKIE_NAME, path=tokens.COOKIE_PATH, secure=True, httponly=True, samesite="strict"
    )


@router.get("/me", response_model=Me)
def me(ctx: CurrentSession) -> Me:
    """Usuario actual, su perfil y sus permisos (la interfaz los usa solo para ocultar)."""
    return _me(ctx)


@router.patch("/me", response_model=Me)
def update_me(body: MeUpdate, request: Request, ctx: CurrentSession, db: DB) -> Me:
    """Cambia los datos propios (por ahora, el nombre completo). Queda auditado."""
    user = db.merge(ctx.user)
    try:
        new_name = fullname.normalize(body.full_name)
    except fullname.FullNameError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if new_name != user.full_name:
        audit.record(
            db,
            EventType.USER_UPDATED,
            user_id=user.id,
            request=request,
            detail={
                "idUsuario": user.id,
                "nombreUsuario": user.username,
                "cambios": {"nombreCompleto": {"antes": user.full_name, "despues": new_name}},
                "propio": True,
            },
        )
        user.full_name = new_name
        db.commit()
        db.refresh(user)
    return _me(replace(ctx, user=user))


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT, responses=errors(400))
def change_password(body: PasswordChange, request: Request, ctx: CurrentSession, db: DB) -> None:
    """Cambia la contraseña propia y revoca las demás sesiones del usuario."""
    user = db.merge(ctx.user)
    if not passwords.verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual no es correcta.")
    try:
        passwords.check_policy(body.new_password, user.username)
    except passwords.PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    user.password_hash = passwords.hash_password(body.new_password)
    auth.revoke_user_sessions(db, user.id, keep_session_id=ctx.session.id)
    audit.record(db, EventType.PASSWORD_CHANGED, user_id=user.id, request=request)
    db.commit()
