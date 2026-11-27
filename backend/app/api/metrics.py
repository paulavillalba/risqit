"""Dashboard metrics (RF-TAB-01, RF-TAB-02, RF-TAB-03). Every figure is read from metricaModelo
or from the registered manifest; nothing is computed or estimated here."""

from collections import defaultdict
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.api.models import get_model
from app.api.schemas import MetricValue, ModelOut, model_out
from app.db.enums import MetricName, MetricScope, ModelType, Permission, Task
from app.db.models import Model, ModelMetric
from app.registry.manifest import condition_id
from app.services.auth import AuthContext
from app.services.export import (
    CSV_RESPONSE,
    PDF_RESPONSE,
    ROLE,
    TASK,
    Report,
    actor_name,
    csv_report,
    label,
    pdf_report,
)

router = APIRouter(prefix="/metrics", tags=["metrics"])
CanView = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_DASHBOARD))]

TYPE_ORDER = {
    t: i for i, t in enumerate((ModelType.RF, ModelType.XGB, ModelType.QSVC, ModelType.SVM))
}
IMPORTANCE_NOTE = (
    "Importancia por permutación sobre los atributos originales (F1 macro). "
    "Los atributos correlacionados se reparten la importancia: un valor bajo no "
    "implica que el atributo no aporte información."
)
CURVE_AXES = {"size": ("attack_proportion", Decimal("0.50")), "imbalance": ("size", 2000)}


class Condition(BaseModel):
    task: Task
    size: int
    attack_proportion: float
    condition: str


class Times(BaseModel):
    cv_search_s: MetricValue | None = None
    cv_kernel_s: MetricValue | None = None
    train_s: MetricValue | None = None
    train_kernel_s: MetricValue | None = None
    inference_ms: MetricValue | None = None


class Scores(BaseModel):
    accuracy: MetricValue | None = None
    precision: MetricValue | None = None
    recall: MetricValue | None = None
    f1: MetricValue | None = None


class SummaryRow(BaseModel):
    model: ModelOut
    test: Scores  # r = 0, the artifact the app uses
    cv: Scores  # mean ± SD between the 5 folds (r = 0)
    test_repetitions_f1_macro: MetricValue | None  # mean ± SD between the 5 repetitions
    times: Times  # r = 0
    times_repetitions: Times  # mean ± SD between the 5 repetitions


class Summary(BaseModel):
    condition: Condition
    average: Literal["macro", "micro"]
    rows: list[SummaryRow]


class ClassMetrics(BaseModel):
    traffic_class: str
    test: dict[str, MetricValue]
    cv: dict[str, MetricValue]


class MetricDetail(BaseModel):
    model: ModelOut
    per_class: list[ClassMetrics]
    confusion_matrix: dict[str, Any]
    pr_curve: dict[str, Any] | None
    recall_by_family: dict[str, Any] | None
    times: Times
    times_repetitions: Times


class GridPoint(BaseModel):
    model_type: ModelType
    display_name: str
    version: str
    size: int
    attack_proportion: float
    test: MetricValue | None
    repetitions: MetricValue | None


class ImportanceFeature(BaseModel):
    name: str
    mean: float
    std: float


class Importance(BaseModel):
    version: str
    method: str | None
    scoring: str | None
    n_repeats: int | None
    sample_size: int | None
    note: str
    features: list[ImportanceFeature]


def _metrics(db: Session, ids: list[int]) -> dict[int, dict[tuple, MetricValue]]:
    out: dict[int, dict[tuple, MetricValue]] = defaultdict(dict)
    rows = db.execute(select(ModelMetric).where(ModelMetric.model_id.in_(ids))).scalars()
    for r in rows:
        key = (r.scope, r.name, r.traffic_class.value if r.traffic_class else None)
        out[r.model_id][key] = MetricValue(value=r.value, std=r.std, n=r.count)
    return out


def _times(values: dict, scope: MetricScope) -> Times:
    return Times(
        cv_search_s=values.get((scope, MetricName.CV_SEARCH_S, None)),
        cv_kernel_s=values.get((scope, MetricName.CV_KERNEL_S, None)),
        train_s=values.get((scope, MetricName.TRAIN_S, None)),
        train_kernel_s=values.get((scope, MetricName.TRAIN_KERNEL_S, None)),
        inference_ms=values.get((scope, MetricName.INFERENCE_MS, None)),
    )


def total_train_s(t: Times) -> float | None:
    """27/11: CV search + final fit (+ the QSVC's final kernel matrix), from recorded phases."""
    if t.cv_search_s is None or t.train_s is None:
        return None
    kernel = t.train_kernel_s.value if t.train_kernel_s else 0.0
    return t.cv_search_s.value + t.train_s.value + kernel


