"""Estado del sistema."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB, require_permission
from app.db.enums import JobState, ModelType, Permission, Task
from app.db.models import (
    Classification,
    DatasetClassification,
    Model,
    Training,
    Worker,
)
from app.registry.store import ActiveModels, get_store
from app.services.auth import AuthContext

router = APIRouter(tags=["monitoring"])
CanViewStatus = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_SYSTEM_STATUS))]
Store = Annotated[ActiveModels, Depends(get_store)]
WORKER_ALIVE = timedelta(seconds=30)


class QueueStatus(BaseModel):
    pending: int
    running: int
    failed: int
    retried: int  # jobs that needed more than one attempt


class WorkerStatus(BaseModel):
    name: str
    type: str
    started_at: datetime
    last_heartbeat: datetime
    alive: bool


class LoadedModelStatus(BaseModel):
    model_type: ModelType
    task: Task
    version: str | None
    loaded: bool
    reason: str | None


class ModelTime(BaseModel):
    model_type: ModelType
    classifications: int
    mean_ms: float | None


class SystemStatus(BaseModel):
    generated_at: datetime
    queues: dict[str, QueueStatus]
    workers: list[WorkerStatus]
    models: list[LoadedModelStatus]
    times_last_24h: list[ModelTime]


def _queue(db, cls, state_col, attempts_col) -> QueueStatus:
    counts = dict(db.execute(select(state_col, func.count()).group_by(state_col)).all())
    retried = db.execute(select(func.count()).select_from(cls).where(attempts_col > 1)).scalar_one()
    return QueueStatus(
        pending=counts.get(JobState.PENDING, 0),
        running=counts.get(JobState.RUNNING, 0),
        failed=counts.get(JobState.FAILED, 0),
        retried=retried,
    )


@router.get("/system/status", response_model=SystemStatus)
def system_status(ctx: CanViewStatus, db: DB, store: Store) -> SystemStatus:
    """Colas, fallidos y reintentos, latido de los trabajadores, modelos cargados y tiempos
    medios por modelo en las últimas 24 h."""
    now = datetime.now(UTC)
    queues = {
        "clasificacion_qsvc": _queue(
            db, Classification, Classification.state, Classification.attempts
        ),
        "entrenamiento": _queue(db, Training, Training.state, Training.attempts),
        "clasificacion_conjunto": _queue(
            db, DatasetClassification, DatasetClassification.state, DatasetClassification.attempts
        ),
    }
    workers = [
        WorkerStatus(
            name=w.name,
            type=w.worker_type.value,
            started_at=w.started_at,
            last_heartbeat=w.heartbeat_at,
            alive=now - w.heartbeat_at <= WORKER_ALIVE,
        )
        for w in db.execute(select(Worker).order_by(Worker.name)).scalars()
    ]
    active = {
        (m.model_type, m.task): m.version
        for m in db.execute(select(Model).where(Model.active)).scalars()
    }
    models = []
    for task in Task:
        for model_type in (ModelType.RF, ModelType.XGB, ModelType.QSVC):
            loaded = store.get(model_type, task)
            models.append(
                LoadedModelStatus(
                    model_type=model_type,
                    task=task,
                    version=active.get((model_type, task)),
                    loaded=loaded is not None,
                    reason=store.unavailable.get((model_type, task)),
                )
            )
    times = db.execute(
        select(Model.model_type, func.count(), func.avg(Classification.time_ms))
        .join(Model, Model.id == Classification.model_id)
        .where(
            Classification.state == JobState.DONE,
            Classification.finished_at >= now - timedelta(hours=24),
        )
        .group_by(Model.model_type)
    ).all()
    by_type = {t: (n, avg) for t, n, avg in times}
    return SystemStatus(
        generated_at=now,
        queues=queues,
        workers=workers,
        models=models,
        times_last_24h=[
            ModelTime(
                model_type=t,
                classifications=by_type.get(t, (0, None))[0],
                mean_ms=by_type.get(t, (0, None))[1],
            )
            for t in (ModelType.RF, ModelType.XGB, ModelType.QSVC)
        ],
    )
