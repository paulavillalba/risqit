"""Login, lockout and server-side sessions (RF-AUT-01, RF-AUT-02)."""

from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.enums import EventType, UserState
from app.db.models import PermissionRow, Profile, ProfilePermission, User, UserSession
from app.security import passwords, tokens
from app.security.constants import LOCKOUT_DURATION, MAX_FAILED_LOGINS, SESSION_IDLE_TIMEOUT
from app.services import audit


def now() -> datetime:
    return datetime.now(UTC)


def normalize_username(username: str) -> str:
    return username.strip().lower()


class AccountNotActiveError(Exception):
    """Correct credentials of a self-registered account that is not active (contract 3.1.0):
    the applicant may be told where the request stands, since they proved who they are."""

    def __init__(self, state: UserState) -> None:
        super().__init__(state.value)
        self.state = state


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: UserSession
    permissions: frozenset[str]


def permissions_of(db: Session, profile_id: int) -> frozenset[str]:
    """Permission codes granted by a profile; an inactive profile grants nothing."""
    stmt = (
        select(PermissionRow.code)
        .join(ProfilePermission, ProfilePermission.permission_id == PermissionRow.id)
        .join(Profile, Profile.id == ProfilePermission.profile_id)
        .where(Profile.id == profile_id, Profile.active)
    )
    return frozenset(db.execute(stmt).scalars())


def authenticate(db: Session, username: str, password: str, request: Request) -> str | None:
    """`username` is the username or the email. Return a new session token, or None with a
    generic failure (always audited); raises AccountNotActiveError for the right password of a
    pending or rejected account.

    The caller commits in every case: failed attempts and lockouts must be persisted.
    """
    # Contract 4.0.0: the username or the email (anything with "@"). Both find the same row,
    # so the failed-attempt counter and the lockout are per account whichever was typed.
    name = normalize_username(username)
    column = User.email if "@" in name else User.username
    user = db.execute(select(User).where(column == name).with_for_update()).scalar_one_or_none()
    current = now()

    if user is None:
        passwords.verify_password(None, password)  # same cost as an existing user
        audit.record(
            db,
            EventType.LOGIN_FAILED,
            user_id=None,
            request=request,
            detail={"nombreIntentado": name[:100], "motivo": "usuario_inexistente"},
        )
        return None

    if user.locked_until is not None and user.locked_until > current:
        passwords.verify_password(None, password)
        audit.record(
            db,
            EventType.LOGIN_FAILED,
            user_id=user.id,
            request=request,
            detail={"motivo": "bloqueado", "bloqueadoHasta": user.locked_until.isoformat()},
        )
        return None

    if not passwords.verify_password(user.password_hash, password):
        user.failed_attempts += 1
        audit.record(
            db,
            EventType.LOGIN_FAILED,
            user_id=user.id,
            request=request,
            detail={"motivo": "contrasena_incorrecta", "intentos": user.failed_attempts},
        )
        if user.failed_attempts >= MAX_FAILED_LOGINS:
            user.locked_until = current + LOCKOUT_DURATION
            user.failed_attempts = 0
            audit.record(
                db,
                EventType.USER_LOCKED,
                user_id=user.id,
                request=request,
                detail={"bloqueadoHasta": user.locked_until.isoformat()},
            )
        return None

    if user.state != UserState.ACTIVE:
        # Only after the password was verified: wrong credentials keep the generic message, so
        # the state of an account never shows without its password.
        user.failed_attempts = 0
        audit.record(
            db,
            EventType.LOGIN_FAILED,
            user_id=user.id,
            request=request,
            detail={
                "motivo": "pendiente_aprobacion"
                if user.state == UserState.PENDING
                else "registro_rechazado"
            },
        )
        raise AccountNotActiveError(user.state)

    if not user.active:
        audit.record(
            db,
            EventType.LOGIN_FAILED,
            user_id=user.id,
            request=request,
            detail={"motivo": "usuario_inactivo"},
        )
        return None

    user.failed_attempts = 0
    user.locked_until = None
    if user.password_hash and passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(password)
    return start_session(db, user, request)


def start_session(
    db: Session,
    user: User,
    request: Request | None,
    *,
    event: EventType = EventType.LOGIN,
    detail: dict | None = None,
) -> str:
    """Open a server-side session for an account already allowed to log in; audited."""
    current = now()
    token = tokens.new_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=tokens.token_hash(token),
            started_at=current,
            last_activity_at=current,
        )
    )
    audit.record(db, event, user_id=user.id, request=request, detail=detail)
    return token


def resolve_session(db: Session, token: str) -> AuthContext | None:
    """Valid, non-revoked, non-idle session of an active user; refreshes its activity."""
    row = db.execute(
        select(UserSession).where(
            UserSession.token_hash == tokens.token_hash(token),
            UserSession.revoked_at.is_(None),
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    current = now()
    if current - row.last_activity_at > SESSION_IDLE_TIMEOUT or not row.user.active:
        row.revoked_at = current
        return None
    row.last_activity_at = current
    return AuthContext(
        user=row.user, session=row, permissions=permissions_of(db, row.user.profile_id)
    )


def revoke_user_sessions(db: Session, user_id: int, *, keep_session_id: int | None = None) -> None:
    stmt = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep_session_id is not None:
        stmt = stmt.where(UserSession.id != keep_session_id)
    db.execute(stmt.values(revoked_at=now()))
