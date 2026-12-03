"""Experimentos (laboratorio): conjuntos de datos, entrenamientos, clasificación de conjuntos y
comparación.

Visibility (least privilege, Ley 25.326; contract 2.1.0, extended by 3.0.0): a user sees only the
datasets they uploaded, with their trainings and classifications, unless their profile grants
`ver_todos_los_conjuntos`. `ver_todos_los_experimentos` (Lector) adds the *results* of every
user's trainings and dataset classifications (metrics, times, hyperparameters, owner), never the
datasets themselves nor row-level results. Anything outside that answers 404, as if it did not
exist.

Per-user quota (3.0.0): at most `entrenamientos_maximos_usuario` trainings queued or running per
user; a new one beyond it answers 409 and is audited (`rechazo_entrenamiento`).

Uploads are the raw request body (Content-Type text/csv), read in memory with a hard size limit:
multipart would spool large files to a temporary file on disk, and the raw upload must never be
persisted. The browser sends the same file again on confirmation (the user picks it once).
"""

from datetime import UTC, datetime
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sqlalchemy import func, select

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.db.enums import (
    DatasetPurpose,
    DeletionReason,
    EventType,
    JobState,
    Permission,
    SettingKey,
)
from app.db.models import Dataset, DatasetClassification, Setting, TrainedModel, Training
from app.lab import storage
from app.lab.analysis import LABEL, PSEUDO, ROW
from app.lab.report import DatasetReport
from app.lab.training import CLASSICAL, MODEL_ORDER
from app.services import audit
from app.services import datasets as svc
from app.services.auth import AuthContext
from app.services.export import (
    CSV_RESPONSE,
    PDF_RESPONSE,
    ROLE,
    Report,
    actor_name,
    csv_report,
    label,
    pdf_report,
)
from app.timefmt import local_time

router = APIRouter(tags=["lab"])
CanManage = Annotated[AuthContext, Depends(require_permission(Permission.MANAGE_DATASETS))]
CanView = Annotated[
    AuthContext,
    Depends(
        require_permission(Permission.VIEW_LAB, Permission.MANAGE_DATASETS, Permission.TRAIN_MODELS)
    ),
]
CanTrain = Annotated[AuthContext, Depends(require_permission(Permission.TRAIN_MODELS))]
# The dashboard's experiment selector (ver_panel) also lists the visible trainings.
CanViewResults = Annotated[
    AuthContext,
    Depends(
        require_permission(
            Permission.VIEW_LAB,
            Permission.MANAGE_DATASETS,
            Permission.TRAIN_MODELS,
            Permission.VIEW_DASHBOARD,
        )
    ),
]
QUOTA_LOCK_KEY = 7_420_290_008_000_000  # + user id: one lock per user
CHUNK = 64 * 1024
CSV_BODY = {
    "requestBody": {
        "required": True,
        "content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}},
    }
}


