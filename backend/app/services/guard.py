"""Guard rail: there must always be at least one active user who can manage profiles
(docs/db-schema.md, section 4).

Service layer: every operation that could remove a profile manager takes the advisory lock
first, applies its change, flushes and counts. The deferred constraint triggers of the initial
migration (same lock key, SQLSTATE RQ001) are the database backstop.
"""

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.enums import Permission
from app.db.models import PermissionRow, Profile, ProfilePermission, User

GUARD_LOCK_KEY = 7_420_290_001  # same key as the migration's trigger function
GUARD_SQLSTATE = "RQ001"
LAST_MANAGER_MESSAGE = (
    "No se puede: quedaría sin ningún usuario activo que pueda gestionar perfiles."
)


class LastProfileManagerError(Exception):
    pass


def lock(db: Session) -> None:
    db.execute(select(func.pg_advisory_xact_lock(GUARD_LOCK_KEY)))


def count_profile_managers(db: Session) -> int:
    stmt = (
        select(func.count(func.distinct(User.id)))
        .join(Profile, Profile.id == User.profile_id)
        .join(ProfilePermission, ProfilePermission.profile_id == Profile.id)
        .join(PermissionRow, PermissionRow.id == ProfilePermission.permission_id)
        .where(User.active, Profile.active, PermissionRow.code == Permission.MANAGE_PROFILES.value)
    )
    return db.execute(stmt).scalar_one()


def ensure_managers_remain(db: Session) -> None:
    db.flush()
    if count_profile_managers(db) == 0:
        raise LastProfileManagerError(LAST_MANAGER_MESSAGE)


def is_guard_violation(exc: BaseException) -> bool:
    return isinstance(exc, DBAPIError) and getattr(exc.orig, "sqlstate", None) == GUARD_SQLSTATE
