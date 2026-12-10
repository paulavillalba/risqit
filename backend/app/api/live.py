"""Live prequential evaluation on the simulated stream (item 11): «Evaluación en vivo
(simulación)». The streamed flows' dataset label is used ONLY for these metrics."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.deps import DB, require_permission
from app.db.enums import ModelType, Permission
from app.services import live_eval as svc
from app.services.auth import AuthContext

router = APIRouter(prefix="/live-evaluation", tags=["soc"])
CanView = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_DASHBOARD))]


class LivePoint(BaseModel):
    index: int
    at: datetime
    f1_macro: float
    accuracy: float
    n: int


class LiveSeries(BaseModel):
    model_type: ModelType
    points: list[LivePoint]


class LiveMarker(BaseModel):
    at: datetime
    model_type: str
    version: str
    rollback: bool


class LiveEvaluation(BaseModel):
    window: int
    flows: int
    series: list[LiveSeries]
    markers: list[LiveMarker]


@router.get("", response_model=LiveEvaluation)
def live_evaluation(
    ctx: CanView,
    db: DB,
    window: Annotated[int, Query(ge=100, le=10_000)] = svc.DEFAULT_WINDOW,
) -> LiveEvaluation:
    """F1 macro y exactitud prequenciales (ventana deslizante, 1.000 flujos por defecto) de los
    modelos multiclase activos sobre el tráfico simulado, con las activaciones de modelos."""
    data = svc.series(db, window)
    first = min((pts[0].at for pts in data.values() if pts), default=None)
    return LiveEvaluation(
        window=window,
        flows=max((pts[-1].index for pts in data.values() if pts), default=0),
        series=[
            LiveSeries(model_type=t, points=[LivePoint(**p.__dict__) for p in pts])
            for t, pts in data.items()
        ],
        markers=[LiveMarker(**m.__dict__) for m in svc.markers(db, first)],
    )