async def read_body(request: Request, max_bytes: int) -> bytes:
    """The upload, in memory only; 413 as soon as it exceeds the limit."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"El archivo supera el máximo de {max_bytes // (1024 * 1024)} MB.",
        )
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > max_bytes:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"El archivo supera el máximo de {max_bytes // (1024 * 1024)} MB.",
            )
    if not content:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "El archivo está vacío.")
    return bytes(content)


# --- schemas -------------------------------------------------------------------------------


class Limits(BaseModel):
    max_mb: int
    min_attributes: int
    min_classes: int
    max_classes: int
    min_rows_per_class: int
    max_train_rows: int
    max_classify_rows: int
    retention_days: int
    max_training_minutes: int
    delimiters: list[str]
    header_required: bool
    personal_data_policy: str


class DatasetClassOut(BaseModel):
    name: str
    count: int


class DatasetOut(BaseModel):
    id: int
    name: str
    purpose: DatasetPurpose
    owner: str
    label_column: str | None
    task: str | None
    rows_raw: int
    columns_raw: int
    rows: int
    attributes: int
    raw_sha256: str
    sha256: str
    uploaded_at: datetime
    expires_at: datetime
    deleted_at: datetime | None
    deletion_reason: DeletionReason | None
    classes: list[DatasetClassOut]


class LineageModel(BaseModel):
    id: int
    model_type: str
    deleted: bool


class LineageTraining(BaseModel):
    id: int
    state: JobState
    models: list[LineageModel]


class LineageClassification(BaseModel):
    id: int
    training_id: int
    state: JobState
    deleted: bool


class DatasetDetail(DatasetOut):
    report: DatasetReport
    trainings: list[LineageTraining]
    classifications: list[LineageClassification]


class ConfirmFailure(BaseModel):
    message: str
    report: DatasetReport


TRAINING_NAME_MAX = 120


class TrainingCreate(BaseModel):
    dataset_id: int
    name: str | None = Field(
        default=None,
        max_length=500,
        description="Nombre del entrenamiento (1 a 120 caracteres); si se omite, el nombre del "
        "conjunto y la fecha.",
    )


class TrainingRename(BaseModel):
    name: str = Field(
        min_length=1, max_length=500, description="Nombre nuevo (1 a 120 caracteres)."
    )


class ModelSummary(BaseModel):
    id: int
    model_type: str
    display_name: str
    role: str
    hyperparameters: dict[str, Any]
    cv_f1_macro: float | None
    cv_f1_macro_std: float | None
    cv_folds: int | None
    cv_search_s: float | None
    train_s: float | None
    qubits: int | None
    flags: dict[str, Any]
    deleted: bool


class TrainingOut(BaseModel):
    id: int
    name: str = Field(description="Nombre editable por su dueño (contrato 3.1.0).")
    dataset_id: int
    dataset_name: str
    task: str | None
    state: JobState
    attempts: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    user: str
    user_id: int = Field(description="Id del dueño (para el filtro «Usuario»).")


class TrainingDetail(TrainingOut):
    classical: list[ModelSummary]  # RF, XGBoost, SVM clásico (control)
    quantum: list[ModelSummary]  # QSVC (simulado)


class MeanStd(BaseModel):
    mean: float
    std: float


class ModelCvResult(BaseModel):
    """One model of a lab training, read from its manifest (nothing is recomputed)."""

    model_type: str
    display_name: str
    role: str
    hyperparameters: dict[str, Any]
    cv_folds: int | None
    cv: dict[str, MeanStd]  # accuracy, precision/recall/F1 macro and micro: mean ± SD of folds
    cv_per_class: dict[str, dict[str, MeanStd]]
    cv_search_s: float | None
    cv_kernel_s: float | None
    train_s: float | None  # final fit, including the QSVC's final kernel matrix
    total_train_s: float | None  # CV search + final fit
    qubits: int | None
    flags: dict[str, Any]
    deleted: bool


class DatasetClassificationCreate(BaseModel):
    training_id: int
    dataset_id: int


class DatasetClassificationOut(BaseModel):
    id: int
    training_id: int
    dataset_id: int
    dataset_name: str
    state: JobState
    attempts: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    deleted: bool
    user: str


class ModelResultSummary(BaseModel):
    model_type: str
    display_name: str
    role: str
    counts: dict[str, int]
    time_per_flow_ms: float
    f1_macro: float | None = None
    precision_macro: float | None = None
    recall_macro: float | None = None
    per_class: dict[str, dict[str, float]] | None = None
    confusion_matrix: dict[str, Any] | None = None


class DatasetClassificationDetail(DatasetClassificationOut):
    rows: int
    labeled: bool
    rows_with_unknown_label: int
    disagreements: int
    classical: list[ModelResultSummary]
    quantum: list[ModelResultSummary]


class TrainingResults(TrainingOut):
    """Dashboard view of a lab training (contract 3.0.0)."""

    models: list[ModelCvResult]  # RF, XGBoost, QSVC, SVM clásico (control)
    test: DatasetClassificationDetail | None  # latest labeled classification, if any
    labeled_classifications: int


class DisagreementRow(BaseModel):
    row: int  # line number in the uploaded CSV
    true_label: str | None
    predictions: dict[str, str]
    pseudonyms: dict[str, str]


class DisagreementPage(BaseModel):
    items: list[DisagreementRow]
    total: int
    page: int
    page_size: int


# --- helpers -------------------------------------------------------------------------------


def _task(dataset: Dataset) -> str | None:
    if dataset.purpose != DatasetPurpose.TRAINING:
        return None
    return "binaria" if len(dataset.classes) == 2 else "multiclase"


def _dataset_out(d: Dataset) -> dict:
    return dict(
        id=d.id,
        name=d.name,
        purpose=d.purpose,
        owner=d.user.username,
        label_column=d.label_column,
        task=_task(d),
        rows_raw=d.raw_rows,
        columns_raw=d.raw_columns,
        rows=d.rows,
        attributes=d.columns,
        raw_sha256=d.raw_sha256,
        sha256=d.sha256,
        uploaded_at=d.uploaded_at,
        expires_at=d.expires_at,
        deleted_at=d.deleted_at,
        deletion_reason=d.deletion_reason,
        classes=[DatasetClassOut(name=c.name, count=c.count) for c in d.classes],
    )


def _sees_all(ctx: AuthContext) -> bool:
    return Permission.VIEW_ALL_DATASETS.value in ctx.permissions


def _can_see(ctx: AuthContext, d: Dataset) -> bool:
    return _sees_all(ctx) or d.user_id == ctx.user.id


def _can_see_job(ctx: AuthContext, j: DatasetClassification) -> bool:
    """Row-level access (disagreements, per-row export): both datasets must be visible."""
    return _can_see(ctx, j.dataset) and _can_see(ctx, j.training.dataset)


def _sees_all_experiments(ctx: AuthContext) -> bool:
    return _sees_all(ctx) or Permission.VIEW_ALL_EXPERIMENTS.value in ctx.permissions


def _can_see_training(ctx: AuthContext, t: Training) -> bool:
    return _sees_all_experiments(ctx) or _can_see(ctx, t.dataset) or t.user_id == ctx.user.id


def _can_see_job_results(ctx: AuthContext, j: DatasetClassification) -> bool:
    """Aggregate results (metrics, counts): row-level access, or every user's experiments."""
    return _sees_all_experiments(ctx) or _can_see_job(ctx, j)


def _get_dataset(db, ctx: AuthContext, dataset_id: int) -> Dataset:
    d = db.get(Dataset, dataset_id)
    if d is None or not _can_see(ctx, d):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El conjunto de datos no existe.")
    return d


