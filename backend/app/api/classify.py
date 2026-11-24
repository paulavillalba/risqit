from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from pydantic import BaseModel, ConfigDict, Field

from app.api.config import setting_value
from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.api.schemas import ClassificationOut
from app.db.enums import EventType, FlowOrigin, Permission, SettingKey, Task, TrafficClass
from app.db.models import ClassificationRequest
from app.registry.store import ActiveModels, get_store
from app.registry.testset import TESTSET, TestSetUnavailableError
from app.services import audit
from app.services import classification as svc
from app.services.auth import AuthContext
from app.services.results import load_requests, to_out
from app.services.validation import Problem, RowValidationError, parse_batch, parse_pasted_row

router = APIRouter(tags=["classify"])
CanClassify = Annotated[AuthContext, Depends(require_permission(Permission.CLASSIFY))]
Store = Annotated[ActiveModels, Depends(get_store)]

UPLOAD_CHUNK = 64 * 1024


class TestFlow(BaseModel):
    flow_id: int
    true_label: TrafficClass
    family: str


class TestFlowPage(BaseModel):
    items: list[TestFlow]
    total: int
    page: int
    page_size: int


class AttributeValue(BaseModel):
    name: str
    value: float


class TestFlowDetail(BaseModel):
    flow_id: int
    true_label: TrafficClass
    family: str
    attributes: list[AttributeValue] | None = Field(
        description="Los 68 atributos en el orden del esquema; null si el conjunto de prueba no "
        "está disponible (ver `attributes_unavailable`)."
    )
    attributes_unavailable: str | None = None


class AttributeList(BaseModel):
    task: Task
    features: list[str] = Field(description="Atributos que esperan los modelos activos, en orden.")


class TestFlowRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"flow_id": 1, "task": "binaria"}]})
    flow_id: int
    task: Task


class ManualRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "task": "multiclase",
                    "csv_row": "Flow Duration,Total Fwd Packets,...\n1200,4,...",
                }
            ]
        }
    )
    task: Task
    csv_row: str = Field(
        min_length=1,
        max_length=20_000,
        description="Una fila CSV; opcionalmente con la línea de encabezado.",
    )


class ProblemOut(BaseModel):
    attribute: str | None
    problem: str


class ValidationFailure(BaseModel):
    message: str
    errors: list[ProblemOut]


class InvalidRow(BaseModel):
    row: int
    errors: list[ProblemOut]


class BatchOut(BaseModel):
    batch_id: str | None
    file_name: str
    total_rows: int
    valid_rows: int
    invalid_rows: list[InvalidRow]
    qsvc_enqueued: int
    qsvc_skipped: int
    request_ids: list[int]
    summary: dict[str, dict[str, int]]


def _problems(problems: list[Problem]) -> list[ProblemOut]:
    return [ProblemOut(attribute=p.attribute, problem=p.problem) for p in problems]


def _unavailable(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))


@router.get("/test-flows", response_model=TestFlowPage, responses=errors(503))
def test_flows(
    ctx: CanClassify,
    store: Store,
    task: Task,
    label: TrafficClass | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> TestFlowPage:
    """Flujos del conjunto de prueba común, con su etiqueta real en la tarea."""
    try:
        models = svc.active_models(store, task)
    except svc.ModelsUnavailableError as exc:
        raise _unavailable(exc) from exc
    flows = models[next(iter(models))].predictions
    if label is not None:
        flows = flows[flows["y_true"] == label.value]
    chunk = flows.iloc[(page - 1) * page_size : page * page_size]
    items = [
        TestFlow(flow_id=int(i), true_label=TrafficClass(str(r["y_true"])), family=str(r["family"]))
        for i, r in chunk.iterrows()
    ]
    return TestFlowPage(items=items, total=len(flows), page=page, page_size=page_size)


@router.get("/test-flows/{flow_id}", response_model=TestFlowDetail, responses=errors(404, 503))
def test_flow_detail(flow_id: int, ctx: CanClassify, store: Store, task: Task) -> TestFlowDetail:
    """Un flujo de prueba con sus 68 atributos, leídos del conjunto de prueba común (montado
    de solo lectura y verificado contra las huellas de los manifiestos de los modelos activos)."""
    try:
        models = svc.active_models(store, task)
    except svc.ModelsUnavailableError as exc:
        raise _unavailable(exc) from exc
    flows = models[next(iter(models))].predictions
    if flow_id not in flows.index:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El flujo no está en el conjunto de prueba.")
    r = flows.loc[flow_id]
    attributes, reason = None, None
    try:
        values = TESTSET.get(store).attributes(flow_id)
        if values is not None:
            attributes = [AttributeValue(name=k, value=v) for k, v in values.items()]
        else:
            reason = "El flujo no está en el conjunto de prueba montado."
    except TestSetUnavailableError as exc:
        reason = str(exc)
    return TestFlowDetail(
        flow_id=flow_id,
        true_label=TrafficClass(str(r["y_true"])),
        family=str(r["family"]),
        attributes=attributes,
        attributes_unavailable=reason,
    )


@router.get("/classify/attributes", response_model=AttributeList, responses=errors(503))
def classify_attributes(ctx: CanClassify, store: Store, task: Task) -> AttributeList:
    """Nombres de los atributos que esperan los modelos activos (formulario del registro
    manual), en el orden del esquema."""
    try:
        models = svc.active_models(store, task)
    except svc.ModelsUnavailableError as exc:
        raise _unavailable(exc) from exc
    return AttributeList(task=task, features=svc.features_of(models))


@router.post(
    "/classify/test-flow",
    response_model=ClassificationOut,
    status_code=status.HTTP_201_CREATED,
    responses=errors(404, 503),
)
def classify_test_flow(
    body: TestFlowRequest, ctx: CanClassify, db: DB, store: Store
) -> ClassificationOut:
    """Clasifica un flujo de prueba: respuesta inmediata de los 3 modelos + la etiqueta real."""
    try:
        request = svc.classify_test_flow(db, store, ctx.user.id, body.task, body.flow_id)
    except svc.ModelsUnavailableError as exc:
        raise _unavailable(exc) from exc
    except svc.TestFlowNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return to_out(db, load_requests(db, [request.id]))[0]


@router.post(
    "/classify/manual",
    response_model=ClassificationOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        **errors(503),
        422: {
            "model": ValidationFailure,
            "description": "La fila no es válida: atributos con problemas.",
        },
    },
)
def classify_manual(
    body: ManualRequest, ctx: CanClassify, db: DB, store: Store
) -> ClassificationOut:
    """Registro propio: RF y XGBoost responden al instante; el QSVC queda `pendiente`."""
    try:
        models = svc.active_models(store, body.task)
        values = parse_pasted_row(body.csv_row, svc.features_of(models))
    except svc.ModelsUnavailableError as exc:
        raise _unavailable(exc) from exc
    except RowValidationError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ValidationFailure(
                message="La fila no es válida.", errors=_problems(exc.problems)
            ).model_dump(),
        ) from exc
    requests, _ = svc.classify_rows(
        db, store, ctx.user.id, body.task, [values], origin=FlowOrigin.MANUAL
    )
    return to_out(db, load_requests(db, [requests[0].id]), with_features=True)[0]


