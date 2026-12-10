from datetime import datetime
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
from app.registry.manifest import condition_id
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


class EvolutionVersion(BaseModel):
    number: int  # 1 = the reference experiment's model
    version: str
    retraining_id: int | None
    verdicts: int | None  # verdicts the retraining used
    f1_macro: float | None  # common test set
    accuracy: float | None
    registered_at: datetime
    activated_at: datetime | None  # None: never activated ("no activada")
    active: bool
    artifact_verified: bool


class Evolution(BaseModel):
    model_type: ModelType
    display_name: str
    condition: str
    versions: list[EvolutionVersion]


@router.get("/evolution", response_model=list[Evolution])
def model_evolution(ctx: CanView, db: DB) -> list[Evolution]:
    """Versiones de cada modelo multiclase activo (item 10): la 1 es el modelo del experimento de
    referencia de la condición activa; las siguientes, sus reentrenamientos con veredictos. F1
    macro sobre el conjunto de prueba común; las nunca activadas van como «no activada»."""
    out = []
    for active in db.execute(
        select(Model).where(Model.active, Model.task == Task.MULTICLASS).order_by(Model.model_type)
    ).scalars():
        same = (
            db.execute(
                select(Model)
                .where(
                    Model.model_type == active.model_type,
                    Model.task == Task.MULTICLASS,
                    Model.size == active.size,
                    Model.attack_proportion == active.attack_proportion,
                )
                .order_by(Model.retraining_id.is_not(None), Model.id)
            )
            .scalars()
            .all()
        )
        reference = [m for m in same if m.retraining_id is None][:1]
        chain = reference + [m for m in same if m.retraining_id is not None]
        versions = []
        for number, m in enumerate(chain, start=1):
            metrics = (m.manifest.get("test") or {}).get("metrics") or {}
            versions.append(
                EvolutionVersion(
                    number=number,
                    version=m.version,
                    retraining_id=m.retraining_id,
                    verdicts=(m.manifest.get("retraining") or {}).get("verdicts"),
                    f1_macro=metrics.get("f1_macro"),
                    accuracy=metrics.get("accuracy"),
                    registered_at=m.registered_at,
                    activated_at=m.activated_at,
                    active=m.active,
                    artifact_verified=m.artifact_verified,
                )
            )
        out.append(
            Evolution(
                model_type=active.model_type,
                display_name=active.manifest.get("display_name", active.model_type.value),
                condition=condition_id(active.task, active.size, active.attack_proportion),
                versions=versions,
            )
        )
    return out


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
