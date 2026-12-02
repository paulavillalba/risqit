"""Historial de clasificaciones.

Visibility (replanteo 01/12): each user sees the requests they made; a profile with
`ver_todos_los_experimentos` sees everyone's (same rule as the lab trainings)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import exists, func, select

from app.api.deps import DB, require_permission
from app.api.schemas import ClassificationOut
from app.db.enums import FlowOrigin, JobState, ModelType, Permission, TrafficClass
from app.db.models import Classification, ClassificationRequest, Model
from app.services.auth import AuthContext
from app.services.export import (
    CSV_RESPONSE,
    JOB_STATE,
    MODEL,
    ORIGIN,
    PDF_RESPONSE,
    TASK,
    Report,
    actor_name,
    csv_report,
    filters_text,
    label,
    pdf_report,
)
from app.services.results import load_requests, to_out

router = APIRouter(prefix="/history", tags=["history"])
CanViewHistory = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_HISTORY))]
EXPORT_LIMIT = 50_000


class HistoryPage(BaseModel):
    items: list[ClassificationOut]
    total: int
    page: int
    page_size: int


class HistorySummary(BaseModel):
    """Exact counts for the same filters as the listing (summary tiles)."""

    total: int
    known_label: int  # true label known: flows of the common test set
    disagreements: int  # completed models predicted different classes
    pending_qsvc: int  # QSVC still pending or in process, among these requests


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
    return ClassificationRequest.true_label.is_not(None)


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


def _sees_all(ctx: AuthContext) -> bool:
    return Permission.VIEW_ALL_EXPERIMENTS.value in ctx.permissions


def _filters(ctx: AuthContext, from_, to, model, origin, label, disagreement=None):
    R = ClassificationRequest
    filters = [] if _sees_all(ctx) else [R.user_id == ctx.user.id]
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
    """Historial de solicitudes, de la más reciente a la más vieja: las propias, o las de todos
    los usuarios con "ver todos los experimentos".

    `model` y `label` filtran por resultado: solicitudes en las que ese modelo (o cualquiera,
    si no se indica) predijo esa clase. `disagreement=true` deja solo los desacuerdos entre
    modelos (los que ya respondieron predijeron clases distintas); `false`, solo los acuerdos."""
    R = ClassificationRequest
    filters = _filters(ctx, from_, to, model, origin, label, disagreement)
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
    (flujos del conjunto de prueba), desacuerdos y QSVC pendientes."""
    R = ClassificationRequest
    filters = _filters(ctx, from_, to, model, origin, label, disagreement)

    def count(*extra) -> int:
        return db.execute(select(func.count()).select_from(R).where(*filters, *extra)).scalar_one()

    return HistorySummary(
        total=count(),
        known_label=count(_known_label()),
        disagreements=count(_disagreement()),
        pending_qsvc=count(_pending_qsvc()),
    )


HISTORY_COLUMNS = [
    "Solicitud",
    "Fecha",
    "Usuario",
    "Origen",
    "Tarea",
    "Flujo de prueba",
    "Etiqueta real",
    "Clase RF",
    "Puntaje RF",
    "Estado RF",
    "Clase XGBoost",
    "Puntaje XGBoost",
    "Estado XGBoost",
    "Clase QSVC",
    "Puntaje QSVC",
    "Estado QSVC",
    "Desacuerdo",
]
# The PDF leaves out the scores and the states (they stay in the CSV) so it fits a page.
HISTORY_PDF_COLUMNS = [0, 1, 2, 3, 4, 5, 6, 7, 10, 13, 16]


def _prediction_columns(item: ClassificationOut) -> list:
    by = {m.model_type.value: m for m in item.results}
    out = []
    for key in ("rf", "xgb", "qsvc"):
        m = by.get(key)
        out += [
            m.predicted_class.value if m and m.predicted_class else None,
            m.score if m and m.score is not None else None,
            label(JOB_STATE, m.state) if m else None,
        ]
    return out


def _history_report(db, ctx, from_, to, model, origin, label_, disagreement) -> Report:
    R = ClassificationRequest
    ids = (
        db.execute(
            select(R.id)
            .where(*_filters(ctx, from_, to, model, origin, label_, disagreement))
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
                    label(ORIGIN, item.origin),
                    label(TASK, item.task),
                    item.test_flow_id,
                    item.true_label.value if item.true_label else None,
                    *_prediction_columns(item),
                    item.disagreement,
                ]
            )
    return Report(
        name="historial",
        title="Historial de clasificaciones",
        columns=HISTORY_COLUMNS,
        rows=rows,
        filters=filters_text(
            [
                ("Desde", from_),
                ("Hasta", to),
                ("Modelo", label(MODEL, model)),
                ("Origen", label(ORIGIN, origin)),
                ("Clase predicha", label_.value if label_ else None),
                ("Solo desacuerdos", disagreement),
            ]
        ),
        audit_filters={
            "desde": from_,
            "hasta": to,
            "modelo": model,
            "origen": origin,
            "clase": label_,
            "desacuerdo": disagreement,
        },
        pdf_columns=HISTORY_PDF_COLUMNS,
        decimals={8: 4, 11: 4, 14: 4},
        notes=[
            "Puntaje: probabilidad no calibrada (RF y XGBoost) o margen de decisión (QSVC). "
            "Los puntajes y los estados por modelo están en el CSV."
        ],
    )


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
    """Historial filtrado en CSV para Excel (hasta 50.000 filas)."""
    report = _history_report(db, ctx, from_, to, model, origin, label, disagreement)
    return csv_report(db, report, actor=ctx.user.id, http=request)


@router.get("/export.pdf", response_class=Response, responses=PDF_RESPONSE)
def export_history_pdf(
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
    """Historial filtrado en PDF (hasta 2.000 filas; el CSV tiene todas)."""
    report = _history_report(db, ctx, from_, to, model, origin, label, disagreement)
    return pdf_report(db, report, actor=ctx.user.id, actor_name=actor_name(ctx.user), http=request)
