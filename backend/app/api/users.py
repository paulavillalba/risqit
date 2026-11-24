import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DB, require_permission
from app.api.errors import errors, guarded_commit
from app.db.enums import EventType, Permission
from app.db.models import Profile, User
from app.security import passwords
from app.services import audit, auth, fullname, guard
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
    active: bool
    profile: UserProfile
    locked_until: datetime | None
    created_at: datetime


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    profile_id: int
    full_name: str | None = Field(default=None, max_length=200)


class UserUpdate(BaseModel):
    active: bool | None = None
    profile_id: int | None = None
    password: str | None = Field(default=None, min_length=1, max_length=passwords.MAX_LENGTH)
    full_name: str | None = Field(
        default=None,
        max_length=200,
        description="Nombre completo: null o vacío lo borra; si se omite, no cambia.",
    )


def _out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        active=user.active,
        profile=UserProfile(id=user.profile.id, name=user.profile.name, active=user.profile.active),
        locked_until=user.locked_until,
        created_at=user.created_at,
    )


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
    """Usuarios con su perfil."""
    return [_out(u) for u in db.execute(select(User).order_by(User.username)).scalars()]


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
    except fullname.FullNameError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    user = User(
        username=username,
        full_name=full_name,
        password_hash=passwords.hash_password(body.password),
        profile_id=profile.id,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ya existe un usuario con ese nombre."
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
        changes["contrasena"] = "restablecida"
    if "full_name" in body.model_fields_set:
        try:
            new_name = fullname.normalize(body.full_name)
        except fullname.FullNameError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        if new_name != user.full_name:
            changes["nombreCompleto"] = {"antes": user.full_name, "despues": new_name}
            user.full_name = new_name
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
    return _out(user)