def _limits(db) -> Limits:
    lim = svc.limits(db)
    from app.db.enums import SettingKey
    from app.db.models import Setting

    minutes = db.execute(
        select(Setting.value).where(Setting.key == SettingKey.TRAINING_MAX_MINUTES)
    ).scalar_one()
    return Limits(
        max_mb=lim.max_mb,
        min_attributes=lim.min_attributes,
        min_classes=2,
        max_classes=lim.max_classes,
        min_rows_per_class=lim.min_rows_per_class,
        max_train_rows=lim.max_train_rows,
        max_classify_rows=lim.max_classify_rows,
        retention_days=lim.retention_days,
        max_training_minutes=int(minutes),
        delimiters=["coma", "punto y coma", "tabulación", "barra vertical"],
        header_required=True,
        personal_data_policy=(
            "Las columnas que parecen datos personales o identificadores (IP, MAC, correo, host "
            "o URL, usuario, identificadores y marcas de tiempo) se excluyen; podés pedir que se "
            "guarden seudonimizadas (HMAC-SHA256). El archivo original no se guarda nunca: solo "
            "la versión procesada. Ley 25.326. Las columnas de puertos (port, puerto, sport, "
            "dport, src_port, dst_port…) también se excluyen por defecto: son un atajo que "
            "identifica el servicio, no el comportamiento. Podés volver a incluir cada una; "
            "queda registrado en la ficha y en la auditoría."
        ),
    )


# --- datasets -------------------------------------------------------------------------------


@router.get("/datasets/limits", response_model=Limits)
def dataset_limits(ctx: CanView, db: DB) -> Limits:
    """Límites vigentes, para mostrarlos antes de elegir el archivo."""
    return _limits(db)


@router.post(
    "/datasets/analyze", response_model=DatasetReport, openapi_extra=CSV_BODY, responses=errors(413)
)
async def analyze_dataset(
    request: Request,
    ctx: CanManage,
    db: DB,
    purpose: DatasetPurpose,
    label_column: Annotated[str | None, Query(max_length=200)] = None,
    pseudonymize: Annotated[list[str], Query(max_length=50)] = [],  # noqa: B006
    keep_ports: Annotated[list[str], Query(max_length=50)] = [],  # noqa: B006
) -> DatasetReport:
    """Validación previa (no guarda nada): columnas, limpieza, clases, submuestreo, estimación
    del tiempo de entrenamiento y checklist. El cuerpo es el CSV (`text/csv`). Las columnas de
    puertos se excluyen salvo las que se nombren en `keep_ports` (atajo: identifican el servicio,
    no el comportamiento)."""
    content = await read_body(request, svc.limits(db).max_mb * 1024 * 1024)
    return svc.analyze(db, content, purpose, label_column, pseudonymize, keep_ports).report


@router.post(
    "/datasets",
    response_model=DatasetDetail,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=CSV_BODY,
    responses={
        **errors(409, 413),
        422: {"model": ConfirmFailure, "description": "El checklist no pasa: no se guardó nada."},
    },
)
async def confirm_dataset(
    request: Request,
    ctx: CanManage,
    db: DB,
    purpose: DatasetPurpose,
    name: Annotated[str, Query(min_length=1, max_length=100)],
    raw_sha256: Annotated[str, Query(pattern=r"^[0-9a-fA-F]{64}$")],
    label_column: Annotated[str | None, Query(max_length=200)] = None,
    pseudonymize: Annotated[list[str], Query(max_length=50)] = [],  # noqa: B006
    keep_ports: Annotated[list[str], Query(max_length=50)] = [],  # noqa: B006
) -> DatasetDetail:
    """Confirma un conjunto ya analizado: el navegador reenvía el mismo archivo y su huella
    debe coincidir con la del análisis. Guarda solo la versión procesada."""
    content = await read_body(request, svc.limits(db).max_mb * 1024 * 1024)
    try:
        dataset, result = svc.confirm(
            db,
            user_id=ctx.user.id,
            name=name,
            content=content,
            purpose=purpose,
            label_column=label_column,
            pseudonymize=pseudonymize,
            keep_ports=keep_ports,
            expected_raw_sha256=raw_sha256,
            request=request,
        )
    except svc.DatasetConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if dataset is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ConfirmFailure(
                message="El conjunto no pasa la validación.", report=result.report
            ).model_dump(mode="json"),
        )
    db.refresh(dataset)
    return _detail(db, ctx, dataset)


def _detail(db, ctx: AuthContext, d: Dataset) -> DatasetDetail:
    trainings = (
        db.execute(select(Training).where(Training.dataset_id == d.id).order_by(Training.id))
        .scalars()
        .all()
    )
    used_by = (
        db.execute(
            select(DatasetClassification)
            .where(
                (DatasetClassification.dataset_id == d.id)
                | DatasetClassification.training_id.in_([t.id for t in trainings])
            )
            .order_by(DatasetClassification.id)
        )
        .scalars()
        .all()
    )
    used_by = [j for j in used_by if _can_see_job(ctx, j)]
    return DatasetDetail(
        **_dataset_out(d),
        report=DatasetReport.model_validate(d.report),
        trainings=[
            LineageTraining(
                id=t.id,
                state=t.state,
                models=[
                    LineageModel(
                        id=m.id, model_type=m.model_type.value, deleted=m.deleted_at is not None
                    )
                    for m in t.models
                ],
            )
            for t in trainings
        ],
        classifications=[
            LineageClassification(
                id=j.id, training_id=j.training_id, state=j.state, deleted=j.deleted_at is not None
            )
            for j in used_by
        ],
    )


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(
    ctx: CanView, db: DB, purpose: DatasetPurpose | None = None, include_deleted: bool = False
) -> list[DatasetOut]:
    """Fichas de los conjuntos de datos: los propios, o todos con "ver todos los conjuntos"."""
    stmt = select(Dataset).order_by(Dataset.id.desc())
    if not _sees_all(ctx):
        stmt = stmt.where(Dataset.user_id == ctx.user.id)
    if purpose is not None:
        stmt = stmt.where(Dataset.purpose == purpose)
    if not include_deleted:
        stmt = stmt.where(Dataset.deleted_at.is_(None))
    return [DatasetOut(**_dataset_out(d)) for d in db.execute(stmt).unique().scalars()]