def _scores(values: dict, scope: MetricScope, avg: str) -> Scores:
    def get(name: str) -> MetricValue | None:
        return values.get((scope, MetricName(name), None))

    return Scores(
        accuracy=get("accuracy"),
        precision=get(f"precision_{avg}"),
        recall=get(f"recall_{avg}"),
        f1=get(f"f1_{avg}"),
    )


def _ordered(rows) -> list[Model]:
    return sorted(rows, key=lambda m: TYPE_ORDER[m.model_type])


@router.get("/conditions", response_model=list[Condition])
def conditions(ctx: CanView, db: DB, task: Task | None = None) -> list[Condition]:
    """Condiciones disponibles (para los filtros del tablero)."""
    stmt = select(Model.task, Model.size, Model.attack_proportion).distinct()
    if task is not None:
        stmt = stmt.where(Model.task == task)
    rows = sorted(db.execute(stmt).all())
    return [
        Condition(task=t, size=s, attack_proportion=float(p), condition=condition_id(t, s, p))
        for t, s, p in rows
    ]


@router.get("/summary", response_model=Summary, responses=errors(404))
def summary(
    ctx: CanView,
    db: DB,
    task: Task,
    size: int,
    prop: Annotated[float, Query(gt=0, lt=1)],
    avg: Literal["macro", "micro"] = "macro",
) -> Summary:
    """Tabla del tablero: los modelos de una condición lado a lado (métricas y tiempos)."""
    p = Decimal(str(prop)).quantize(Decimal("0.01"))
    models = _ordered(
        db.execute(
            select(Model).where(
                Model.task == task, Model.size == size, Model.attack_proportion == p
            )
        ).scalars()
    )
    if not models:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay modelos para esa condición.")
    values = _metrics(db, [m.id for m in models])
    rows = [
        SummaryRow(
            model=model_out(m),
            test=_scores(values[m.id], MetricScope.TEST, avg),
            cv=_scores(values[m.id], MetricScope.CV, avg),
            test_repetitions_f1_macro=values[m.id].get(
                (MetricScope.TEST_REPETITIONS, MetricName.F1_MACRO, None)
            ),
            times=_times(values[m.id], MetricScope.TEST),
            times_repetitions=_times(values[m.id], MetricScope.TEST_REPETITIONS),
        )
        for m in models
    ]
    cond = Condition(
        task=task, size=size, attack_proportion=float(p), condition=condition_id(task, size, p)
    )
    return Summary(condition=cond, average=avg, rows=rows)


def _summary_report(data: Summary) -> Report:
    def v(m: MetricValue | None):
        return m.value if m else None

    def sd(m: MetricValue | None):
        return m.std if m else None

    avg = data.average
    rows = [
        [
            r.model.display_name,
            label(ROLE, r.model.role),
            r.model.version,
            v(r.test.accuracy),
            v(r.test.precision),
            v(r.test.recall),
            v(r.test.f1),
            v(r.cv.f1),
            sd(r.cv.f1),
            v(r.test_repetitions_f1_macro),
            sd(r.test_repetitions_f1_macro),
            total_train_s(r.times),
            v(r.times.cv_search_s),
            v(r.times.inference_ms),
        ]
        for r in data.rows
    ]
    c = data.condition
    return Report(
        name=f"panel-{c.condition}",
        title="Panel del experimento: resumen de la condición",
        columns=[
            "Modelo",
            "Rol",
            "Versión",
            "Accuracy (prueba)",
            f"Precisión {avg} (prueba)",
            f"Recall {avg} (prueba)",
            f"F1 {avg} (prueba)",
            f"F1 {avg} (CV, media)",
            f"F1 {avg} (CV, desvío)",
            "F1 macro (5 repeticiones, media)",
            "F1 macro (5 repeticiones, desvío)",
            "Entrenamiento (total) (s)",
            "Búsqueda CV (s)",
            "Inferencia por flujo (ms)",
        ],
        rows=rows,
        filters=[
            ("Tarea", label(TASK, c.task) or ""),
            ("Tamaño", f"{c.size:,}".replace(",", ".")),
            ("Proporción de ataque", f"{round(c.attack_proportion * 100)} %"),
            ("Promedio", avg),
        ],
        audit_filters={"condicion": c.condition, "promedio": avg},
        decimals={3: 4, 4: 4, 5: 4, 6: 4, 7: 4, 8: 4, 9: 4, 10: 4, 11: 2, 12: 2, 13: 4},
        notes=[
            "Prueba: conjunto de prueba común (10.000 flujos), modelo de la repetición 0. CV: "
            "validación cruzada de 5 pliegues. Repeticiones: 5 submuestras distintas. El SVM "
            "clásico es el control del QSVC."
        ],
    )


SummaryQuery = Annotated[float, Query(gt=0, lt=1)]


