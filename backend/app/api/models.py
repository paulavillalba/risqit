from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.api.schemas import ModelOut, model_out
from app.config import get_settings
from app.db.enums import ModelType, Permission, Task
from app.db.models import Model
from app.registry import scan as registry_scan
from app.registry.store import ActiveModels, get_store
from app.services import models as model_service
from app.services.auth import AuthContext

router = APIRouter(prefix="/models", tags=["models"])
CanView = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_DASHBOARD))]
CanConfigure = Annotated[AuthContext, Depends(require_permission(Permission.EDIT_SETTINGS))]
Store = Annotated[ActiveModels, Depends(get_store)]


class ModelDetail(ModelOut):
    """Training parameters from the manifest (shown on the Configuración page)."""

    hyperparameters: dict[str, Any]
    convergence: dict[str, Any] | None
    flags: dict[str, Any] | None
    clipping: dict[str, Any] | None
    seeds: dict[str, Any] | None
    environment: dict[str, Any] | None
    circuit: dict[str, Any] | None
    features: list[str]


class ScanOut(BaseModel):
    registered: list[str]
    rejected: list[dict[str, str]]
    already_registered: int
    activated: list[str]
    results_only: list[str]  # registered from results/referencia/ without their artifact
    verified: list[str]  # results-only models whose artifact was verified by this scan


def get_model(db, version: str) -> Model:
    row = db.execute(select(Model).where(Model.version == version)).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El modelo no existe.")
    return row


@router.get("", response_model=list[ModelOut])
def list_models(
    ctx: CanView, db: DB, task: Task | None = None, model_type: ModelType | None = None
) -> list[ModelOut]:
    """Modelos registrados (las 28 condiciones × 4 algoritmos de la r = 0)."""
    stmt = select(Model).order_by(Model.task, Model.size, Model.attack_proportion, Model.id)
    if task is not None:
        stmt = stmt.where(Model.task == task)
    if model_type is not None:
        stmt = stmt.where(Model.model_type == model_type)
    return [model_out(m) for m in db.execute(stmt).scalars()]


@router.get("/{version}", response_model=ModelDetail, responses=errors(404))
def model_detail(version: str, ctx: CanView, db: DB) -> ModelDetail:
    """Un modelo con sus parámetros de entrenamiento (del manifiesto)."""
    m = get_model(db, version)
    raw = m.manifest
    return ModelDetail(
        **model_out(m).model_dump(),
        hyperparameters=raw.get("hyperparameters") or {},
        convergence=raw.get("convergence"),
        flags=raw.get("flags"),
        clipping=raw.get("clipping"),
        seeds=raw.get("seeds"),
        environment=raw.get("environment"),
        circuit=raw.get("circuit"),
        features=list(raw["data"]["features"]),
    )


@router.post("/scan", response_model=ScanOut)
def scan_models(request: Request, ctx: CanConfigure, db: DB, store: Store) -> ScanOut:
    """Registra los artefactos nuevos de /artifacts (verifica SHA-256; rechaza y audita) y los
    modelos del experimento de referencia que solo tienen sus resultados (results/referencia/);
    verifica el artefacto de los que antes estaban solo con resultados."""
    settings = get_settings()
    report = registry_scan.scan(
        db,
        Path(settings.artifacts_dir),
        Path(settings.results_dir),
        actor=ctx.user.id,
        request=request,
    )
    if report.activated or report.verified:
        model_service.load_active(db, store)
    return ScanOut(**report.__dict__)