@router.get("/datasets/{dataset_id}", response_model=DatasetDetail, responses=errors(404))
def dataset_detail(dataset_id: int, ctx: CanView, db: DB) -> DatasetDetail:
    """Ficha completa: informe aprobado, clases y linaje (entrenamientos, modelos, resultados)."""
    return _detail(db, ctx, _get_dataset(db, ctx, dataset_id))


@router.delete("/datasets/{dataset_id}", response_model=DatasetDetail, responses=errors(404, 409))
def delete_dataset(dataset_id: int, request: Request, ctx: CanManage, db: DB) -> DatasetDetail:
    """Elimina el archivo (y los modelos y resultados derivados); conserva la ficha y el linaje.
    El dueño elimina los suyos; los ajenos requieren además "modificar configuración"."""
    d = _get_dataset(db, ctx, dataset_id)
    if d.user_id != ctx.user.id and Permission.EDIT_SETTINGS.value not in ctx.permissions:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Solo el dueño o un administrador puede eliminar este conjunto.",
        )
    if d.deleted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "El conjunto ya fue eliminado.")
    try:
        svc.delete(db, d, DeletionReason.REQUEST, actor=ctx.user.id, request=request)
    except svc.DatasetConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.refresh(d)
    return _detail(db, ctx, d)


# --- trainings ------------------------------------------------------------------------------


def default_training_name(dataset_name: str, created_at: datetime) -> str:
    """Dataset name + creation date in Argentina time (same rule as migration 0009)."""
    return f"{dataset_name[:98].strip()} · {local_time(created_at):%d/%m/%Y %H:%M}"


def _training_name(value: str | None) -> str | None:
    """Spaces collapsed; None when empty. 422 beyond the limit."""
    text = " ".join((value or "").split())
    if len(text) > TRAINING_NAME_MAX:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"El nombre puede tener hasta {TRAINING_NAME_MAX} caracteres.",
        )
    return text or None


def _training_out(t: Training) -> dict:
    return dict(
        id=t.id,
        name=t.name,
        dataset_id=t.dataset_id,
        dataset_name=t.dataset.name,
        task=_task(t.dataset),
        state=t.state,
        attempts=t.attempts,
        error=t.error,
        created_at=t.created_at,
        started_at=t.started_at,
        finished_at=t.finished_at,
        user=t.user.username,
        user_id=t.user_id,
    )


def _final_fit_s(timing: dict) -> float | None:
    """Final fit including the QSVC's final kernel matrix (recomputed on the whole set)."""
    if timing.get("train_s") is None:
        return None
    return timing["train_s"] + (timing.get("train_kernel_s") or 0.0)


def _total_train_s(s: ModelSummary) -> float | None:
    """27/11: training time shown everywhere = CV search + final fit."""
    return None if s.cv_search_s is None or s.train_s is None else s.cv_search_s + s.train_s


def _model_summary(m: TrainedModel) -> ModelSummary:
    man = m.manifest
    f1 = man["cv"]["summary"].get("f1_macro", {})
    return ModelSummary(
        id=m.id,
        model_type=m.model_type.value,
        display_name=man["display_name"],
        role=man["role"],
        hyperparameters=man["hyperparameters"],
        cv_f1_macro=f1.get("mean"),
        cv_f1_macro_std=f1.get("std"),
        cv_folds=len(man["cv"]["folds"]),
        cv_search_s=man["timing"]["cv_search_s"],
        train_s=_final_fit_s(man["timing"]),
        qubits=man["pipeline"]["qubits"] if m.model_type.value == "qsvc" else None,
        flags=man.get("flags", {}),
        deleted=m.deleted_at is not None,
    )


def _get_training(db, ctx: AuthContext, training_id: int) -> Training:
    t = db.get(Training, training_id)
    if t is None or not _can_see_training(ctx, t):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El entrenamiento no existe.")
    return t


