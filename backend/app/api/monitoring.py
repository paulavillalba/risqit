"""Simulación en vivo and Estado del sistema."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.config import setting_value
from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.api.schemas import ClassificationOut
from app.db.enums import FlowOrigin, JobState, ModelType, Permission, SettingKey, Task
from app.db.models import (
    Classification,
    ClassificationRequest,
    DatasetClassification,
    Model,
    Training,
    Worker,
)
from app.registry.store import ActiveModels, get_store
from app.services import classification as classify_svc
from app.services.audit import client_ip
from app.services.auth import AuthContext
from app.services.results import load_requests, to_out
from app.services.simulation import SimulationError, Simulator, get_simulator

router = APIRouter(tags=["monitoring"])
CanSimulate = Annotated[AuthContext, Depends(require_permission(Permission.RUN_SIMULATION))]
CanViewStatus = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_SYSTEM_STATUS))]
Store = Annotated[ActiveModels, Depends(get_store)]
Sim = Annotated[Simulator, Depends(get_simulator)]
WORKER_ALIVE = timedelta(seconds=30)


class SimulationStart(BaseModel):
    task: Task
    rate: float = Field(
        ge=1,
        description=(
            "Flujos por segundo: de 1 al máximo configurado (`simulacion_tasa_maxima`, "
            "SimulationStatus.max_rate: 20 por defecto, un administrador lo puede llevar hasta "
            "50). Por encima responde 422."
        ),
    )


class SimulationStatus(BaseModel):
    running: bool
    task: Task | None
    rate: float | None
    username: str | None
    started_at: datetime | None
    stopped_at: datetime | None
    flows: int
    first_request_id: int | None
    last_request_id: int | None
    stop_reason: str | None
    error: str | None
    max_rate: int


class FeedPage(BaseModel):
    items: list[ClassificationOut]
    last_id: int | None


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
    simulation_running: bool


def _status(db, sim: Simulator) -> SimulationStatus:
    s = sim.state
    username = None
    if s.user_id is not None:
        from app.db.models import User

        username = db.get(User, s.user_id).username
    return SimulationStatus(
        running=s.running,
        task=s.task,
        rate=s.rate,
        username=username,
        started_at=s.started_at,
        stopped_at=s.stopped_at,
        flows=s.flows,
        first_request_id=s.first_request_id,
        last_request_id=s.last_request_id,
        stop_reason=s.stop_reason,
        error=s.error,
        max_rate=setting_value(db, SettingKey.SIMULATION_MAX_RATE),
    )


@router.get("/simulation", response_model=SimulationStatus)
def simulation_status(ctx: CanSimulate, db: DB, sim: Sim) -> SimulationStatus:
    """Estado de la simulación en vivo."""
    return _status(db, sim)


@router.post("/simulation/start", response_model=SimulationStatus, responses=errors(409, 503))
def start_simulation(
    body: SimulationStart, request: Request, ctx: CanSimulate, db: DB, store: Store, sim: Sim
) -> SimulationStatus:
    """Reproduce el conjunto de prueba como tráfico entrante a la tasa elegida (genera alertas).
    Una sola simulación a la vez."""
    max_rate = setting_value(db, SettingKey.SIMULATION_MAX_RATE)
    if body.rate > max_rate:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"La tasa máxima es {max_rate} flujos por segundo.",
        )
    try:
        sim.start(store, body.task, body.rate, ctx.user.id, client_ip(request))
    except SimulationError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except classify_svc.ModelsUnavailableError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return _status(db, sim)


@router.post("/simulation/stop", response_model=SimulationStatus, responses=errors(409))
def stop_simulation(ctx: CanSimulate, db: DB, sim: Sim) -> SimulationStatus:
    """Detiene la simulación en curso."""
    try:
        sim.stop()
    except SimulationError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _status(db, sim)


@router.get("/simulation/feed", response_model=FeedPage)
def simulation_feed(
    ctx: CanSimulate,
    db: DB,
    after_id: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> FeedPage:
    """Flujos simulados posteriores a `after_id` (consulta periódica desde la interfaz)."""
    R = ClassificationRequest
    ids = (
        db.execute(
            select(R.id)
            .where(R.origin == FlowOrigin.SIMULATION, R.id > after_id)
            .order_by(R.id)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return FeedPage(items=to_out(db, load_requests(db, ids)), last_id=ids[-1] if ids else None)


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
def system_status(ctx: CanViewStatus, db: DB, store: Store, sim: Sim) -> SystemStatus:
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
        simulation_running=sim.state.running,
    )
