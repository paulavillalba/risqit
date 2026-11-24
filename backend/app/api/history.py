"""Historial (with the analyst's verdict) and the feedback export for retraining."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import exists, func, select

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.api.schemas import ClassificationOut
from app.db.enums import FeedbackOrigin, FlowOrigin, JobState, ModelType, Permission, TrafficClass
from app.db.models import Classification, ClassificationRequest, Feedback, Model, User
from app.registry.store import ActiveModels, get_store
from app.services import alerts
from app.services.auth import AuthContext
from app.services.export import CSV_RESPONSE, csv_response
from app.services.results import load_requests, to_out

router = APIRouter(prefix="/history", tags=["history"])
feedback_router = APIRouter(prefix="/feedback", tags=["history"])
CanViewHistory = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_HISTORY))]
CanRecordFeedback = Annotated[AuthContext, Depends(require_permission(Permission.RECORD_FEEDBACK))]
EXPORT_LIMIT = 50_000


class HistoryPage(BaseModel):
    items: list[ClassificationOut]
    total: int
    page: int
    page_size: int


class HistorySummary(BaseModel):
    """Exact counts for the same filters as the listing (summary tiles)."""

    total: int
    known_label: int  # true label known: test/simulation flows, or an analyst's verdict
    disagreements: int  # completed models predicted different classes
    pending_qsvc: int  # QSVC still pending or in process, among these requests


class VerdictIn(BaseModel):
    true_class: TrafficClass


def _disagreement():
    """True when the completed models of the request predicted more than one class."""
    R = ClassificationRequest
    distinct = (
        select(func.count(func.distinct(Classification.predicted_class)))
        .where(Classification.request_id == R.id, Classification.state == JobState.DONE)
        .scalar_subquery()
    )
    return distinct > 1


def _known_label():
    R = ClassificationRequest
    return R.true_label.is_not(None) | exists(
        select(Feedback.id).where(Feedback.request_id == R.id)
    )


def _pending_qsvc():
    R = ClassificationRequest
    return exists(
        select(Classification.id)
        .join(Model, Model.id == Classification.model_id)
        .where(
            Classification.request_id == R.id,
            Model.model_type == ModelType.QSVC,
            Classification.state.in_([JobState.PENDING, JobState.RUNNING]),
        )
    )


def _filters(from_, to, model, origin, label, disagreement=None):
    R = ClassificationRequest
    filters = []
    if disagreement is not None:
        filters.append(_disagreement() if disagreement else ~_disagreement())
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
    return filters


FromQ = Annotated[datetime | None, Query(alias="from")]


@router.get("", response_model=HistoryPage)
def history(
    ctx: CanViewHistory,
    db: DB,
    from_: FromQ = None,
    to: datetime | None = None,
    model: ModelType | None = None,
    origin: FlowOrigin | None = None,
    label: TrafficClass | None = None,
    disagreement: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> HistoryPage:
    """Historial de solicitudes, de la más reciente a la más vieja.

    `model` y `label` filtran por resultado: solicitudes en las que ese modelo (o cualquiera,
    si no se indica) predijo esa clase. `disagreement=true` deja solo los desacuerdos entre
    modelos (los que ya respondieron predijeron clases distintas); `false`, solo los acuerdos."""
    R = ClassificationRequest
    filters = _filters(from_, to, model, origin, label, disagreement)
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


@router.get("/summary", response_model=HistorySummary)
def history_summary(
    ctx: CanViewHistory,
    db: DB,
    from_: FromQ = None,
    to: datetime | None = None,
    model: ModelType | None = None,
    origin: FlowOrigin | None = None,
    label: TrafficClass | None = None,
    disagreement: bool | None = None,
) -> HistorySummary:
    """Conteos exactos para los mismos filtros del historial: total, con etiqueta real conocida
    (flujos de prueba o simulación, o con veredicto), desacuerdos y QSVC pendientes."""
    R = ClassificationRequest
    filters = _filters(from_, to, model, origin, label, disagreement)

    def count(*extra) -> int:
        return db.execute(select(func.count()).select_from(R).where(*filters, *extra)).scalar_one()

    return HistorySummary(
        total=count(),
        known_label=count(_known_label()),
        disagreements=count(_disagreement()),
        pending_qsvc=count(_pending_qsvc()),
    )


def _prediction_columns(item: ClassificationOut) -> list:
    by = {m.model_type.value: m for m in item.results}
    out = []
    for key in ("rf", "xgb", "qsvc"):
        m = by.get(key)
        out += [
            m.predicted_class.value if m and m.predicted_class else None,
            m.score if m else None,
            m.state.value if m else None,
        ]
    return out


@router.get("/export.csv", response_class=Response, responses=CSV_RESPONSE)
def export_history(
    request: Request,
    ctx: CanViewHistory,
    db: DB,
    from_: FromQ = None,
    to: datetime | None = None,
    model: ModelType | None = None,
    origin: FlowOrigin | None = None,
    label: TrafficClass | None = None,
    disagreement: bool | None = None,
):
    """Historial filtrado en CSV (hasta 50.000 filas)."""
    R = ClassificationRequest
    ids = (
        db.execute(
            select(R.id)
            .where(*_filters(from_, to, model, origin, label, disagreement))
            .order_by(R.id)
            .limit(EXPORT_LIMIT)
        )
        .scalars()
        .all()
    )
    rows = []
    for i in range(0, len(ids), 1000):
        for item in to_out(db, load_requests(db, ids[i : i + 1000])):
            rows.append(
                [
                    item.request_id,
                    item.requested_at,
                    item.username,
                    item.origin.value,
                    item.task.value,
                    item.test_flow_id,
                    item.true_label.value if item.true_label else None,
                    *_prediction_columns(item),
                    item.disagreement,
                    item.verdict.true_class.value if item.verdict else None,
                    item.alert.severity if item.alert else None,
                ]
            )
    return csv_response(
        db,
        name="historial",
        header=[
            "solicitud",
            "fecha",
            "usuario",
            "origen",
            "tarea",
            "flow_id",
            "etiqueta_real",
            "clase_rf",
            "puntaje_rf",
            "estado_rf",
            "clase_xgb",
            "puntaje_xgb",
            "estado_xgb",
            "clase_qsvc",
            "puntaje_qsvc",
            "estado_qsvc",
            "desacuerdo",
            "veredicto",
            "severidad_alerta",
        ],
        rows=rows,
        actor=ctx.user.id,
        http=request,
        filters={
            "desde": from_,
            "hasta": to,
            "modelo": model,
            "origen": origin,
            "clase": label,
            "desacuerdo": disagreement,
        },
    )


@router.put("/{request_id}/verdict", response_model=ClassificationOut, responses=errors(404))
def set_verdict(
    request_id: int, body: VerdictIn, request: Request, ctx: CanRecordFeedback, db: DB
) -> ClassificationOut:
    """Marca la clasificación como correcta o incorrecta indicando la clase real."""
    req = db.get(ClassificationRequest, request_id)
    if req is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La solicitud no existe.")
    try:
        alerts.record_feedback(
            db, req, body.true_class, FeedbackOrigin.HISTORY, actor=ctx.user.id, http=request
        )
    except alerts.AlertRuleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    db.commit()
    return to_out(db, load_requests(db, [request_id]), with_features=True)[0]


@feedback_router.get("/export.csv", response_class=Response, responses=CSV_RESPONSE)
def export_feedback(
    request: Request,
    ctx: CanRecordFeedback,
    db: DB,
    store: Annotated[ActiveModels, Depends(get_store)],
):
    """Retroalimentación como CSV etiquetado para reentrenar: los atributos de los registros
    manuales y de lote; para los flujos de prueba y simulados, solo su `flow_id` (conjunto
    público). Las columnas de identificación son texto, así que al volver a subir el archivo
    como conjunto de datos quedan excluidas automáticamente y no se usan como atributos."""
    rows_db = db.execute(
        select(Feedback, ClassificationRequest, User.username)
        .join(ClassificationRequest, ClassificationRequest.id == Feedback.request_id)
        .join(User, User.id == Feedback.user_id)
        .order_by(Feedback.id)
        .limit(EXPORT_LIMIT)
    ).all()
    features: list[str] = []
    for _, req, _ in rows_db:
        if req.features:
            features = list(req.features)
            break
    rows = []
    for fb, req, username in rows_db:
        values = [req.features.get(f) if req.features else None for f in features]
        flow = f"F{req.test_flow_id}" if req.test_flow_id is not None else None
        rows.append(
            [
                f"S{req.id}",
                req.origin.value,
                req.task.value,
                flow,
                *values,
                fb.true_class.value,
                fb.origin.value,
                username,
                fb.recorded_at,
            ]
        )
    return csv_response(
        db,
        name="retroalimentacion",
        header=[
            "solicitud",
            "origen",
            "tarea",
            "flow_id",
            *features,
            "clase_verificada",
            "origen_veredicto",
            "analista",
            "fecha_veredicto",
        ],
        rows=rows,
        actor=ctx.user.id,
        http=request,
    )
