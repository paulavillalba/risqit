from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB, require_permission
from app.db.enums import EventType, Permission
from app.db.models import AuditEvent, User
from app.services.auth import AuthContext

router = APIRouter(prefix="/audit", tags=["audit"])
CanViewAudit = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_AUDIT))]


class AuditEventOut(BaseModel):
    id: int
    user_id: int | None
    username: str | None
    type: EventType
    occurred_at: datetime
    ip: str | None
    detail: dict[str, Any]


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int
    page: int
    page_size: int


@router.get("", response_model=AuditPage)
def list_events(
    ctx: CanViewAudit,
    db: DB,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    user_id: int | None = None,
    type: EventType | None = None,  # noqa: A002 (query parameter name of the contract)
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditPage:
    """Registro de eventos, del más reciente al más viejo, filtrable y paginado."""
    filters = []
    if from_ is not None:
        filters.append(AuditEvent.occurred_at >= from_)
    if to is not None:
        filters.append(AuditEvent.occurred_at <= to)
    if user_id is not None:
        filters.append(AuditEvent.user_id == user_id)
    if type is not None:
        filters.append(AuditEvent.event_type == type)
    total = db.execute(select(func.count()).select_from(AuditEvent).where(*filters)).scalar_one()
    rows = db.execute(
        select(AuditEvent, User.username)
        .outerjoin(User, User.id == AuditEvent.user_id)
        .where(*filters)
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    items = [
        AuditEventOut(
            id=e.id,
            user_id=e.user_id,
            username=name,
            type=e.event_type,
            occurred_at=e.occurred_at,
            ip=str(e.ip) if e.ip else None,
            detail=e.detail,
        )
        for e, name in rows
    ]
    return AuditPage(items=items, total=total, page=page, page_size=page_size)
