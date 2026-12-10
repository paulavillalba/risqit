from dataclasses import replace

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentSession
from app.api.errors import errors
from app.config import get_settings
from app.db.enums import EventType, Permission
from app.security import passwords, tokens
from app.security.constants import GENERIC_LOGIN_ERROR
from app.services import audit, auth, emailaddr, fullname, recovery
from app.services.auth import AuthContext

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(
        min_length=1,
        max_length=320,
        description="Nombre de usuario o correo (contrato 4.0.0). El bloqueo cuenta por cuenta, "
        "se haya usado uno u otro.",
    )
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


class ProfileRef(BaseModel):
    id: int
    name: str
    active: bool


class Me(BaseModel):
    id: int
    username: str
    given_names: str | None = Field(description="Nombre(s).")
    surnames: str | None = Field(description="Apellido(s).")
    full_name: str | None = Field(description="Nombre(s) y apellido(s), para mostrar.")
    name_missing: bool = Field(
        default=False,
        description="Falta el nombre o el apellido (cuentas creadas antes del contrato 4.0.0): "
        "la interfaz los pide al entrar.",
    )
    email: str | None = None
    profile: ProfileRef
    permissions: list[str]
    must_change_password: bool = Field(
        default=False,
        description="La contraseña la puso un administrador: hasta cambiarla, solo se permiten "
        "GET /api/auth/me, POST /api/auth/password y POST /api/auth/logout.",
    )
    has_password: bool = Field(
        default=True,
        description="Tiene contraseña local (false solo en cuentas creadas con el inicio de sesión "
        "con Google, retirado en el contrato 5.0.0: no puede cambiarla ni recuperarla).",
    )
    notifications: bool = Field(
        default=False,
        description="Recibe por correo los resúmenes de alertas (solo con «gestionar alertas»).",
    )
    tour_completed: bool = Field(
        default=True,
        description="Ya terminó (o salteó) el recorrido guiado; false: la interfaz ofrece la "
        "bienvenida al entrar.",
    )


class TourUpdate(BaseModel):
    completed: bool = Field(
        description="true: terminó o salteó el recorrido; false: «Ver recorrido de nuevo»."
    )


class MeUpdate(BaseModel):
    given_names: str | None = Field(
        default=None, max_length=200, description="Nombre(s): si se omite, no cambia; no se borra."
    )
    surnames: str | None = Field(
        default=None,
        max_length=200,
        description="Apellido(s): si se omite, no cambia; no se borra.",
    )
    email: str | None = Field(
        default=None,
        max_length=320,
        description=(
            "Correo (para recuperar la contraseña): si se omite, no cambia. Se puede cambiar por "
            "otro, pero no borrar (null o vacío responde 422 si ya hay uno)."
        ),
    )
    notifications: bool | None = Field(
        default=None,
        description="Resúmenes de alertas por correo (contrato 5.0.0): solo con «gestionar "
        "alertas» y un correo; si se omite, no cambia.",
    )


class RecoveryRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=320, description="Nombre de usuario o correo.")


class RecoveryAccepted(BaseModel):
    message: str


class ResetRequest(BaseModel):
    """Con el enlace (`token`) o con el código de 6 dígitos (`identifier` + `code`)."""

    new_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    token: str | None = Field(default=None, max_length=200)
    identifier: str | None = Field(default=None, max_length=320)
    code: str | None = Field(default=None, max_length=20)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    new_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


def _me(ctx: AuthContext) -> Me:
    profile = ctx.user.profile
    return Me(
        id=ctx.user.id,
        username=ctx.user.username,
        given_names=ctx.user.given_names,
        surnames=ctx.user.surnames,
        full_name=ctx.user.full_name,
        name_missing=ctx.user.name_missing,
        email=ctx.user.email,
        profile=ProfileRef(id=profile.id, name=profile.name, active=profile.active),
        permissions=sorted(ctx.permissions),
        must_change_password=ctx.user.must_change_password,
        has_password=ctx.user.password_hash is not None,
        notifications=ctx.user.notifications,
        tour_completed=ctx.user.tour_completed_at is not None,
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


@router.post(
    "/login",
    response_model=Me,
    responses={401: {"description": GENERIC_LOGIN_ERROR}},
)
def login(body: LoginRequest, request: Request, response: Response, db: DB) -> Me:
    """Inicio de sesión con el nombre de usuario o el correo. Cualquier falla responde 401 con
    el mismo mensaje genérico (también una cuenta del autorregistro retirado que nunca se
    aprobó). Las cuentas las crea solo un administrador (contrato 5.0.0)."""
    try:
        token = auth.authenticate(db, body.username, body.password, request)
    except auth.AccountNotActiveError:
        token = None
    db.commit()
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)
    ctx = auth.resolve_session(db, token)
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


