"""Alerts and triage (contract 5.0.0, RF-ALE-01..04): the console of the IDS.

The dataset label of the streamed flows never appears here: alerts, severity and verdicts come
only from the models' answers and the analyst.
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.api.schemas import ModelResult
from app.db.enums import (
    AlertState,
    EventType,
    JobState,
    ModelType,
    Permission,
    Severity,
    TrafficClass,
)
from app.db.models import (
    Alert,
    AlertFlow,
    AuditEvent,
    Classification,
    Model,
    PermissionRow,
    ProfilePermission,
    User,
)
from app.services import alerts as svc
from app.services.auth import AuthContext
from app.services.results import load_requests, to_out

router = APIRouter(prefix="/alerts", tags=["alerts"])
CanView = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_ALERTS))]
CanManage = Annotated[AuthContext, Depends(require_permission(Permission.MANAGE_ALERTS))]
MAX_FLOWS = 200  # flows listed in an alert's detail (the newest)
HISTORY_EVENTS = (
    EventType.ALERT_STATE_CHANGED,
    EventType.ALERT_ASSIGNED,
    EventType.ALERT_COMMENTED,
    EventType.FEEDBACK,
)


class UserRef(BaseModel):
    id: int
    username: str
    full_name: str | None


class AlertFlowOut(BaseModel):
    request_id: int
    stream_flow_id: int | None
    requested_at: datetime
    source_ip: str | None
    destination_ip: str | None
    destination_port: int | None
    protocol: str | None
    severity: Severity
    qsvc_pending: bool
    results: list[ModelResult]


class AlertOut(BaseModel):
    id: int
    created_at: datetime
    last_seen_at: datetime
    source_ip: str
    destination_ip: str | None  # of the flow that opened the alert
    stream_flow_id: int | None  # of the flow that opened the alert
    family: TrafficClass
    severity: Severity
    state: AlertState
    occurrences: int
    assignee: UserRef | None
    qsvc_pending: bool  # the QSVC has not answered for some flow of the alert yet
    results: list[ModelResult]  # the answers for the flow that opened the alert
    has_verdict: bool


class VerdictOut(BaseModel):
    true_class: TrafficClass
    comment: str | None
    user: UserRef
    recorded_at: datetime


class HistoryEntry(BaseModel):
    at: datetime
    event_type: EventType
    user: UserRef | None
    detail: dict[str, Any]


class AlertDetail(AlertOut):
    flows: list[AlertFlowOut]
    flows_total: int
    verdict: VerdictOut | None
    history: list[HistoryEntry]


class AlertPage(BaseModel):
    items: list[AlertOut]
    total: int
    page: int
    page_size: int


class StateChange(BaseModel):
    state: AlertState = Field(description="en_revision, nueva (devolver) o cerrada.")
    comment: str | None = Field(default=None, max_length=2000)


class AssignChange(BaseModel):
    user_id: int | None = Field(description="null quita la asignación.")


class VerdictIn(BaseModel):
    true_class: TrafficClass = Field(
        description="La clase real: Benigno (falso positivo) o una familia (confirmada)."
    )
    comment: str | None = Field(default=None, max_length=2000)


def _ref(user: User | None) -> UserRef | None:
    if user is None:
        return None
    return UserRef(id=user.id, username=user.username, full_name=user.full_name)


def _pending_qsvc_ids(db, request_ids: list[int]) -> set[int]:
    if not request_ids:
        return set()
    return set(
        db.execute(
            select(Classification.request_id)
            .join(Model, Model.id == Classification.model_id)
            .where(
                Classification.request_id.in_(request_ids),
                Model.model_type == ModelType.QSVC,
                Classification.state.in_([JobState.PENDING, JobState.RUNNING]),
            )
        ).scalars()
    )


def _alert_pending(db, alert_ids: list[int]) -> set[int]:
    if not alert_ids:
        return set()
    return set(
        db.execute(
            select(AlertFlow.alert_id)
            .join(Classification, Classification.request_id == AlertFlow.request_id)
            .join(Model, Model.id == Classification.model_id)
            .where(
                AlertFlow.alert_id.in_(alert_ids),
                Model.model_type == ModelType.QSVC,
                Classification.state.in_([JobState.PENDING, JobState.RUNNING]),
            )
        ).scalars()
    )


def _outs(db, alerts: list[Alert]) -> list[AlertOut]:
    firsts = {r.id: r for r in load_requests(db, [a.request_id for a in alerts])}
    first_out = {o.request_id: o for o in to_out(db, list(firsts.values()))}
    pending = _alert_pending(db, [a.id for a in alerts])
    out = []
    for a in alerts:
        first = first_out.get(a.request_id)
        out.append(
            AlertOut(
                id=a.id,
                created_at=a.created_at,
                last_seen_at=a.last_seen_at,
                source_ip=str(a.source_ip),
                destination_ip=first.destination_ip if first else None,
                stream_flow_id=first.stream_flow_id if first else None,
                family=a.family,
                severity=a.severity,
                state=a.state,
                occurrences=a.occurrences,
                assignee=_ref(a.assignee),
                qsvc_pending=a.id in pending,
                results=first.results if first else [],
                has_verdict=a.verdict is not None,
            )
        )
    return out


def _get(db, alert_id: int, *, lock: bool = False) -> Alert:
    stmt = select(Alert).where(Alert.id == alert_id).execution_options(populate_existing=True)
    if lock:
        stmt = stmt.with_for_update(of=Alert)
    alert = db.execute(stmt).unique().scalar_one_or_none()
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La alerta no existe.")
    return alert


def _detail(db, alert: Alert) -> AlertDetail:
    (base,) = _outs(db, [alert])
    total = db.execute(
        select(func.count()).select_from(AlertFlow).where(AlertFlow.alert_id == alert.id)
    ).scalar_one()
    links = (
        db.execute(
            select(AlertFlow)
            .where(AlertFlow.alert_id == alert.id)
            .order_by(AlertFlow.id.desc())
            .limit(MAX_FLOWS)
        )
        .scalars()
        .all()
    )
    requests = {
        o.request_id: o for o in to_out(db, load_requests(db, [k.request_id for k in links]))
    }
    pending = _pending_qsvc_ids(db, [k.request_id for k in links])
    flows = [
        AlertFlowOut(
            request_id=k.request_id,
            stream_flow_id=requests[k.request_id].stream_flow_id,
            requested_at=requests[k.request_id].requested_at,
            source_ip=requests[k.request_id].source_ip,
            destination_ip=requests[k.request_id].destination_ip,
            destination_port=requests[k.request_id].destination_port,
            protocol=requests[k.request_id].protocol,
            severity=k.severity,
            qsvc_pending=k.request_id in pending,
            results=requests[k.request_id].results,
        )
        for k in links
        if k.request_id in requests
    ]
    events = (
        db.execute(
            select(AuditEvent)
            .where(
                AuditEvent.event_type.in_(HISTORY_EVENTS),
                AuditEvent.detail["idAlerta"].as_integer() == alert.id,
            )
            .order_by(AuditEvent.occurred_at, AuditEvent.id)
        )
        .scalars()
        .all()
    )
    users = {
        u.id: u
        for u in db.execute(
            select(User).where(User.id.in_({e.user_id for e in events if e.user_id}))
        ).scalars()
    }
    verdict = alert.verdict
    return AlertDetail(
        **base.model_dump(),
        flows=flows,
        flows_total=total,
        verdict=(
            VerdictOut(
                true_class=verdict.true_class,
                comment=verdict.comment,
                user=_ref(verdict.user),
                recorded_at=verdict.recorded_at,
            )
            if verdict
            else None
        ),
        history=[
            HistoryEntry(
                at=e.occurred_at,
                event_type=e.event_type,
                user=_ref(users.get(e.user_id)),
                detail={k: v for k, v in e.detail.items() if k != "idAlerta"},
            )
            for e in events
        ],
    )


FromQ = Annotated[datetime | None, Query(alias="from")]


@router.get("", response_model=AlertPage)
def list_alerts(
    ctx: CanView,
    db: DB,
    state: Annotated[list[AlertState] | None, Query()] = None,
    severity: Annotated[list[Severity] | None, Query()] = None,
    family: TrafficClass | None = None,
    assignee_id: int | None = None,
    unassigned: bool | None = None,
    mine: bool | None = None,
    source_ip: str | None = None,
    from_: FromQ = None,
    to: datetime | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AlertPage:
    """Alertas, de la más reciente a la más vieja. `state` y `severity` aceptan varios valores;
    `mine=true` deja las asignadas a quien consulta y `unassigned=true` las sin asignar."""
    filters = []
    if state:
        filters.append(Alert.state.in_(state))
    if severity:
        filters.append(Alert.severity.in_(severity))
    if family is not None:
        filters.append(Alert.family == family)
    if assignee_id is not None:
        filters.append(Alert.assignee_id == assignee_id)
    if mine:
        filters.append(Alert.assignee_id == ctx.user.id)
    if unassigned:
        filters.append(Alert.assignee_id.is_(None))
    if source_ip:
        filters.append(func.host(Alert.source_ip) == source_ip.strip())
    if from_ is not None:
        filters.append(Alert.last_seen_at >= from_)
    if to is not None:
        filters.append(Alert.created_at <= to)
    total = db.execute(select(func.count()).select_from(Alert).where(*filters)).scalar_one()
    rows = (
        db.execute(
            select(Alert)
            .where(*filters)
            .options(selectinload(Alert.verdict))
            .order_by(Alert.last_seen_at.desc(), Alert.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .scalars()
        .all()
    )
    return AlertPage(items=_outs(db, list(rows)), total=total, page=page, page_size=page_size)


@router.get("/assignees", response_model=list[UserRef])
def assignees(ctx: CanManage, db: DB) -> list[UserRef]:
    """Usuarios activos que pueden atender alertas (para asignarlas)."""
    can_manage = (
        select(ProfilePermission.profile_id)
        .join(PermissionRow, PermissionRow.id == ProfilePermission.permission_id)
        .where(PermissionRow.code == Permission.MANAGE_ALERTS.value)
    )
    users = db.execute(
        select(User).where(User.active, User.profile_id.in_(can_manage)).order_by(User.username)
    ).scalars()
    return [_ref(u) for u in users.unique()]


@router.get("/{alert_id}", response_model=AlertDetail, responses=errors(404))
def get_alert(alert_id: int, ctx: CanView, db: DB) -> AlertDetail:
    """Detalle: los flujos agrupados (con la respuesta de cada modelo), el veredicto y el
    historial de la alerta."""
    return _detail(db, _get(db, alert_id))


@router.post("/{alert_id}/state", response_model=AlertDetail, responses=errors(404, 409, 422))
def change_state(
    alert_id: int, body: StateChange, request: Request, ctx: CanManage, db: DB
) -> AlertDetail:
    """Cambia el estado: tomarla (en_revision), devolverla (nueva) o cerrarla (cerrada, solo
    después del veredicto). Confirmar o descartar se hace con el veredicto."""
    alert = _get(db, alert_id, lock=True)
    try:
        svc.change_state(db, alert, body.state, actor=ctx.user, http=request, comment=body.comment)
    except svc.AlertRuleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except svc.AlertConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _detail(db, _get(db, alert_id))


@router.post("/{alert_id}/assign", response_model=AlertDetail, responses=errors(404, 409, 422))
def assign(
    alert_id: int, body: AssignChange, request: Request, ctx: CanManage, db: DB
) -> AlertDetail:
    """Asigna la alerta a un usuario que pueda atender alertas (o quita la asignación)."""
    alert = _get(db, alert_id, lock=True)
    user = None
    if body.user_id is not None:
        user = db.get(User, body.user_id)
        allowed = {u.id for u in assignees(ctx, db)}
        if user is None or user.id not in allowed:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Solo se puede asignar a un usuario activo que pueda atender alertas.",
            )
    try:
        svc.assign(db, alert, user, actor=ctx.user, http=request)
    except svc.AlertConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _detail(db, _get(db, alert_id))


@router.post("/{alert_id}/verdict", response_model=AlertDetail, responses=errors(404, 409, 422))
def verdict(
    alert_id: int, body: VerdictIn, request: Request, ctx: CanManage, db: DB
) -> AlertDetail:
    """Registra el veredicto (la clase real y un comentario): Benigno pasa la alerta a falso
    positivo y una familia, a confirmada. Cada flujo de la alerta queda como ejemplo
    etiquetado para el reentrenamiento."""
    alert = _get(db, alert_id, lock=True)
    try:
        svc.record_verdict(db, alert, body.true_class, body.comment, actor=ctx.user, http=request)
    except svc.AlertRuleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except svc.AlertConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.commit()
    return _detail(db, _get(db, alert_id))