def _check_quota(db, ctx: AuthContext, d: Dataset, request: Request) -> None:
    """Per-user quota of queued + running trainings. Serialized per user (advisory lock held
    until the commit), so two simultaneous requests cannot both take the last slot."""
    db.execute(select(func.pg_advisory_xact_lock(QUOTA_LOCK_KEY + ctx.user.id)))
    limit = int(
        db.execute(
            select(Setting.value).where(Setting.key == SettingKey.TRAINING_MAX_PER_USER)
        ).scalar_one()
    )
    running = db.execute(
        select(func.count())
        .select_from(Training)
        .where(
            Training.user_id == ctx.user.id,
            Training.state.in_([JobState.PENDING, JobState.RUNNING]),
        )
    ).scalar_one()
    if running < limit:
        return
    audit.record(
        db,
        EventType.TRAINING_REJECTED,
        user_id=ctx.user.id,
        request=request,
        detail={
            "idConjuntoDatos": d.id,
            "motivo": "cupo_por_usuario",
            "limite": limit,
            "enCurso": running,
        },
    )
    db.commit()
    plural = "entrenamiento" if limit == 1 else "entrenamientos"
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"Ya tenés {running} en cola o en curso y el máximo por usuario es {limit} {plural}. "
        "Esperá a que termine alguno para lanzar otro.",
    )


@router.post(
    "/trainings",
    response_model=TrainingOut,
    status_code=status.HTTP_201_CREATED,
    responses=errors(404, 409),
)
def create_training(body: TrainingCreate, request: Request, ctx: CanTrain, db: DB) -> TrainingOut:
    """Encola un entrenamiento de los 4 modelos con el pipeline y la búsqueda del experimento.
    Responde 409 si el usuario ya tiene el máximo de entrenamientos en cola o en curso
    (`entrenamientos_maximos_usuario`); el rechazo queda en la auditoría."""
    d = _get_dataset(db, ctx, body.dataset_id)
    if d.purpose != DatasetPurpose.TRAINING:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "El conjunto no es de entrenamiento (no tiene etiqueta)."
        )
    if d.deleted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "El conjunto fue eliminado.")
    name = _training_name(body.name)
    _check_quota(db, ctx, d, request)
    created = datetime.now(UTC)
    t = Training(
        dataset_id=d.id,
        user_id=ctx.user.id,
        name=name or default_training_name(d.name, created),
        created_at=created,
    )
    db.add(t)
    db.flush()
    audit.record(
        db,
        EventType.TRAINING_CREATED,
        user_id=ctx.user.id,
        request=request,
        detail={"idEntrenamiento": t.id, "idConjuntoDatos": d.id, "nombre": t.name},
    )
    db.commit()
    db.refresh(t)
    return TrainingOut(**_training_out(t))


@router.get("/trainings", response_model=list[TrainingOut])
def list_trainings(
    ctx: CanViewResults,
    db: DB,
    q: Annotated[
        str | None,
        Query(
            max_length=200, description="Texto a buscar en el nombre (sin distinguir mayúsculas)."
        ),
    ] = None,
    user_id: Annotated[
        int | None,
        Query(description="Solo los de este dueño (útil con «ver todos los experimentos»)."),
    ] = None,
) -> list[TrainingOut]:
    """Entrenamientos visibles con su estado y su dueño: los propios (o de los conjuntos
    visibles), o los de todos los usuarios con "ver todos los experimentos". Se pueden filtrar
    por nombre (`q`) y por dueño (`user_id`); los filtros nunca amplían lo visible."""
    stmt = select(Training).order_by(Training.id.desc())
    needle = " ".join((q or "").split())
    if needle:
        escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Training.name.ilike(f"%{escaped}%", escape="\\"))
    if user_id is not None:
        stmt = stmt.where(Training.user_id == user_id)
    rows = db.execute(stmt).scalars().all()
    return [TrainingOut(**_training_out(t)) for t in rows if _can_see_training(ctx, t)]


@router.patch("/trainings/{training_id}", response_model=TrainingOut, responses=errors(404, 422))
def rename_training(
    training_id: int, body: TrainingRename, request: Request, ctx: CanView, db: DB
) -> TrainingOut:
    """Cambia el nombre de un entrenamiento. Solo su dueño (403 para los demás, aunque lo vean).
    Queda auditado (`modificacion_entrenamiento`)."""
    t = _get_training(db, ctx, training_id)
    if t.user_id != ctx.user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Solo quien lanzó el entrenamiento puede cambiarle el nombre.",
        )
    name = _training_name(body.name)
    if name is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "El nombre no puede quedar vacío."
        )
    if name != t.name:
        audit.record(
            db,
            EventType.TRAINING_UPDATED,
            user_id=ctx.user.id,
            request=request,
            detail={"idEntrenamiento": t.id, "nombre": {"antes": t.name, "despues": name}},
        )
        t.name = name
        db.commit()
        db.refresh(t)
    return TrainingOut(**_training_out(t))


@router.get("/trainings/{training_id}", response_model=TrainingDetail, responses=errors(404))
def training_detail(training_id: int, ctx: CanViewResults, db: DB) -> TrainingDetail:
    """Comparación del entrenamiento en pantalla partida: clásicos (RF, XGBoost y el SVM de
    control) frente al cuántico (QSVC): F1 de CV, tiempos e hiperparámetros elegidos."""
    t = _get_training(db, ctx, training_id)
    models = {m.model_type.value: _model_summary(m) for m in t.models}
    return TrainingDetail(
        **_training_out(t),
        classical=[models[k] for k in CLASSICAL if k in models],
        quantum=[models[k] for k in ("qsvc",) if k in models],
    )


