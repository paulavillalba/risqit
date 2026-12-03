import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DB, require_permission
from app.api.errors import errors, guarded_commit
from app.db.enums import EventType, Permission, UserState
from app.db.models import Profile, User, UserSession
from app.security import passwords
from app.services import audit, auth, emailaddr, fullname, guard, recovery, registration
from app.services.auth import AuthContext

router = APIRouter(prefix="/users", tags=["users"])
CanManageUsers = Annotated[AuthContext, Depends(require_permission(Permission.MANAGE_USERS))]

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,50}$")


class UserProfile(BaseModel):
    id: int
    name: str
    active: bool


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str | None
    email: str | None = None
    active: bool
    profile: UserProfile
    locked_until: datetime | None
    created_at: datetime
    last_login_at: datetime | None = Field(
        default=None, description="Inicio de la última sesión (null si nunca inició sesión)."
    )
    must_change_password: bool = Field(
        default=False,
        description="Tiene que elegir su contraseña en el próximo ingreso (la puso un "
        "administrador).",
    )
    state: UserState = Field(
        default=UserState.ACTIVE,
        description="pendiente (autorregistro que espera aprobación; pestaña «Solicitudes»), "
        "activo o rechazado. Solo una cuenta activa puede activarse e iniciar sesión.",
    )
    registration_reason: str | None = Field(
        default=None,
        description="Para qué va a usar la plataforma (solo cuentas autorregistradas).",
    )
    rejection_reason: str | None = Field(
        default=None, description="Motivo del rechazo, si quien rechazó lo escribió."
    )
    google: bool = Field(
        default=False, description="Inicia sesión con Google (cuenta creada o vinculada)."
    )
    has_password: bool = Field(
        default=True,
        description="Tiene contraseña local (false: cuenta creada con Google; la recuperación "
        "no se aplica).",
    )


class ApproveRequest(BaseModel):
    profile_id: int | None = Field(
        default=None, description="Perfil de la cuenta; si se omite, Investigador."
    )


class RejectRequest(BaseModel):
    reason: str | None = Field(
        default=None,
        max_length=2000,
        description="Motivo opcional (hasta 500 caracteres); va en el correo al solicitante.",
    )


class RecoverySent(BaseModel):
    message: str


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    profile_id: int
    full_name: str | None = Field(default=None, max_length=200)
    email: str = Field(
        min_length=1,
        max_length=320,
        description="Obligatorio desde el contrato 2.5.0 (lo necesita la recuperación).",
    )


class UserUpdate(BaseModel):
    active: bool | None = None
    profile_id: int | None = None
    password: str | None = Field(default=None, min_length=1, max_length=passwords.MAX_LENGTH)
    full_name: str | None = Field(
        default=None,
        max_length=200,
        description="Nombre completo: null o vacío lo borra; si se omite, no cambia.",
    )
    email: str | None = Field(
        default=None,
        max_length=320,
        description=(
            "Correo: si se omite, no cambia. Se puede cambiar por otro, pero no borrar "
            "(null o vacío responde 422 si el usuario ya tiene uno): "
            "lo necesita la recuperación de contraseña."
        ),
    )


def _out(user: User, last_login: datetime | None = None) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        email=user.email,
        active=user.active,
        profile=UserProfile(id=user.profile.id, name=user.profile.name, active=user.profile.active),
        locked_until=user.locked_until,
        created_at=user.created_at,
        last_login_at=last_login,
        must_change_password=user.must_change_password,
        state=user.state,
        registration_reason=user.registration_reason,
        rejection_reason=user.rejection_reason,
        google=user.google_subject is not None,
        has_password=user.password_hash is not None,
    )


def _last_logins(db: Session) -> dict[int, datetime]:
    rows = db.execute(
        select(UserSession.user_id, func.max(UserSession.started_at)).group_by(UserSession.user_id)
    ).all()
    return dict(rows)


def _assignable_profile(db: Session, profile_id: int, ctx: AuthContext) -> Profile:
    profile = db.get(Profile, profile_id)
    if profile is None or not profile.active:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "El perfil no existe o está desactivado."
        )
    # No privilege escalation: only profiles whose permissions the actor already holds.
    if not auth.permissions_of(db, profile.id) <= ctx.permissions:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "No podés asignar un perfil con permisos que no tenés."
        )
    return profile


@router.get("", response_model=list[UserOut])
def list_users(ctx: CanManageUsers, db: DB) -> list[UserOut]:
    """Usuarios con su perfil, su correo y su último acceso."""
    last = _last_logins(db)
    users = db.execute(select(User).order_by(User.username)).scalars()
    return [_out(u, last.get(u.id)) for u in users]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED, responses=errors(409))
