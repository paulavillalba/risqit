"""Retraining with the analysts' verdicts (item 9, migration 0013): administrators only.

The new models are registered inactive and compared on the common test set with the active
ones; activating one is the usual model switch (PUT /api/config/active), audited.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.db.enums import EventType, JobState, ModelType, Permission, Task
from app.db.models import Model, Retraining
from app.services import audit
from app.services import retraining as svc
from app.services.auth import AuthContext

router = APIRouter(prefix="/retraining", tags=["retraining"])
CanRetrain = Annotated[AuthContext, Depends(require_permission(Permission.EDIT_SETTINGS))]


class Readiness(BaseModel):
    min_verdicts: int
    verdicts: int
    verdict_flows: int
    condition: str | None
    base_rows: int | None
    estimate_classic_s: float | None
    estimate_qsvc_s: float | None
    can_start: bool
    reasons: list[str]


class RetrainingScores(BaseModel):
    version: str
    f1_macro: float | None
    accuracy: float | None
    recall_macro: float | None


class RetrainedModel(BaseModel):
    model_type: ModelType
    display_name: str
    new: RetrainingScores
    active: RetrainingScores | None  # the active model of that algorithm today
    is_active: bool
    activated_at: datetime | None


class RetrainingOut(BaseModel):
    id: int
    state: JobState
    classic_only: bool
    verdicts: int
    verdict_flows: int
    base_rows: int | None
    condition: str
    estimate_s: float | None
    error: str | None
    username: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    models: list[RetrainedModel]


class RetrainingList(BaseModel):
    readiness: Readiness
    items: list[RetrainingOut]


class RetrainingCreate(BaseModel):
    classic_only: bool = False


def _scores(m: Model) -> RetrainingScores:
    metrics = (m.manifest.get("test") or {}).get("metrics") or {}
    return RetrainingScores(
        version=m.version,
        f1_macro=metrics.get("f1_macro"),
        accuracy=metrics.get("accuracy"),
        recall_macro=metrics.get("recall_macro"),
    )


def _readiness(db) -> Readiness:
    r = svc.readiness(db)
    return Readiness(
        min_verdicts=svc.MIN_VERDICTS,
        verdicts=r.verdicts,
        verdict_flows=r.verdict_flows,
        condition=r.condition,
        base_rows=r.base_rows,
        estimate_classic_s=r.estimate_classic_s,
        estimate_qsvc_s=r.estimate_qsvc_s,
        can_start=not r.reasons,
        reasons=r.reasons,
    )


def _out(job: Retraining, active: dict[ModelType, Model]) -> RetrainingOut:
    return RetrainingOut(
        id=job.id,
        state=job.state,
        classic_only=job.classic_only,
        verdicts=job.verdicts,
        verdict_flows=job.verdict_flows,
        base_rows=job.base_rows,
        condition=job.condition,
        estimate_s=job.estimate_s,
        error=job.error,
        username=job.user.username,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        models=[
            RetrainedModel(
                model_type=m.model_type,
                display_name=m.manifest.get("display_name", m.model_type.value),
                new=_scores(m),
                active=_scores(active[m.model_type]) if m.model_type in active else None,
                is_active=m.active,
                activated_at=m.activated_at,
            )
            for m in job.models
        ],
    )


@router.get("", response_model=RetrainingList)
def list_retrainings(ctx: CanRetrain, db: DB) -> RetrainingList:
    """Reentrenamientos con los veredictos y si se puede lanzar uno nuevo (con la estimación)."""
    jobs = (
        db.execute(
            select(Retraining)
            .options(selectinload(Retraining.models))
            .order_by(Retraining.id.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    active = {
        m.model_type: m
        for m in db.execute(
            select(Model).where(Model.active, Model.task == Task.MULTICLASS)
        ).scalars()
    }
    return RetrainingList(readiness=_readiness(db), items=[_out(j, active) for j in jobs])


@router.post(
    "",
    response_model=RetrainingOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses=errors(409),
)
def create_retraining(
    body: RetrainingCreate, request: Request, ctx: CanRetrain, db: DB
) -> RetrainingOut:
    """Lanza un reentrenamiento (≥ 20 veredictos): submuestra de referencia + flujos con
    veredicto; nunca el conjunto de prueba común."""
    try:
        job = svc.create(db, ctx.user.id, body.classic_only)
    except svc.RetrainingError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    audit.record(
        db,
        EventType.TRAINING_CREATED,
        user_id=ctx.user.id,
        request=request,
        detail={
            "idReentrenamiento": job.id,
            "soloClasicos": job.classic_only,
            "veredictos": job.verdicts,
            "flujosVeredicto": job.verdict_flows,
            "condicion": job.condition,
        },
    )
    db.commit()
    db.refresh(job)
    return _out(job, {})