@router.get(
    "/trainings/{training_id}/results",
    response_model=TrainingResults,
    responses=errors(404),
)
def training_results(training_id: int, ctx: CanViewResults, db: DB) -> TrainingResults:
    """Resultados de un entrenamiento para el Panel: métricas de la validación cruzada (media y
    desvío entre pliegues), tiempos e hiperparámetros elegidos de cada modelo y, si se clasificó
    un conjunto etiquetado con él, las métricas sobre ese conjunto (la clasificación terminada
    más reciente) con su matriz de confusión. Nunca incluye datos de los conjuntos."""
    t = _get_training(db, ctx, training_id)
    by_type = {m.model_type.value: m for m in t.models}
    models = [_model_cv_result(by_type[k]) for k in MODEL_ORDER if k in by_type]
    jobs = (
        db.execute(
            select(DatasetClassification)
            .where(
                DatasetClassification.training_id == t.id,
                DatasetClassification.state == JobState.DONE,
                DatasetClassification.deleted_at.is_(None),
            )
            .order_by(DatasetClassification.id.desc())
        )
        .scalars()
        .all()
    )
    test = None
    labeled_count = 0
    for j in jobs:
        if not _can_see_job_results(ctx, j):
            continue
        try:
            detail = _classification_detail(db, j)
        except HTTPException:
            continue  # result file missing or altered: shown in its own screen
        if detail.labeled:
            labeled_count += 1
            test = test or detail
    return TrainingResults(
        **_training_out(t),
        models=models,
        test=test,
        labeled_classifications=labeled_count,
    )


def _mean_std(values: dict) -> dict[str, MeanStd]:
    return {
        k: MeanStd(mean=v["mean"], std=v["std"])
        for k, v in values.items()
        if isinstance(v, dict) and "mean" in v and "std" in v
    }


def _model_cv_result(m: TrainedModel) -> ModelCvResult:
    man = m.manifest
    summary = man["cv"].get("summary", {})
    s = _model_summary(m)
    return ModelCvResult(
        model_type=s.model_type,
        display_name=s.display_name,
        role=s.role,
        hyperparameters=s.hyperparameters,
        cv_folds=s.cv_folds,
        cv=_mean_std({k: v for k, v in summary.items() if k != "per_class"}),
        cv_per_class={c: _mean_std(v) for c, v in summary.get("per_class", {}).items()},
        cv_search_s=s.cv_search_s,
        cv_kernel_s=man["timing"].get("cv_kernel_s"),
        train_s=s.train_s,
        total_train_s=_total_train_s(s),
        qubits=s.qubits,
        flags=s.flags,
        deleted=s.deleted,
    )


def _training_report(t: Training) -> Report:
    rows = [
        [
            s.display_name,
            label(ROLE, s.role),
            "Cuántico" if m.model_type.value == "qsvc" else "Clásico",
            s.cv_f1_macro,
            s.cv_f1_macro_std,
            _total_train_s(s),
            s.cv_search_s,
            s.train_s,
            s.qubits,
            ", ".join(f"{k} = {v}" for k, v in s.hyperparameters.items()),
        ]
        for m, s in ((m, _model_summary(m)) for m in t.models)
    ]
    return Report(
        name=f"entrenamiento-{t.id}",
        title=f"Experimentos: {t.name} (entrenamiento #{t.id})",
        columns=[
            "Modelo",
            "Rol",
            "Tipo",
            "F1 macro (CV, media)",
            "F1 macro (CV, desvío)",
            "Entrenamiento (total) (s)",
            "Búsqueda CV (s)",
            "Ajuste final (s)",
            "Qubits",
            "Hiperparámetros elegidos",
        ],
        rows=rows,
        filters=[("Conjunto", t.dataset.name), ("Entrenamiento", f"#{t.id} · {t.name}")],
        audit_filters={"idEntrenamiento": t.id},
        decimals={3: 4, 4: 4, 5: 2, 6: 2, 7: 2},
        notes=[
            "F1 macro de la validación cruzada estratificada de 5 pliegues (media y desvío entre "
            "pliegues). El SVM clásico es el control del QSVC, no un cuarto paradigma."
        ],
    )


@router.get(
    "/trainings/{training_id}/export.csv",
    response_class=Response,
    responses={**CSV_RESPONSE, **errors(404)},
)
def export_training(training_id: int, request: Request, ctx: CanView, db: DB):
    """Comparación del entrenamiento en CSV para Excel."""
    report = _training_report(_get_training(db, ctx, training_id))
    return csv_report(db, report, actor=ctx.user.id, http=request)


@router.get(
    "/trainings/{training_id}/export.pdf",
    response_class=Response,
    responses={**PDF_RESPONSE, **errors(404)},
)
def export_training_pdf(training_id: int, request: Request, ctx: CanView, db: DB):
    """Comparación del entrenamiento en PDF."""
    report = _training_report(_get_training(db, ctx, training_id))
    return pdf_report(db, report, actor=ctx.user.id, actor_name=actor_name(ctx.user), http=request)


# --- dataset classification -----------------------------------------------------------------


def _job_out(j: DatasetClassification) -> dict:
    return dict(
        id=j.id,
        training_id=j.training_id,
        dataset_id=j.dataset_id,
        dataset_name=j.dataset.name,
        state=j.state,
        attempts=j.attempts,
        error=j.error,
        created_at=j.created_at,
        finished_at=j.finished_at,
        deleted=j.deleted_at is not None,
        user=j.user.username,
    )


def _get_job(db, ctx: AuthContext, job_id: int) -> DatasetClassification:
    j = db.get(DatasetClassification, job_id)
    if j is None or not _can_see_job(ctx, j):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La clasificación no existe.")
    return j


