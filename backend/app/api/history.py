from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import exists, func, select

from app.api.deps import DB, require_permission
from app.api.schemas import ClassificationOut
from app.db.enums import FlowOrigin, ModelType, Permission, TrafficClass
from app.db.models import Classification, ClassificationRequest, Model
from app.services.auth import AuthContext
from app.services.results import load_requests, to_out

router = APIRouter(prefix="/history", tags=["history"])
CanViewHistory = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_HISTORY))]


class HistoryPage(BaseModel):
    items: list[ClassificationOut]
    total: int
    page: int
    page_size: int


@router.get("", response_model=HistoryPage)
def history(
    ctx: CanViewHistory,
    db: DB,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    model: ModelType | None = None,
    origin: FlowOrigin | None = None,
    label: TrafficClass | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> HistoryPage:
    """Historial de solicitudes, de la más reciente a la más vieja.

    `model` y `label` filtran por resultado: solicitudes en las que ese modelo (o cualquiera,
    si no se indica) predijo esa clase."""
    R = ClassificationRequest
    filters = []
    if from_ is not None:
        filters.append(R.requested_at >= from_)
    if to is not None:
        filters.append(R.requested_at <= to)
    if origin is not None:
        filters.append(R.origin == origin)
    if model is not None or label is not None:
        cond = [Classification.request_id == R.id]
        if model is not None:
            cond += [Classification.model_id == Model.id, Model.model_type == model]
        if label is not None:
            cond.append(Classification.predicted_class == label)
        sub = select(Classification.id).where(*cond)
        if model is not None:
            sub = sub.join(Model, Model.id == Classification.model_id)
        filters.append(exists(sub))
    total = db.execute(select(func.count()).select_from(R).where(*filters)).scalar_one()
    ids = (
        db.execute(
            select(R.id)
            .where(*filters)
            .order_by(R.requested_at.desc(), R.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
        .scalars()
        .all()
    )
    return HistoryPage(
        items=to_out(db, load_requests(db, ids)), total=total, page=page, page_size=page_size
    )