@router.patch("/me", response_model=Me, responses=errors(409))
def update_me(body: MeUpdate, request: Request, ctx: CurrentSession, db: DB) -> Me:
    """Cambia los datos propios (nombre(s), apellido(s), correo y notificaciones). Queda
    auditado."""
    user = db.merge(ctx.user)
    changes: dict[str, object] = {}
    try:
        if "given_names" in body.model_fields_set:
            new = fullname.normalize_part(body.given_names, "nombre")
            if new != user.given_names:
                changes["nombres"] = {"antes": user.given_names, "despues": new}
                user.given_names = new
        if "surnames" in body.model_fields_set:
            new = fullname.normalize_part(body.surnames, "apellido")
            if new != user.surnames:
                changes["apellidos"] = {"antes": user.surnames, "despues": new}
                user.surnames = new
        if "email" in body.model_fields_set:
            new_email = emailaddr.normalize(body.email)
            if new_email is None and user.email is not None:
                # Same rule as for administrators (25/11): change it, never clear it.
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "No podés borrar tu correo: lo necesita la recuperación de contraseña. "
                    "Podés cambiarlo por otro.",
                )
            if new_email != user.email:
                changes["correo"] = {"antes": user.email, "despues": new_email}
                user.email = new_email
        if body.notifications is not None and body.notifications != user.notifications:
            if body.notifications and Permission.MANAGE_ALERTS.value not in ctx.permissions:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "Tu perfil no atiende alertas: no puede recibir notificaciones.",
                )
            if body.notifications and not user.email:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "Para recibir notificaciones cargá primero tu correo.",
                )
            changes["notificaciones"] = {"antes": user.notifications, "despues": body.notifications}
            user.notifications = body.notifications
    except (fullname.FullNameError, emailaddr.EmailError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if changes:
        audit.record(
            db,
            EventType.USER_UPDATED,
            user_id=user.id,
            request=request,
            detail={
                "idUsuario": user.id,
                "nombreUsuario": user.username,
                "cambios": changes,
                "propio": True,
            },
        )
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ese correo ya lo usa otro usuario."
            ) from exc
        db.refresh(user)
    return _me(replace(ctx, user=user))


@router.post("/recovery", response_model=RecoveryAccepted, status_code=status.HTTP_202_ACCEPTED)
def request_recovery(body: RecoveryRequest, request: Request, db: DB) -> RecoveryAccepted:
    """«¿Olvidaste tu contraseña?»: con un nombre de usuario o un correo. La respuesta es siempre
    la misma, exista o no la cuenta. Si corresponde, se envía (fuera del pedido) un correo con un
    enlace y un código de 6 dígitos, válidos por 30 minutos y de un solo uso. Límite: 3 pedidos
    por cuenta y 10 por dirección IP cada 15 minutos. Queda auditado."""
    recovery.request_recovery(db, body.identifier, request)
    return RecoveryAccepted(message=recovery.GENERIC_REQUEST)


@router.post(
    "/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(400),
)
def reset_password(body: ResetRequest, request: Request, db: DB) -> None:
    """Restablece la contraseña con el enlace (`token`) o con el código (`identifier` + `code`).
    Cinco códigos incorrectos invalidan la recuperación. Misma política de contraseñas; al
    terminar se cierran todas las sesiones del usuario. Queda auditado."""
    try:
        recovery.reset_password(
            db,
            new_password=body.new_password,
            token=body.token,
            identifier=body.identifier,
            code=body.code,
            request=request,
        )
    except recovery.RecoveryError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except passwords.PasswordPolicyError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    db.commit()


@router.put("/me/tour", response_model=Me)
def update_tour(body: TourUpdate, ctx: CurrentSession, db: DB) -> Me:
    """Recorrido guiado: lo marca como terminado (o salteado), o lo vuelve a ofrecer («Ver
    recorrido de nuevo»). Solo afecta a la propia cuenta."""
    user = db.merge(ctx.user)
    if body.completed and user.tour_completed_at is None:
        user.tour_completed_at = auth.now()
    elif not body.completed:
        user.tour_completed_at = None
    db.commit()
    db.refresh(user)
    return _me(replace(ctx, user=user))


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT, responses=errors(400, 422))
def change_password(body: PasswordChange, request: Request, ctx: CurrentSession, db: DB) -> None:
    """Cambia la contraseña propia y revoca las demás sesiones del usuario. También es el cambio
    obligatorio del primer ingreso (o después de un restablecimiento por un administrador)."""
    user = db.merge(ctx.user)
    if user.password_hash is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Tu cuenta no tiene contraseña local: pedile a un administrador que te asigne una.",
        )
    if not passwords.verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual no es correcta.")
    if body.new_password == body.current_password:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "La contraseña nueva tiene que ser distinta de la actual.",
        )
    try:
        passwords.check_policy(body.new_password, user.username, own=True)
    except passwords.PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    forced = user.must_change_password
    user.password_hash = passwords.hash_password(body.new_password)
    user.must_change_password = False
    auth.revoke_user_sessions(db, user.id, keep_session_id=ctx.session.id)
    audit.record(
        db,
        EventType.FORCED_PASSWORD_CHANGE if forced else EventType.PASSWORD_CHANGED,
        user_id=user.id,
        request=request,
    )
    db.commit()