@router.get(
    "/summary/export.csv", response_class=Response, responses={**CSV_RESPONSE, **errors(404)}
)
def export_summary(
    request: Request,
    ctx: CanView,
    db: DB,
    task: Task,
    size: int,
    prop: SummaryQuery,
    avg: Literal["macro", "micro"] = "macro",
):
    """Resumen del Panel (los modelos de una condición) en CSV para Excel."""
    report = _summary_report(summary(ctx, db, task, size, prop, avg))
    return csv_report(db, report, actor=ctx.user.id, http=request)


@router.get(
    "/summary/export.pdf", response_class=Response, responses={**PDF_RESPONSE, **errors(404)}
)
def export_summary_pdf(
    request: Request,
    ctx: CanView,
    db: DB,
    task: Task,
    size: int,
    prop: SummaryQuery,
    avg: Literal["macro", "micro"] = "macro",
):
    """Resumen del Panel (los modelos de una condición) en PDF."""
    report = _summary_report(summary(ctx, db, task, size, prop, avg))
    return pdf_report(db, report, actor=ctx.user.id, actor_name=actor_name(ctx.user), http=request)


def _grid(db: Session, task: Task, metric: MetricName, where=()) -> list[GridPoint]:
    models = db.execute(select(Model).where(Model.task == task, *where)).scalars().all()
    values = _metrics(db, [m.id for m in models])
    points = [
        GridPoint(
            model_type=m.model_type,
            display_name=m.manifest["display_name"],
            version=m.version,
            size=m.size,
            attack_proportion=float(m.attack_proportion),
            test=values[m.id].get((MetricScope.TEST, metric, None)),
            repetitions=values[m.id].get((MetricScope.TEST_REPETITIONS, metric, None)),
        )
        for m in models
    ]
    return sorted(points, key=lambda g: (TYPE_ORDER[g.model_type], g.size, g.attack_proportion))


@router.get("/grid", response_model=list[GridPoint])
def grid(
    ctx: CanView, db: DB, task: Task, metric: Literal["f1_macro", "accuracy"] = "f1_macro"
) -> list[GridPoint]:
    """Todas las condiciones de una tarea por modelo (mapa de calor tamaño × proporción)."""
    return _grid(db, task, MetricName(metric))


@router.get("/curves", response_model=list[GridPoint])
def curves(ctx: CanView, db: DB, task: Task, axis: Literal["size", "imbalance"]) -> list[GridPoint]:
    """F1 macro vs. tamaño (proporción 0,50) o vs. desbalance (n = 2000), por modelo."""
    column, fixed = CURVE_AXES[axis]
    return _grid(db, task, MetricName.F1_MACRO, (getattr(Model, column) == fixed,))


@router.get("/{version}", response_model=MetricDetail, responses=errors(404))
def detail(version: str, ctx: CanView, db: DB) -> MetricDetail:
    """Métricas por clase (prueba y CV), matriz de confusión, curva PR binaria y tiempos."""
    m = get_model(db, version)
    values = _metrics(db, [m.id])[m.id]
    test = m.manifest["test"]
    classes = test["metrics"]["confusion_matrix"]["labels"]
    per_class = []
    for cls in classes:

        def by_scope(scope, cls=cls):
            return {n.value: v for (s, n, c), v in values.items() if s == scope and c == cls}

        per_class.append(
            ClassMetrics(
                traffic_class=cls, test=by_scope(MetricScope.TEST), cv=by_scope(MetricScope.CV)
            )
        )
    return MetricDetail(
        model=model_out(m),
        per_class=per_class,
        confusion_matrix=test["metrics"]["confusion_matrix"],
        pr_curve=test.get("pr_curve"),
        recall_by_family=test.get("recall_by_family"),
        times=_times(values, MetricScope.TEST),
        times_repetitions=_times(values, MetricScope.TEST_REPETITIONS),
    )


@router.get("/{version}/importance", response_model=Importance, responses=errors(404))
def importance(
    version: str, ctx: CanView, db: DB, top: Annotated[int, Query(ge=1, le=68)] = 15
) -> Importance:
    """Importancia por permutación (solo Random Forest y XGBoost), de mayor a menor."""
    m = get_model(db, version)
    imp = m.manifest.get("importance")
    if not imp or not imp.get("features"):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Este modelo no tiene importancia de atributos (solo RF y XGBoost).",
        )
    feats = sorted(imp["features"], key=lambda f: f["mean"], reverse=True)[:top]
    return Importance(
        version=version,
        method=imp.get("method"),
        scoring=imp.get("scoring"),
        n_repeats=imp.get("n_repeats"),
        sample_size=imp.get("sample_size"),
        note=IMPORTANCE_NOTE,
        features=[ImportanceFeature(**f) for f in feats],
    )