def _get_job_results(db, ctx: AuthContext, job_id: int) -> DatasetClassification:
    j = db.get(DatasetClassification, job_id)
    if j is None or not _can_see_job_results(ctx, j):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La clasificación no existe.")
    return j


@router.post(
    "/dataset-classifications",
    response_model=DatasetClassificationOut,
    status_code=status.HTTP_201_CREATED,
    responses=errors(404, 409),
)
def create_dataset_classification(
    body: DatasetClassificationCreate, request: Request, ctx: CanTrain, db: DB
) -> DatasetClassificationOut:
    """Encola la clasificación de un conjunto con los 4 modelos de un entrenamiento. El conjunto
    debe tener todos los atributos con que se entrenó."""
    t = _get_training(db, ctx, body.training_id)
    d = _get_dataset(db, ctx, body.dataset_id)
    if t.state != JobState.DONE or any(m.deleted_at for m in t.models) or len(t.models) != 4:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "El entrenamiento no terminó o sus modelos fueron eliminados."
        )
    if d.purpose != DatasetPurpose.CLASSIFICATION or d.deleted_at is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "El conjunto no es de clasificación o fue eliminado."
        )
    needed = t.models[0].manifest["data"]["features"]
    missing = [f for f in needed if f not in d.report["attributes"]]
    if missing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Al conjunto le faltan atributos del entrenamiento: "
            + ", ".join(missing[:10])
            + ("…" if len(missing) > 10 else "."),
        )
    j = DatasetClassification(training_id=t.id, dataset_id=d.id, user_id=ctx.user.id)
    db.add(j)
    db.flush()
    audit.record(
        db,
        EventType.DATASET_CLASSIFICATION_CREATED,
        user_id=ctx.user.id,
        request=request,
        detail={"idClasificacionConjunto": j.id, "idEntrenamiento": t.id, "idConjuntoDatos": d.id},
    )
    db.commit()
    db.refresh(j)
    return DatasetClassificationOut(**_job_out(j))


@router.get("/dataset-classifications", response_model=list[DatasetClassificationOut])
def list_dataset_classifications(ctx: CanView, db: DB) -> list[DatasetClassificationOut]:
    """Clasificaciones de conjuntos con su estado: las de los conjuntos visibles, o las de todos
    los usuarios con "ver todos los experimentos" (solo resultados)."""
    rows = (
        db.execute(select(DatasetClassification).order_by(DatasetClassification.id.desc()))
        .scalars()
        .all()
    )
    return [DatasetClassificationOut(**_job_out(j)) for j in rows if _can_see_job_results(ctx, j)]


def _result_frame(db, j: DatasetClassification):
    if j.state != JobState.DONE:
        raise HTTPException(status.HTTP_409_CONFLICT, "La clasificación todavía no terminó.")
    if j.path is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "El resultado fue eliminado con su conjunto de datos."
        )
    try:
        return storage.read_parquet(j.path, j.sha256)
    except storage.LabIntegrityError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


def _disagree_mask(frame) -> np.ndarray:
    preds = frame[[f"pred_{k}" for k in MODEL_ORDER]].astype(str).to_numpy()
    return (preds != preds[:, :1]).any(axis=1)


@router.get(
    "/dataset-classifications/{job_id}",
    response_model=DatasetClassificationDetail,
    responses=errors(404, 409, 503),
)
def dataset_classification_detail(
    job_id: int, ctx: CanViewResults, db: DB
) -> DatasetClassificationDetail:
    """Comparación en pantalla partida: conteos por clase, tiempo por flujo y, si el conjunto
    tiene etiqueta, F1, precisión, recall y matriz de confusión por modelo (calculados al leer
    el resultado). Con "ver todos los experimentos" se ven los de todos los usuarios."""
    return _classification_detail(db, _get_job_results(db, ctx, job_id))


