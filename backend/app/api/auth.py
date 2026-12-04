from dataclasses import replace

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CodedHTTPError, CurrentSession
from app.api.errors import ErrorOut, errors
from app.config import get_settings
from app.db.enums import EventType, RegistrationMode, UserState
from app.security import passwords, tokens
from app.security.constants import GENERIC_LOGIN_ERROR
from app.services import audit, auth, emailaddr, fullname, google, recovery, registration
from app.services.auth import AuthContext

ACCOUNT_PENDING = "cuenta_pendiente"
ACCOUNT_REJECTED = "cuenta_rechazada"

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
        description="Tiene contraseña local (false: cuenta creada con Google; no puede cambiarla "
        "ni recuperarla).",
    )
    google: bool = Field(
        default=False, description="Inicia sesión con Google (cuenta creada o vinculada)."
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


class GoogleWaiting(BaseModel):
    purpose: str = Field(
        description="vincular: ya hay una cuenta con ese correo y se vincula al iniciar sesión "
        "con su contraseña; registro: cuenta nueva, falta «¿Para qué vas a usar la plataforma?»."
    )
    email: str
    given_names: str | None = Field(description="Nombre(s) del perfil de Google, si lo tiene.")
    surnames: str | None = Field(description="Apellido(s) del perfil de Google, si lo tiene.")


class GoogleRegisterRequest(BaseModel):
    given_names: str = Field(min_length=1, max_length=200, description="Nombre(s).")
    surnames: str = Field(min_length=1, max_length=200, description="Apellido(s).")
    reason: str = Field(
        min_length=1,
        max_length=2000,
        description="«¿Para qué vas a usar la plataforma?» (hasta 500 caracteres).",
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


class RegistrationInfo(BaseModel):
    mode: RegistrationMode = Field(
        description="con_aprobacion: la cuenta espera la aprobación de un administrador; "
        "abierto: queda activa con el perfil Investigador; cerrado: no hay registro "
        "(la pantalla de inicio de sesión oculta «Crear cuenta»)."
    )
    google: bool = Field(
        default=False,
        description="«Continuar con Google» disponible (GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET "
        "configurados).",
    )


class RegisterRequest(BaseModel):
    """Contrato 4.0.0: sin nombre de usuario (lo asigna RisQit); nombre(s) y apellido(s)
    obligatorios."""

    given_names: str = Field(min_length=1, max_length=200, description="Nombre(s).")
    surnames: str = Field(min_length=1, max_length=200, description="Apellido(s).")
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    reason: str = Field(
        min_length=1,
        max_length=2000,
        description="«¿Para qué vas a usar la plataforma?» (hasta 500 caracteres después de "
        "normalizar los espacios); se le muestra a quien aprueba.",
    )


class RegisterResult(BaseModel):
    state: UserState = Field(description="pendiente (espera aprobación) o activo.")
    message: str
    username: str | None = Field(
        default=None,
        description="Nombre de usuario asignado, solo si la cuenta quedó activa (modo abierto); "
        "si espera aprobación, lo confirma quien aprueba y llega por correo.",
    )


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
        google=ctx.user.google_subject is not None,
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


def _clear_identity(response: Response) -> None:
    response.delete_cookie(
        google.IDENTITY_COOKIE,
        path=google.IDENTITY_COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )


@router.post(
    "/login",
    response_model=Me,
    responses={
        401: {"description": GENERIC_LOGIN_ERROR},
        403: {
            "model": ErrorOut,
            "description": "Contraseña correcta de una cuenta autorregistrada que no está activa: "
            "code = cuenta_pendiente («Tu cuenta está pendiente de aprobación.») o "
            "cuenta_rechazada.",
        },
    },
)
def login(body: LoginRequest, request: Request, response: Response, db: DB) -> Me:
    """Inicio de sesión. Cualquier falla responde 401 con el mismo mensaje genérico; solo con la
    contraseña correcta se informa que la cuenta espera aprobación o fue rechazada (403)."""
    try:
        token = auth.authenticate(db, body.username, body.password, request)
    except auth.AccountNotActiveError as exc:
        db.commit()
        pending = exc.state == UserState.PENDING
        raise CodedHTTPError(
            status.HTTP_403_FORBIDDEN,
            registration.PENDING_LOGIN if pending else registration.REJECTED_LOGIN,
            ACCOUNT_PENDING if pending else ACCOUNT_REJECTED,
        ) from None
    db.commit()
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)
    ctx = auth.resolve_session(db, token)
    assert ctx is not None
    waiting = google.waiting_identity(request, google.LINK)
    if waiting is not None:
        # "Continuar con Google" found this account by its email: the password just proved it
        # is theirs, so the Google account is linked now (only if the emails match).
        google.link(db, ctx.user, waiting[0], request)
        _clear_identity(response)
    db.commit()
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
    """Cambia los datos propios (nombre(s), apellido(s) y correo). Queda auditado."""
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


@router.get("/registration", response_model=RegistrationInfo)
def registration_info(db: DB) -> RegistrationInfo:
    """Cómo se crean las cuentas en esta instalación (parámetro `registro_usuarios`). Público:
    la pantalla de inicio de sesión lo usa para mostrar u ocultar «Crear cuenta»."""
    return RegistrationInfo(
        mode=registration.current_mode(db), google=get_settings().google_enabled
    )


@router.post(
    "/register",
    response_model=RegisterResult,
    status_code=status.HTTP_201_CREATED,
    responses=errors(403, 409, 422, 429),
)
def register(body: RegisterRequest, request: Request, db: DB) -> RegisterResult:
    """«Crear cuenta»: nombre(s), apellido(s), correo, contraseña (misma política) y para qué va a
    usar la plataforma. El nombre de usuario lo asigna RisQit (apellido + inicial del nombre; ver
    `GET /api/users/username-suggestion`). Según `registro_usuarios`: con_aprobacion deja la cuenta
    pendiente y avisa por correo a quienes gestionan usuarios; abierto la activa con el perfil
    Investigador; cerrado responde 403. Quien se registra eligió su contraseña: no se le pide
    cambiarla. Límite: 10 intentos por dirección IP cada 15 minutos (429). Queda auditado
    (`solicitud_registro`)."""
    try:
        result = registration.register(
            db,
            given_names=body.given_names,
            surnames=body.surnames,
            email=body.email,
            password=body.password,
            reason=body.reason,
            request=request,
        )
    except registration.RegistrationError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    active = result.user.state == UserState.ACTIVE
    return RegisterResult(
        state=result.user.state,
        message=result.message,
        username=result.user.username if active else None,
    )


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
            "Tu cuenta entra con Google y no tiene contraseña local.",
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


# --- "Continuar con Google" (contract 3.2.0, RF-AUT-05) -----------------------------------------

GOOGLE_DISABLED = "El inicio de sesión con Google no está configurado en esta instalación."


def _require_google() -> None:
    if not get_settings().google_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, GOOGLE_DISABLED)