def create_user(body: UserCreate, request: Request, ctx: CanManageUsers, db: DB) -> UserOut:
    """Alta de usuario con un perfil activo."""
    username = auth.normalize_username(body.username)
    if not USERNAME_RE.match(username):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "El nombre de usuario debe tener entre 3 y 50 caracteres: "
            "letras minúsculas, números, punto, guion o guion bajo.",
        )
    try:
        passwords.check_policy(body.password, username)
    except passwords.PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    profile = _assignable_profile(db, body.profile_id, ctx)
    try:
        full_name = fullname.normalize(body.full_name)
        email = emailaddr.normalize(body.email)
    except (fullname.FullNameError, emailaddr.EmailError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if email is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "El correo es obligatorio: lo necesita la recuperación de contraseña.",
        )
    user = User(
        username=username,
        full_name=full_name,
        email=email,
        password_hash=passwords.hash_password(body.password),
        profile_id=profile.id,
        # The administrator knows this password: the user must choose their own on first login.
        must_change_password=True,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        duplicate_email = (
            email is not None and db.execute(select(User.id).where(User.email == email)).first()
        )
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ese correo ya lo usa otro usuario."
            if duplicate_email
            else "Ya existe un usuario con ese nombre.",
        ) from exc
    audit.record(
        db,
        EventType.USER_CREATED,
        user_id=ctx.user.id,
        request=request,
        detail={
            "idUsuario": user.id,
            "nombreUsuario": username,
            "nombreCompleto": full_name,
            "correo": email,
            "idPerfil": profile.id,
            "nombrePerfil": profile.name,
        },
    )
    db.commit()
    db.refresh(user)
    return _out(user)


@router.patch(
    "/{user_id}",
    response_model=UserOut,
    responses=errors(404, 409),
)
def update_user(
    user_id: int, body: UserUpdate, request: Request, ctx: CanManageUsers, db: DB
) -> UserOut:
    """Activa/desactiva, cambia el perfil o el nombre completo, o restablece la contraseña."""
    guard.lock(db)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El usuario no existe.")
    changes: dict[str, object] = {}

    if body.profile_id is not None and body.profile_id != user.profile_id:
        # The current profile is checked too: a user with more permissions than the actor
        # cannot be moved by them.
        if not auth.permissions_of(db, user.profile_id) <= ctx.permissions:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "No podés modificar a un usuario con permisos que no tenés.",
            )
        profile = _assignable_profile(db, body.profile_id, ctx)
        changes["perfil"] = {"antes": user.profile.name, "despues": profile.name}
        user.profile_id = profile.id
    if body.password is not None:
        try:
            passwords.check_policy(body.password, user.username)
        except passwords.PasswordPolicyError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        user.password_hash = passwords.hash_password(body.password)
        user.failed_attempts = 0
        user.locked_until = None
        user.must_change_password = True  # chosen by the administrator: change on next login
        changes["contrasena"] = "restablecida"
    if "full_name" in body.model_fields_set:
        try:
            new_name = fullname.normalize(body.full_name)
        except fullname.FullNameError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        if new_name != user.full_name:
            changes["nombreCompleto"] = {"antes": user.full_name, "despues": new_name}
            user.full_name = new_name
    if "email" in body.model_fields_set:
        try:
            new_email = emailaddr.normalize(body.email)
        except emailaddr.EmailError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        if new_email is None and user.email is not None:
            # Decided 25/11: an administrator may change the email but not clear it (recovery
            # needs it). Users that never had one keep working until someone adds it.
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "El correo no se puede borrar: lo necesita la recuperación de contraseña. "
                "Podés cambiarlo por otro.",
            )
        if new_email != user.email:
            taken = (
                new_email is not None
                and db.execute(
                    select(User.id).where(User.email == new_email, User.id != user.id)
                ).first()
            )
            if taken:
                raise HTTPException(status.HTTP_409_CONFLICT, "Ese correo ya lo usa otro usuario.")
            changes["correo"] = {"antes": user.email, "despues": new_email}
            user.email = new_email
    if body.active and not user.active and user.state != UserState.ACTIVE:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "La cuenta no está aprobada: aprobala desde «Solicitudes» para activarla.",
        )
    deactivated = body.active is False and user.active
    if body.active is not None and body.active != user.active:
        changes["activo"] = {"antes": user.active, "despues": body.active}
        user.active = body.active

    if changes:
        if deactivated or "contrasena" in changes or "perfil" in changes:
            auth.revoke_user_sessions(db, user.id)
        detail = {"idUsuario": user.id, "nombreUsuario": user.username, "cambios": changes}
        audit.record(
            db,
            EventType.USER_DEACTIVATED if deactivated else EventType.USER_UPDATED,
            user_id=ctx.user.id,
            request=request,
            detail=detail,
        )
        guarded_commit(db, request, ctx, detail)
    db.refresh(user)
    return _out(user, _last_logins(db).get(user.id))


