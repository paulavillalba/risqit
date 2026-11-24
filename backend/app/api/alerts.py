"""Alertas (monitoring): list, detail, assignment, state with verdict, comments, CSV export."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.api.schemas import ClassificationOut
from app.db.enums import AlertState, EventType, Permission, Severity, TrafficClass
from app.db.models import Alert, AlertComment, User
from app.services import alerts as svc
from app.services import audit
from app.services.auth import AuthContext, permissions_of
from app.services.export import (
    ALERT_STATE,
    CSV_RESPONSE,
    ORIGIN,
    PDF_RESPONSE,
    SEVERITY,
    TASK,
    Report,
    actor_name,
    csv_report,
    filters_text,
    label,
    pdf_report,
)
from app.services.results import load_requests, to_out

router = APIRouter(prefix="/alerts", tags=["alerts"])
CanView = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_ALERTS))]
CanManage = Annotated[AuthContext, Depends(require_permission(Permission.MANAGE_ALERTS))]
EXPORT_LIMIT = 50_000


class UserRef(BaseModel):
    id: int
    username: str


class AlertOut(BaseModel):
    id: int
    state: AlertState
    severity: Severity
    assignee: UserRef | None
    created_at: datetime
    closed_at: datetime | None
    comments: int
    request: ClassificationOut


class AlertPage(BaseModel):
    items: list[AlertOut]
    total: int
    page: int
    page_size: int


class CommentOut(BaseModel):
    id: int
    username: str
    text: str
    created_at: datetime


class AlertDetail(AlertOut):
    comment_history: list[CommentOut]


class AlertUpdate(BaseModel):
    state: AlertState | None = None
    assignee_id: int | None = Field(default=None, description="0 para quitar la asignación")
    verdict_class: TrafficClass | None = Field(
        default=None,
        description="Clase real al confirmar (obligatoria) o falso positivo (Benigno, implícita)",
    )


class CommentCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _filters(state, severity, assignee_id, from_, to):
    f = []
    if state is not None:
        f.append(Alert.state == state)
    if severity is not None:
        f.append(svc.severity_expr() == severity.value)
    if assignee_id is not None:
        f.append(Alert.assignee_id == assignee_id)
    if from_ is not None:
        f.append(Alert.created_at >= from_)
    if to is not None:
        f.append(Alert.created_at <= to)
    return f


def _build(db, rows) -> list[AlertOut]:
    requests = {
        r.request_id: r for r in to_out(db, load_requests(db, [a.request_id for a, *_ in rows]))
    }
    users = dict(
        db.execute(
            select(User.id, User.username).where(
                User.id.in_({a.assignee_id for a, *_ in rows if a.assignee_id})
            )
        ).all()
    )
    return [
        AlertOut(
            id=a.id,
            state=a.state,
            severity=Severity(sev),
            created_at=a.created_at,
            closed_at=a.closed_at,
            comments=n,
            assignee=UserRef(id=a.assignee_id, username=users.get(a.assignee_id, ""))
            if a.assignee_id
            else None,
            request=requests[a.request_id],
        )
        for a, sev, n in rows
    ]


def _get(db, alert_id: int) -> Alert:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La alerta no existe.")
    return alert


def _detail(db, alert: Alert) -> AlertDetail:
    row = db.execute(
        select(Alert, svc.severity_expr(), svc.comment_count_expr()).where(Alert.id == alert.id)
    ).one()
    base = _build(db, [row])[0]
    comments = db.execute(
        select(AlertComment, User.username)
        .join(User, User.id == AlertComment.user_id)
        .where(AlertComment.alert_id == alert.id)
        .order_by(AlertComment.id)
    ).all()
    return AlertDetail(
        **base.model_dump(),
        comment_history=[
            CommentOut(id=c.id, username=u, text=c.text, created_at=c.created_at)
            for c, u in comments
        ],
    )


@router.get("", response_model=AlertPage)
def list_alerts(
    ctx: CanView,
    db: DB,
    state: AlertState | None = None,
    severity: Severity | None = None,
    assignee_id: int | None = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AlertPage:
    """Alertas, de la más nueva a la más vieja, con su severidad calculada."""
    f = _filters(state, severity, assignee_id, from_, to)
    total = db.execute(select(func.count()).select_from(Alert).where(*f)).scalar_one()
    rows = db.execute(
        select(Alert, svc.severity_expr(), svc.comment_count_expr())
        .where(*f)
        .order_by(Alert.created_at.desc(), Alert.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return AlertPage(items=_build(db, rows), total=total, page=page, page_size=page_size)


@router.get("/assignees", response_model=list[UserRef])
def assignees(ctx: CanManage, db: DB) -> list[UserRef]:
    """Usuarios activos a los que se les puede asignar una alerta (con "gestionar alertas")."""
    users = db.execute(select(User).where(User.active).order_by(User.username)).scalars()
    return [
        UserRef(id=u.id, username=u.username)
        for u in users
        if Permission.MANAGE_ALERTS.value in permissions_of(db, u.profile_id)
    ]


def _alerts_report(db, state, severity, assignee_id, from_, to) -> Report:
    f = _filters(state, severity, assignee_id, from_, to)
    rows = db.execute(
        select(Alert, svc.severity_expr(), svc.comment_count_expr())
        .where(*f)
        .order_by(Alert.id)
        .limit(EXPORT_LIMIT)
    ).all()
    out = []
    for a in _build(db, rows) if rows else []:
        preds = {
            m.model_type.value: m.predicted_class.value if m.predicted_class else None
            for m in a.request.results
        }
        out.append(
            [
                a.id,
                a.created_at,
                label(SEVERITY, a.severity),
                label(ALERT_STATE, a.state),
                a.assignee.username if a.assignee else None,
                a.request.request_id,
                label(ORIGIN, a.request.origin),
                label(TASK, a.request.task),
                a.request.test_flow_id,
                a.request.true_label.value if a.request.true_label else None,
                preds.get("rf"),
                preds.get("xgb"),
                preds.get("qsvc"),
                a.request.verdict.true_class.value if a.request.verdict else None,
                a.closed_at,
                a.comments,
            ]
        )
    assignee = db.get(User, assignee_id) if assignee_id else None
    return Report(
        name="alertas",
        title="Alertas",
        columns=[
            "Alerta",
            "Fecha",
            "Severidad",
            "Estado",
            "Asignada a",
            "Solicitud",
            "Origen",
            "Tarea",
            "Flujo de prueba",
            "Etiqueta real",
            "Clase RF",
            "Clase XGBoost",
            "Clase QSVC",
            "Veredicto",
            "Fecha de cierre",
            "Comentarios",
        ],
        rows=out,
        filters=filters_text(
            [
                ("Estado", label(ALERT_STATE, state)),
                ("Severidad", label(SEVERITY, severity)),
                ("Asignada a", assignee.username if assignee else None),
                ("Desde", from_),
                ("Hasta", to),
            ]
        ),
        audit_filters={"estado": state, "severidad": severity, "asignada": assignee_id},
        notes=["Severidad: alta si los 3 modelos marcan ataque, media si son 2, baja si es 1."],
    )


@router.get("/export.csv", response_class=Response, responses=CSV_RESPONSE)
def export_alerts(
    request: Request,
    ctx: CanView,
    db: DB,
    state: AlertState | None = None,
    severity: Severity | None = None,
    assignee_id: int | None = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
):
    """Alertas filtradas en CSV para Excel."""
    report = _alerts_report(db, state, severity, assignee_id, from_, to)
    return csv_report(db, report, actor=ctx.user.id, http=request)


@router.get("/export.pdf", response_class=Response, responses=PDF_RESPONSE)
def export_alerts_pdf(
    request: Request,
    ctx: CanView,
    db: DB,
    state: AlertState | None = None,
    severity: Severity | None = None,
    assignee_id: int | None = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
):
    """Alertas filtradas en PDF."""
    report = _alerts_report(db, state, severity, assignee_id, from_, to)
    return pdf_report(db, report, actor=ctx.user.id, actor_name=actor_name(ctx.user), http=request)


@router.get("/{alert_id}", response_model=AlertDetail, responses=errors(404))
def alert_detail(alert_id: int, ctx: CanView, db: DB) -> AlertDetail:
    """Una alerta con la solicitud, los resultados de los modelos y los comentarios."""
    return _detail(db, _get(db, alert_id))


@router.patch("/{alert_id}", response_model=AlertDetail, responses=errors(404))
def update_alert(
    alert_id: int, body: AlertUpdate, request: Request, ctx: CanManage, db: DB
) -> AlertDetail:
    """Asigna, cambia el estado y, al cerrar, registra el veredicto (retroalimentación)."""
    alert = _get(db, alert_id)
    if body.assignee_id is not None:
        new = None if body.assignee_id == 0 else body.assignee_id
        if new is not None:
            user = db.get(User, new)
            if (
                user is None
                or not user.active
                or Permission.MANAGE_ALERTS.value not in permissions_of(db, user.profile_id)
            ):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "Solo se puede asignar a un usuario activo que pueda gestionar alertas.",
                )
        if new != alert.assignee_id:
            audit.record(
                db,
                EventType.ALERT_ASSIGNED,
                user_id=ctx.user.id,
                request=request,
                detail={"idAlerta": alert.id, "antes": alert.assignee_id, "despues": new},
            )
            alert.assignee_id = new
    if body.state is not None:
        try:
            svc.change_state(
                db, alert, body.state, body.verdict_class, actor=ctx.user.id, http=request
            )
        except svc.AlertRuleError as exc:
            db.rollback()
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    elif body.verdict_class is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "El veredicto se registra al cerrar la alerta."
        )
    db.commit()
    return _detail(db, alert)


@router.post(
    "/{alert_id}/comments",
    response_model=AlertDetail,
    status_code=status.HTTP_201_CREATED,
    responses=errors(404),
)
def add_comment(
    alert_id: int, body: CommentCreate, request: Request, ctx: CanManage, db: DB
) -> AlertDetail:
    """Agrega un comentario (no se editan ni se borran)."""
    alert = _get(db, alert_id)
    comment = AlertComment(alert_id=alert.id, user_id=ctx.user.id, text=body.text.strip())
    if not comment.text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "El comentario está vacío.")
    db.add(comment)
    db.flush()
    audit.record(
        db,
        EventType.ALERT_COMMENTED,
        user_id=ctx.user.id,
        request=request,
        detail={"idAlerta": alert.id, "idComentarioAlerta": comment.id},
    )
    db.commit()
    return _detail(db, alert)