@router.post(
    "/classify/batch",
    response_model=BatchOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        **errors(413, 503),
        422: {"model": ValidationFailure, "description": "El archivo o sus filas no son válidos."},
    },
)
async def classify_batch(
    request: Request,
    ctx: CanClassify,
    db: DB,
    store: Store,
    task: Annotated[Task, Form()],
    file: Annotated[UploadFile, File()],
) -> BatchOut:
    """Lote CSV (con encabezado): RF y XGBoost al instante; el QSVC se encola hasta el tope
    configurado de filas. Las filas inválidas se informan y no se clasifican."""
    max_mb = setting_value(db, SettingKey.BATCH_MAX_MB)
    limit = max_mb * 1024 * 1024
    content = bytearray()
    while chunk := await file.read(UPLOAD_CHUNK):
        content.extend(chunk)
        if len(content) > limit:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE, f"El archivo supera el máximo de {max_mb} MB."
            )
    try:
        models = svc.active_models(store, task)
        parsed = parse_batch(bytes(content), svc.features_of(models))
    except svc.ModelsUnavailableError as exc:
        raise _unavailable(exc) from exc
    except RowValidationError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ValidationFailure(
                message="El archivo no es válido.", errors=_problems(exc.problems)
            ).model_dump(),
        ) from exc
    invalid = [InvalidRow(row=n, errors=_problems(p)) for n, p in parsed.invalid]
    if not parsed.rows:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ValidationFailure(
                message="Ninguna fila es válida.",
                errors=[
                    ProblemOut(attribute=None, problem=f"fila {r.row}: {e.problem}")
                    for r in invalid[:50]
                    for e in r.errors
                ],
            ).model_dump(),
        )
    qsvc_limit = setting_value(db, SettingKey.BATCH_MAX_QSVC_ROWS)
    requests, batch_id = svc.classify_rows(
        db,
        store,
        ctx.user.id,
        task,
        [v for _, v in parsed.rows],
        origin=FlowOrigin.BATCH,
        qsvc_limit=qsvc_limit,
    )
    enqueued = min(qsvc_limit, len(requests))
    name = (file.filename or "lote.csv")[:200]
    audit.record(
        db,
        EventType.BATCH_CLASSIFIED,
        user_id=ctx.user.id,
        request=request,
        detail={
            "lote": str(batch_id),
            "archivo": name,
            "tarea": task.value,
            "filas": len(parsed.rows) + len(parsed.invalid),
            "validas": len(parsed.rows),
            "invalidas": len(parsed.invalid),
            "qsvcEncoladas": enqueued,
        },
    )
    db.commit()
    return BatchOut(
        batch_id=str(batch_id),
        file_name=name,
        total_rows=len(parsed.rows) + len(invalid),
        valid_rows=len(parsed.rows),
        invalid_rows=invalid,
        qsvc_enqueued=enqueued,
        qsvc_skipped=len(requests) - enqueued,
        request_ids=[r.id for r in requests],
        summary=svc.summarize(requests, svc.active_models(store, task)),
    )


@router.get(
    "/classifications/{request_id}", response_model=ClassificationOut, responses=errors(404)
)
def get_classification(request_id: int, ctx: CanClassify, db: DB) -> ClassificationOut:
    """Estado y resultados de una solicitud (la interfaz consulta aquí el QSVC pendiente)."""
    if db.get(ClassificationRequest, request_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La solicitud no existe.")
    return to_out(db, load_requests(db, [request_id]), with_features=True)[0]