@router.post("/{user_id}/unlock", response_model=UserOut, responses=errors(404, 409))
def unlock_user(user_id: int, request: Request, ctx: CanManageUsers, db: DB) -> UserOut:
    """Desbloquea una cuenta bloqueada por intentos fallidos: borra el bloqueo y el contador de
    intentos. Queda auditado (`desbloqueo_usuario`). 409 si la cuenta no está bloqueada."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El usuario no existe.")
    if user.locked_until is None or user.locked_until <= auth.now():
        raise HTTPException(status.HTTP_409_CONFLICT, "La cuenta no está bloqueada.")
    audit.record(
        db,
        EventType.USER_UNLOCKED,
        user_id=ctx.user.id,
        request=request,
        detail={
            "idUsuario": user.id,
            "nombreUsuario": user.username,
            "bloqueadoHasta": user.locked_until.isoformat(),
            "intentosFallidos": user.failed_attempts,
        },
    )
    user.locked_until = None
    user.failed_attempts = 0
    db.commit()
    db.refresh(user)
    return _out(user, _last_logins(db).get(user.id))


@router.post(
    "/{user_id}/recovery",
    response_model=RecoverySent,
    status_code=status.HTTP_202_ACCEPTED,
    responses=errors(404, 429),
)
def send_recovery(user_id: int, request: Request, ctx: CanManageUsers, db: DB) -> RecoverySent:
    """Envía al usuario el correo de recuperación (enlace + código), como si lo hubiera pedido
    él. Necesita un usuario activo con correo; respeta el límite por cuenta. Queda auditado."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El usuario no existe.")
    if not user.active:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "El usuario está desactivado: activalo antes."
        )
    if not user.email:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "El usuario no tiene correo: cargalo con «Editar» antes de enviar la recuperación.",
        )
    if user.password_hash is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "La cuenta entra con Google y no tiene contraseña local: no hay nada que recuperar. "
            "Si perdió el acceso a Google, podés ponerle una contraseña con «Restablecer "
            "contraseña».",
        )
    job = recovery.request_recovery(db, user.username, request, by_admin=ctx.user.id)
    if job is None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Ya se enviaron 3 correos de recuperación a este usuario en los últimos 15 minutos. "
            "Esperá un rato antes de volver a intentar.",
        )
    return RecoverySent(
        message=f"Se está enviando el correo de recuperación a {user.email}. "
        "El código y el enlace vencen en 30 minutos."
    )


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El usuario no existe.")
    return user


@router.post("/{user_id}/approve", response_model=UserOut, responses=errors(404, 409, 422))
def approve_user(
    user_id: int, body: ApproveRequest, request: Request, ctx: CanManageUsers, db: DB
) -> UserOut:
    """Aprueba una solicitud de cuenta (pendiente, o una rechazada antes) con el perfil elegido
    (Investigador si se omite): la cuenta queda activa y se le avisa por correo. Solo perfiles
    con permisos que quien aprueba ya tiene. Queda auditado (`aprobacion_registro`)."""
    guard.lock(db)
    user = _get_user(db, user_id)
    if user.state == UserState.ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "La cuenta ya está aprobada.")
    if body.profile_id is None:
        default = registration.default_profile(db)
        if default is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "El perfil Investigador no existe o está desactivado: elegí otro perfil.",
            )
        profile_id = default.id
    else:
        profile_id = body.profile_id
    profile = _assignable_profile(db, profile_id, ctx)
    registration.approve(db, user, profile, actor=ctx.user.id, request=request)
    return _out(user, _last_logins(db).get(user.id))


@router.post("/{user_id}/reject", response_model=UserOut, responses=errors(404, 409, 422))
def reject_user(
    user_id: int, body: RejectRequest, request: Request, ctx: CanManageUsers, db: DB
) -> UserOut:
    """Rechaza una solicitud pendiente, con un motivo opcional que se le envía por correo. La
    cuenta se conserva (el nombre y el correo siguen reservados) y puede aprobarse más tarde.
    Queda auditado (`rechazo_registro`)."""
    user = _get_user(db, user_id)
    if user.state != UserState.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "La cuenta no tiene una solicitud pendiente.")
    try:
        registration.reject(db, user, body.reason, actor=ctx.user.id, request=request)
    except registration.RegistrationError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return _out(user, _last_logins(db).get(user.id))
