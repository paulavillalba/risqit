"""The IDS sensor control and the SOC dashboard (contract 5.0.0, RF-SIM-01, RF-PAN-01)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import Integer, case, func, select

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.config import get_settings
from app.db.enums import (
    OPEN_ALERT_STATES,
    AlertState,
    FlowOrigin,
    JobState,
    ModelType,
    Permission,
    SettingKey,
    Severity,
)
from app.db.models import Alert, AlertFlow, Classification, ClassificationRequest, Model
from app.registry.store import ActiveModels, get_store
from app.sensor.stream import StreamUnavailableError, peek
from app.services import audit as audit_service
from app.services import classification as classification_svc
from app.services.alerts import setting
from app.services.auth import AuthContext
from app.services.simulation import SimulationError, Simulator, get_simulator

router = APIRouter(tags=["soc"])
CanView = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_DASHBOARD))]
CanControl = Annotated[AuthContext, Depends(require_permission(Permission.CONTROL_SIMULATION))]
Store = Annotated[ActiveModels, Depends(get_store)]
Sim = Annotated[Simulator, Depends(get_simulator)]
DEFAULT_MAX_RATE = 5


class SimulationOut(BaseModel):
    running: bool
    rate: float | None
    max_rate: float
    started_at: datetime | None
    stopped_at: datetime | None
    flows: int = Field(description="Flujos procesados desde el último inicio.")
    alerts: int = Field(description="Flujos del último inicio que generaron o sumaron una alerta.")
    position: int = Field(description="Próximo flujo del tráfico simulado (orden fijo).")
    stream_size: int | None
    synthetic: bool = Field(
        description="true si el tráfico es sintético (pruebas), no del conjunto CIC-IDS2017."
    )
    stop_reason: str | None
    error: str | None
    qsvc_pending: int = Field(description="Flujos del tráfico simulado con el QSVC pendiente.")
    flows_total: int = Field(description="Flujos del tráfico simulado guardados en la base.")


class SimulationStart(BaseModel):
    rate: float = Field(gt=0, description="Flujos por segundo (hasta simulacion_tasa_maxima).")


def _max_rate(db) -> float:
    return float(setting(db, SettingKey.SIMULATION_MAX_RATE, DEFAULT_MAX_RATE))


def _sim_out(db, sim: Simulator) -> SimulationOut:
    s = sim.state
    pending = db.execute(
        select(func.count(func.distinct(Classification.request_id)))
        .join(ClassificationRequest, ClassificationRequest.id == Classification.request_id)
        .join(Model, Model.id == Classification.model_id)
        .where(
            ClassificationRequest.origin == FlowOrigin.SENSOR,
            Model.model_type == ModelType.QSVC,
            Classification.state.in_([JobState.PENDING, JobState.RUNNING]),
        )
    ).scalar_one()
    total = db.execute(
        select(func.count())
        .select_from(ClassificationRequest)
        .where(ClassificationRequest.origin == FlowOrigin.SENSOR)
    ).scalar_one()
    synthetic, size = s.synthetic, s.stream_size
    if size is None:  # never started in this process: what the manifest says
        manifest = peek(Path(get_settings().stream_dir))
        if manifest is not None:
            synthetic = bool(manifest.get("synthetic", False))
            size = int(manifest["rows"]) if isinstance(manifest.get("rows"), int) else None
    return SimulationOut(
        running=s.running,
        rate=s.rate,
        max_rate=_max_rate(db),
        started_at=s.started_at,
        stopped_at=s.stopped_at,
        flows=s.flows,
        alerts=s.alerts,
        position=s.position,
        stream_size=size,
        synthetic=synthetic,
        stop_reason=s.stop_reason,
        error=s.error,
        qsvc_pending=pending,
        flows_total=total,
    )


@router.get("/simulation", response_model=SimulationOut)
def get_simulation(ctx: CanView, db: DB, sim: Sim) -> SimulationOut:
    """Estado del tráfico simulado (sensor)."""
    return _sim_out(db, sim)


@router.post("/simulation/start", response_model=SimulationOut, responses=errors(409, 422, 503))
def start_simulation(
    body: SimulationStart, request: Request, ctx: CanControl, db: DB, store: Store, sim: Sim
) -> SimulationOut:
    """Inicia el tráfico simulado a la tasa indicada. Cada flujo lo clasifican los tres modelos
    activos multiclase; las alertas salen solo de sus respuestas."""
    if body.rate > _max_rate(db):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"La tasa máxima es {_max_rate(db):g} flujos por segundo.",
        )
    try:
        sim.start(store, body.rate, ctx.user.id, audit_service.client_ip(request))
    except SimulationError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except (classification_svc.ModelsUnavailableError, StreamUnavailableError) as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return _sim_out(db, sim)


@router.post("/simulation/stop", response_model=SimulationOut, responses=errors(409))
def stop_simulation(ctx: CanControl, db: DB, sim: Sim) -> SimulationOut:
    """Detiene el tráfico simulado (las clasificaciones del QSVC en cola se completan igual)."""
    try:
        sim.stop(ctx.user.id)
    except SimulationError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _sim_out(db, sim)


# --- SOC dashboard ---------------------------------------------------------------------------


class Bucket(BaseModel):
    start: datetime
    critica: int = 0
    alta: int = 0
    media: int = 0
    baja: int = 0


class CountBy(BaseModel):
    key: str
    count: int


class SourceCount(BaseModel):
    source_ip: str
    alerts: int
    occurrences: int


class SocSummary(BaseModel):
    since: datetime
    bucket_minutes: int
    open_by_severity: dict[Severity, int]
    by_state: dict[AlertState, int]
    by_family: list[CountBy]
    over_time: list[Bucket]
    top_sources: list[SourceCount]
    flows: int = Field(description="Flujos del tráfico simulado en el período.")
    flows_with_alert: int
    agreement_rate: float | None = Field(
        description="Proporción de flujos del período en los que los tres modelos predijeron "
        "la misma clase (entre los que ya tienen las tres respuestas)."
    )
    agreement_flows: int = Field(description="Flujos con las tres respuestas en el período.")
    simulation: SimulationOut


@router.get("/soc/summary", response_model=SocSummary)
def soc_summary(
    ctx: CanView,
    db: DB,
    sim: Sim,
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> SocSummary:
    """Panel de operaciones: alertas abiertas por severidad, alertas en el tiempo, por familia y
    por estado, acuerdo entre modelos, orígenes simulados con más alertas y la simulación."""
    since = datetime.now(UTC) - timedelta(hours=hours)
    bucket_minutes = max(5, hours * 60 // 24)
    open_counts = dict(
        db.execute(
            select(Alert.severity, func.count())
            .where(Alert.state.in_(OPEN_ALERT_STATES))
            .group_by(Alert.severity)
        ).all()
    )
    state_counts = dict(
        db.execute(
            select(Alert.state, func.count())
            .where(Alert.last_seen_at >= since)
            .group_by(Alert.state)
        ).all()
    )
    families = db.execute(
        select(Alert.family, func.count())
        .where(Alert.created_at >= since)
        .group_by(Alert.family)
        .order_by(func.count().desc())
    ).all()
    epoch = func.extract("epoch", Alert.created_at)
    slot = func.floor((epoch - since.timestamp()) / (bucket_minutes * 60)).cast(Integer)
    rows = db.execute(
        select(slot, Alert.severity, func.count())
        .where(Alert.created_at >= since)
        .group_by(slot, Alert.severity)
    ).all()
    n_buckets = -(-hours * 60 // bucket_minutes)
    buckets = [
        Bucket(start=since + timedelta(minutes=i * bucket_minutes)) for i in range(n_buckets)
    ]
    for i, sev, count in rows:
        if 0 <= i < n_buckets:
            setattr(buckets[i], sev.value, count)
    sources = db.execute(
        select(
            func.host(Alert.source_ip),
            func.count(),
            func.coalesce(func.sum(Alert.occurrences), 0),
        )
        .where(Alert.created_at >= since)
        .group_by(Alert.source_ip)
        .order_by(func.count().desc(), func.sum(Alert.occurrences).desc())
        .limit(5)
    ).all()
    R = ClassificationRequest
    flows = db.execute(
        select(func.count())
        .select_from(R)
        .where(R.origin == FlowOrigin.SENSOR, R.requested_at >= since)
    ).scalar_one()
    with_alert = db.execute(
        select(func.count())
        .select_from(AlertFlow)
        .join(R, R.id == AlertFlow.request_id)
        .where(R.requested_at >= since)
    ).scalar_one()
    per_request = (
        select(
            Classification.request_id.label("rid"),
            func.count().label("done"),
            func.count(func.distinct(Classification.predicted_class)).label("classes"),
        )
        .join(R, R.id == Classification.request_id)
        .where(
            R.origin == FlowOrigin.SENSOR,
            R.requested_at >= since,
            Classification.state == JobState.DONE,
        )
        .group_by(Classification.request_id)
        .subquery()
    )
    agree_row = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(case((per_request.c.classes == 1, 1), else_=0)), 0),
        ).where(per_request.c.done == 3)
    ).one()
    complete, agree = int(agree_row[0]), int(agree_row[1])
    return SocSummary(
        since=since,
        bucket_minutes=bucket_minutes,
        open_by_severity={s: int(open_counts.get(s, 0)) for s in Severity},
        by_state={s: int(state_counts.get(s, 0)) for s in AlertState},
        by_family=[CountBy(key=f.value, count=c) for f, c in families],
        over_time=buckets,
        top_sources=[SourceCount(source_ip=ip, alerts=a, occurrences=o) for ip, a, o in sources],
        flows=flows,
        flows_with_alert=with_alert,
        agreement_rate=(agree / complete) if complete else None,
        agreement_flows=complete,
        simulation=_sim_out(db, sim),
    )