def _classification_detail(db, j: DatasetClassification) -> DatasetClassificationDetail:
    frame = _result_frame(db, j)
    models = {m.model_type.value: m for m in j.training.models}
    classes = models["rf"].manifest["classes"]
    labeled = LABEL in frame.columns
    known = frame[LABEL].isin(classes).to_numpy() if labeled else np.zeros(len(frame), bool)
    summaries = {}
    for key in MODEL_ORDER:
        man = models[key].manifest
        pred = frame[f"pred_{key}"].astype(str)
        s = ModelResultSummary(
            model_type=key,
            display_name=man["display_name"],
            role=man["role"],
            counts={str(k): int(v) for k, v in pred.value_counts().sort_index().items()},
            time_per_flow_ms=float(frame[f"tiempo_ms_{key}"].iloc[0]) if len(frame) else 0.0,
        )
        if labeled and known.any():
            y_true, y_pred = frame[LABEL][known].astype(str), pred[known]
            p, r, f, _ = precision_recall_fscore_support(
                y_true, y_pred, labels=classes, zero_division=0
            )
            pm, rm, fm, _ = precision_recall_fscore_support(
                y_true, y_pred, labels=classes, average="macro", zero_division=0
            )
            s.f1_macro, s.precision_macro, s.recall_macro = float(fm), float(pm), float(rm)
            s.per_class = {
                c: {"precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i])}
                for i, c in enumerate(classes)
            }
            s.confusion_matrix = {
                "labels": classes,
                "matrix": confusion_matrix(y_true, y_pred, labels=classes).tolist(),
            }
        summaries[key] = s
    return DatasetClassificationDetail(
        **_job_out(j),
        rows=len(frame),
        labeled=labeled,
        rows_with_unknown_label=int((~known).sum()) if labeled else 0,
        disagreements=int(_disagree_mask(frame).sum()),
        classical=[summaries[k] for k in CLASSICAL],
        quantum=[summaries["qsvc"]],
    )


@router.get(
    "/dataset-classifications/{job_id}/disagreements",
    response_model=DisagreementPage,
    responses=errors(404, 409, 503),
)
def disagreements(
    job_id: int,
    ctx: CanView,
    db: DB,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> DisagreementPage:
    """Filas en las que los modelos no coinciden."""
    frame = _result_frame(db, _get_job(db, ctx, job_id))
    rows = frame[_disagree_mask(frame)]
    chunk = rows.iloc[(page - 1) * page_size : page * page_size]
    pseudo = [c for c in frame.columns if c.startswith(PSEUDO)]
    items = [
        DisagreementRow(
            row=int(r[ROW]),
            true_label=str(r[LABEL]) if LABEL in frame.columns else None,
            predictions={k: str(r[f"pred_{k}"]) for k in MODEL_ORDER},
            pseudonyms={c[len(PSEUDO) :]: str(r[c]) for c in pseudo},
        )
        for _, r in chunk.iterrows()
    ]
    return DisagreementPage(items=items, total=len(rows), page=page, page_size=page_size)


@router.get(
    "/dataset-classifications/{job_id}/export.csv",
    response_class=Response,
    responses={**CSV_RESPONSE, **errors(404, 409, 503)},
)
def export_dataset_classification(job_id: int, request: Request, ctx: CanView, db: DB):
    """Resultado por fila en CSV para Excel (clase y puntaje de cada modelo)."""
    j = _get_job(db, ctx, job_id)
    frame = _result_frame(db, j)
    pseudo = [c for c in frame.columns if c.startswith(PSEUDO)]
    names = {m.model_type.value: m.manifest["display_name"] for m in j.training.models}
    header = ["Fila", *[c[len(PSEUDO) :] for c in pseudo]]
    if LABEL in frame.columns:
        header.append("Etiqueta real")
    for k in MODEL_ORDER:
        header += [f"Clase {names.get(k, k)}", f"Puntaje {names.get(k, k)}"]
    header.append("Desacuerdo")
    mask = _disagree_mask(frame)
    rows = []
    for i, (_, r) in enumerate(frame.iterrows()):
        row = [int(r[ROW]), *[r[c] for c in pseudo]]
        if LABEL in frame.columns:
            row.append(r[LABEL])
        for k in MODEL_ORDER:
            row += [r[f"pred_{k}"], float(r[f"score_{k}"])]
        row.append(bool(mask[i]))
        rows.append(row)
    report = Report(
        name=f"clasificacion-conjunto-{j.id}",
        title=f"Experimentos: clasificación #{j.id} ({j.dataset.name})",
        columns=header,
        rows=rows,
        audit_filters={"idClasificacionConjunto": j.id},
    )
    return csv_report(db, report, actor=ctx.user.id, http=request)


@router.get(
    "/dataset-classifications/{job_id}/export.pdf",
    response_class=Response,
    responses={**PDF_RESPONSE, **errors(404, 409, 503)},
)
def export_dataset_classification_pdf(job_id: int, request: Request, ctx: CanViewResults, db: DB):
    """Comparación clásicos vs. cuántico en PDF: por modelo, F1, precisión y recall (si el
    conjunto tiene etiqueta), tiempo por flujo y cantidad por clase predicha."""
    d = dataset_classification_detail(job_id, ctx, db)
    models = [*d.classical, *d.quantum]
    classes = sorted({c for m in models for c in m.counts})
    rows = [
        [
            m.display_name,
            "Cuántico" if m.model_type == "qsvc" else "Clásico",
            label(ROLE, m.role),
            m.f1_macro,
            m.precision_macro,
            m.recall_macro,
            m.time_per_flow_ms,
            *[m.counts.get(c, 0) for c in classes],
        ]
        for m in models
    ]
    summary = f"{d.rows:,} filas clasificadas; {d.disagreements:,} con desacuerdo entre modelos."
    notes = [summary.replace(",", ".")]
    if not d.labeled:
        notes.append("El conjunto no tiene etiqueta: no hay F1, precisión ni recall.")
    report = Report(
        name=f"comparacion-{d.id}",
        title=f"Experimentos: comparación clásicos vs. cuántico (#{d.id})",
        columns=[
            "Modelo",
            "Tipo",
            "Rol",
            "F1 macro",
            "Precisión macro",
            "Recall macro",
            "Tiempo por flujo (ms)",
            *[f"Predichos {c}" for c in classes],
        ],
        rows=rows,
        filters=[("Conjunto clasificado", d.dataset_name), ("Entrenamiento", f"#{d.training_id}")],
        audit_filters={"idClasificacionConjunto": d.id},
        decimals={3: 4, 4: 4, 5: 4, 6: 3},
        notes=notes,
    )
    return pdf_report(db, report, actor=ctx.user.id, actor_name=actor_name(ctx.user), http=request)