def _redirect(path: str) -> RedirectResponse:
    response = RedirectResponse(path, status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(
        google.FLOW_COOKIE, path=google.FLOW_COOKIE_PATH, secure=True, httponly=True, samesite="lax"
    )
    return response


def _google_failed(db: DB, request: Request, user_id: int | None, reason: str, code: str):
    audit.record(
        db,
        EventType.LOGIN_FAILED,
        user_id=user_id,
        request=request,
        detail={"metodo": "google", "motivo": reason},
    )
    db.commit()
    return _redirect(f"/login?google={code}")


@router.get(
    "/google/start",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses={302: {"description": "Redirección a Google."}, **errors(404)},
)
def google_start(request: Request) -> RedirectResponse:
    """«Continuar con Google»: redirige a Google con el flujo de código de autorización (PKCE
    S256, `state` y `nonce` en una cookie firmada que dura 10 minutos). 404 si no está
    configurado."""
    _require_google()
    url, cookie = google.start(request)
    response = RedirectResponse(url, status_code=status.HTTP_302_FOUND)
    response.set_cookie(
        google.FLOW_COOKIE,
        cookie,
        max_age=google.FLOW_TTL,
        path=google.FLOW_COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="lax",  # Google brings the browser back with a cross-site navigation
    )
    return response


@router.get(
    "/google/callback",
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    responses={303: {"description": "Redirección a la interfaz."}, **errors(404)},
)
def google_callback(
    request: Request,
    db: DB,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Vuelta de Google. Valida `state`, canjea el código y valida el token de identidad
    (firma, emisor, audiencia, vencimiento, `nonce` y correo verificado). Redirige a `/` con la
    sesión iniciada, a `/registro/google` (cuenta nueva: falta para qué la va a usar) o a
    `/login?google=…` (pendiente, rechazada, vincular, cerrado, cancelado, correo_no_verificado,
    otra_cuenta o error). Queda auditado."""
    _require_google()
    try:
        if error:
            raise google.GoogleError("cancelado", f"google_{error[:40]}")
        identity = google.finish(request.cookies.get(google.FLOW_COOKIE), state, code)
    except google.GoogleError as exc:
        return _google_failed(db, request, None, exc.reason, exc.code)

    linked, by_email = google.user_for(db, identity)
    if linked is not None:
        if linked.state != UserState.ACTIVE:
            pending = linked.state == UserState.PENDING
            return _google_failed(
                db,
                request,
                linked.id,
                "pendiente_aprobacion" if pending else "registro_rechazado",
                "pendiente" if pending else "rechazada",
            )
        if not linked.active:
            return _google_failed(db, request, linked.id, "usuario_inactivo", "error")
        token = auth.start_session(
            db, linked, request, event=EventType.GOOGLE_LOGIN, detail={"correo": identity.email}
        )
        db.commit()
        response = _redirect("/")
        _set_cookie(response, token)
        return response
    if by_email is not None:
        if by_email.google_subject is not None:
            return _google_failed(
                db, request, by_email.id, "vinculada_a_otra_cuenta_google", "otra_cuenta"
            )
        audit.record(
            db,
            EventType.LOGIN_FAILED,
            user_id=by_email.id,
            request=request,
            detail={"metodo": "google", "motivo": "vinculacion_pendiente"},
        )
        db.commit()
        response = _redirect("/login?google=vincular")
        _set_identity(response, google.identity_cookie(identity, google.LINK))
        return response
    if registration.current_mode(db) == RegistrationMode.CLOSED:
        audit.record(
            db,
            EventType.REGISTRATION_REQUESTED,
            user_id=None,
            request=request,
            detail={
                "metodo": "google",
                "correo": identity.email,
                "modo": RegistrationMode.CLOSED.value,
                "exito": False,
                "motivo": "registro_cerrado",
            },
        )
        db.commit()
        return _redirect("/login?google=cerrado")
    response = _redirect("/registro/google")
    _set_identity(response, google.identity_cookie(identity, google.SIGNUP))
    return response


def _set_identity(response: Response, value: str) -> None:
    response.set_cookie(
        google.IDENTITY_COOKIE,
        value,
        max_age=google.IDENTITY_TTL,
        path=google.IDENTITY_COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )


@router.get("/google/pending", response_model=GoogleWaiting, responses=errors(404))
def google_pending(request: Request) -> GoogleWaiting:
    """La identidad de Google que espera la contraseña (vincular) o el motivo (registro), por
    15 minutos, en este navegador. 404 si no hay ninguna."""
    _require_google()
    waiting = google.waiting_identity(request)
    if waiting is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay ningún inicio con Google en curso.")
    identity, purpose = waiting
    return GoogleWaiting(
        purpose=purpose,
        email=identity.email,
        given_names=identity.given_name,
        surnames=identity.family_name,
    )


@router.post(
    "/google/register",
    response_model=RegisterResult,
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 403, 404, 409, 422, 429),
)
def google_register(
    body: GoogleRegisterRequest, request: Request, response: Response, db: DB
) -> RegisterResult:
    """Cuenta nueva con Google: pide para qué va a usar la plataforma y confirma el nombre y el
    apellido (vienen del perfil de Google y se pueden corregir). Sigue
    `registro_usuarios` (con_aprobacion: pendiente; abierto: activa con Investigador y con la
    sesión ya iniciada; cerrado: 403). Sin contraseña local; el nombre de usuario sigue
    la regla de siempre (apellido + inicial). Mismo límite por IP y misma auditoría que el
    registro con formulario."""
    _require_google()
    waiting = google.waiting_identity(request, google.SIGNUP)
    if waiting is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "El inicio con Google venció o no se hizo en este navegador. Volvé a intentar con "
            "«Continuar con Google».",
        )
    identity = waiting[0]
    try:
        result = registration.register_google(
            db,
            subject=identity.subject,
            email=identity.email,
            given_names=body.given_names,
            surnames=body.surnames,
            reason=body.reason,
            request=request,
        )
    except registration.RegistrationError as exc:
        if exc.status != 422:
            _clear_identity(response)
            raise HTTPException(exc.status, str(exc), headers=_clear_headers()) from exc
        raise HTTPException(exc.status, str(exc)) from exc
    _clear_identity(response)
    user = result.user
    message = result.message
    if user.state == UserState.ACTIVE:
        token = auth.start_session(
            db, user, request, event=EventType.GOOGLE_LOGIN, detail={"correo": identity.email}
        )
        db.commit()
        _set_cookie(response, token)
        message = f"Tu cuenta quedó creada con el usuario {user.username}."
    return RegisterResult(
        state=user.state,
        message=message,
        username=user.username if user.state == UserState.ACTIVE else None,
    )


def _clear_headers() -> dict[str, str]:
    probe = Response()
    _clear_identity(probe)
    return {"set-cookie": probe.headers["set-cookie"]}
