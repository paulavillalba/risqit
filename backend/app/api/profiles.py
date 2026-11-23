from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DB, require_permission
from app.api.errors import errors, guarded_commit
from app.db.enums import EventType, Permission
from app.db.models import PermissionRow, Profile, ProfilePermission, User
from app.services import audit, guard
from app.services.auth import AuthContext

router = APIRouter(tags=["profiles"])
CanManageProfiles = Annotated[AuthContext, Depends(require_permission(Permission.MANAGE_PROFILES))]
# Assigning a profile to a user needs the list too.
CanReadProfiles = Annotated[
    AuthContext,
    Depends(require_permission(Permission.MANAGE_PROFILES, Permission.MANAGE_USERS)),
]


class PermissionOut(BaseModel):
    code: str
    name: str
    description: str


class ProfileOut(BaseModel):
    id: int
    name: str
    description: str | None
    active: bool
    permissions: list[str]
    user_count: int
    created_at: datetime


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=200)
    permissions: list[Permission] = Field(default_factory=list)


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=200)
    active: bool | None = None
    permissions: list[Permission] | None = None


def _codes(profile: Profile) -> list[str]:
    return sorted(link.permission.code for link in profile.permission_links)


def _out(db: Session, profile: Profile) -> ProfileOut:
    users = db.execute(
        select(func.count()).select_from(User).where(User.profile_id == profile.id)
    ).scalar_one()
    return ProfileOut(
        id=profile.id,
        name=profile.name,
        description=profile.description,
        active=profile.active,
        permissions=_codes(profile),
        user_count=users,
        created_at=profile.created_at,
    )


def _clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "El nombre del perfil no puede estar vacío."
        )
    return cleaned


def _set_permissions(db: Session, profile: Profile, codes: set[str]) -> tuple[list, list]:
    current = {link.permission.code: link for link in profile.permission_links}
    added, removed = sorted(codes - current.keys()), sorted(current.keys() - codes)
    for code in removed:
        profile.permission_links.remove(current[code])
    if added:
        rows = db.execute(select(PermissionRow).where(PermissionRow.code.in_(added))).scalars()
        for row in rows:
            profile.permission_links.append(ProfilePermission(permission=row))
    return added, removed


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(ctx: CanManageProfiles, db: DB) -> list[PermissionOut]:
    """Catálogo fijo de permisos."""
    rows = db.execute(select(PermissionRow).order_by(PermissionRow.id)).scalars()
    return [PermissionOut(code=r.code, name=r.name, description=r.description) for r in rows]


@router.get("/profiles", response_model=list[ProfileOut])
def list_profiles(ctx: CanReadProfiles, db: DB) -> list[ProfileOut]:
    """Perfiles con sus permisos y la cantidad de usuarios."""
    rows = db.execute(select(Profile).order_by(Profile.id)).scalars()
    return [_out(db, p) for p in rows]


@router.post(
    "/profiles",
    response_model=ProfileOut,
    status_code=status.HTTP_201_CREATED,
    responses=errors(409),
)
def create_profile(
    body: ProfileCreate, request: Request, ctx: CanManageProfiles, db: DB
) -> ProfileOut:
    """Alta de perfil con sus permisos."""
    profile = Profile(name=_clean_name(body.name), description=body.description)
    db.add(profile)
    _set_permissions(db, profile, {p.value for p in body.permissions})
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ya existe un perfil con ese nombre."
        ) from exc
    audit.record(
        db,
        EventType.PROFILE_CREATED,
        user_id=ctx.user.id,
        request=request,
        detail={"idPerfil": profile.id, "nombrePerfil": profile.name, "permisos": _codes(profile)},
    )
    db.commit()
    return _out(db, profile)


@router.patch(
    "/profiles/{profile_id}",
    response_model=ProfileOut,
    responses=errors(404, 409),
)
def update_profile(
    profile_id: int, body: ProfileUpdate, request: Request, ctx: CanManageProfiles, db: DB
) -> ProfileOut:
    """Edita nombre y descripción, activa o desactiva, y reemplaza los permisos del perfil."""
    guard.lock(db)
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El perfil no existe.")
    base = {"idPerfil": profile.id, "nombrePerfil": profile.name}
    events: list[tuple[EventType, dict]] = []

    edits: dict[str, object] = {}
    if body.name is not None and _clean_name(body.name) != profile.name:
        edits["nombre"] = {"antes": profile.name, "despues": _clean_name(body.name)}
        profile.name = _clean_name(body.name)
    if "description" in body.model_fields_set and body.description != profile.description:
        edits["descripcion"] = {"antes": profile.description, "despues": body.description}
        profile.description = body.description
    if body.active is True and not profile.active:
        edits["activo"] = {"antes": False, "despues": True}
        profile.active = True
    if edits:
        events.append((EventType.PROFILE_UPDATED, {**base, "cambios": edits}))
    if body.permissions is not None:
        added, removed = _set_permissions(db, profile, {p.value for p in body.permissions})
        if added or removed:
            events.append(
                (
                    EventType.PROFILE_PERMISSIONS_CHANGED,
                    {**base, "agregados": added, "quitados": removed},
                )
            )
    if body.active is False and profile.active:
        profile.active = False
        events.append((EventType.PROFILE_DEACTIVATED, base))

    if events:
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ya existe un perfil con ese nombre."
            ) from exc
        for event_type, detail in events:
            audit.record(db, event_type, user_id=ctx.user.id, request=request, detail=detail)
        guarded_commit(db, request, ctx, {**base, "eventos": [e.value for e, _ in events]})
    db.refresh(profile)
    return _out(db, profile)
