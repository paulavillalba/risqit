"""Commit helper for operations covered by the profile-manager guard rail."""

from typing import Any

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db.enums import EventType
from app.services import audit, guard
from app.services.auth import AuthContext


def guarded_commit(db: Session, request: Request, ctx: AuthContext, detail: dict[str, Any]) -> None:
    """Check the guard rail in the service, commit, and turn a violation (service or the
    database backstop) into a 409 that is itself audited."""
    try:
        guard.ensure_managers_remain(db)
        db.commit()
    except Exception as exc:
        if not (isinstance(exc, guard.LastProfileManagerError) or guard.is_guard_violation(exc)):
            raise
        db.rollback()
        audit.record(
            db,
            EventType.ACCESS_DENIED,
            user_id=ctx.user.id,
            request=request,
            detail={"motivo": "ultimo_gestor_perfiles", "intento": detail},
        )
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, guard.LAST_MANAGER_MESSAGE) from exc
