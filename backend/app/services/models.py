"""Active models: loading into memory and the atomic switch (RF-CFG-01).

Order of a switch: (1) load and verify the new artifact in memory, without publishing it;
(2) one transaction turns the old row off and the new one on, and is committed; (3) only then
the in-memory store is swapped. If (1) or (2) fails, neither the database nor the memory changes.
"""

import logging
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.enums import EventType, ModelType, Task
from app.db.models import Model
from app.registry import loader
from app.registry.loader import ArtifactIntegrityError, ArtifactMissingError, LoadedModel
from app.registry.store import CLASSIFYING_TYPES, ActiveModels
from app.services import audit

log = logging.getLogger("risqit.models")


RESULTS_ONLY = (
    "Modelo del experimento de referencia registrado solo con sus resultados (sin el artefacto): "
    "el Panel lo muestra, pero para clasificar hay que obtener los modelos (README, «Obtener los "
    "modelos del experimento de referencia») y volver a escanear."
)


class ModelUnavailableError(RuntimeError):
    pass


def artifacts_root() -> Path:
    return Path(get_settings().artifacts_dir)


def audit_integrity(
    db: Session,
    exc: ArtifactIntegrityError,
    *,
    stage: str,
    actor=None,
    request: Request | None = None,
) -> None:
    audit.record(
        db,
        EventType.ARTIFACT_REJECTED,
        user_id=actor,
        request=request,
        detail={
            "version": exc.version,
            "archivo": exc.file,
            "etapa": stage,
            "motivo": "SHA-256 no coincide con el registrado",
            "esperado": exc.expected,
            "obtenido": exc.actual,
        },
    )


def load_verified(db: Session, row: Model, *, actor=None, request=None) -> LoadedModel:
    """Load an artifact after verifying it; an integrity failure is audited (committed)."""
    try:
        return loader.load(artifacts_root(), row)
    except ArtifactIntegrityError as exc:
        db.rollback()
        audit_integrity(db, exc, stage="carga", actor=actor, request=request)
        db.commit()
        raise


def load_active(db: Session, store: ActiveModels) -> None:
    """Load every active classifying model into memory (API startup). A model that cannot be
    loaded is marked unavailable with the reason; the others still load."""
    rows = db.execute(select(Model).where(Model.active)).scalars().all()
    for row in rows:
        if row.model_type not in CLASSIFYING_TYPES:
            continue
        if not row.artifact_verified:
            store.mark_unavailable(row.model_type, row.task, RESULTS_ONLY)
            continue
        try:
            store.swap(load_verified(db, row))
        except ArtifactMissingError as exc:
            store.mark_unavailable(
                row.model_type, row.task, f"Falta el artefacto: {exc}. ¿Está montado ./artifacts?"
            )
        except ArtifactIntegrityError as exc:
            store.mark_unavailable(
                row.model_type, row.task, f"El artefacto no pasó la verificación: {exc}."
            )
        except Exception as exc:  # a corrupt joblib, a missing dependency...
            log.exception("No se pudo cargar %s.", row.version)
            store.mark_unavailable(
                row.model_type, row.task, f"No se pudo cargar {row.version}: {exc}"
            )


def mark_active_unavailable(db: Session, store: ActiveModels, reason: str) -> None:
    """Every active classifying model is unavailable for the same reason (an empty mount)."""
    for row in db.execute(select(Model).where(Model.active)).scalars():
        if row.model_type in CLASSIFYING_TYPES:
            store.mark_unavailable(row.model_type, row.task, reason)


def log_startup_report(store: ActiveModels) -> None:
    """One line per algorithm and task: loaded (INFO) or why not (ERROR)."""
    for task in Task:
        for model_type in CLASSIFYING_TYPES:
            loaded = store.get(model_type, task)
            if loaded is not None:
                log.info(
                    "Modelo activo cargado: %s %s (%s).",
                    model_type.value,
                    task.value,
                    loaded.version,
                )
            else:
                reason = store.unavailable.get(
                    (model_type, task), "no hay modelo activo en la base."
                )
                log.error(
                    "Modelo activo NO cargado: %s %s. %s", model_type.value, task.value, reason
                )


def set_active(
    db: Session,
    store: ActiveModels,
    model_type: ModelType,
    task: Task,
    version: str,
    *,
    actor: int,
    request: Request,
) -> Model:
    new = db.execute(select(Model).where(Model.version == version)).scalar_one_or_none()
    if new is None or new.model_type != model_type or new.task != task:
        raise LookupError("La versión no existe o no corresponde a ese algoritmo y tarea.")
    if model_type not in CLASSIFYING_TYPES:
        raise ValueError("El SVM clásico (control) no clasifica: no tiene modelo activo.")
    if not new.artifact_verified:
        raise ModelUnavailableError(RESULTS_ONLY)
    loaded = load_verified(db, new, actor=actor, request=request)  # (1) may raise; nothing changed
    old = db.execute(
        select(Model).where(Model.model_type == model_type, Model.task == task, Model.active)
    ).scalar_one_or_none()
    if old is not None and old.id != new.id:
        old.active = False
        db.flush()  # the partial unique index allows only one active row
    new.active = True
    # A version activated before coming back (item 10): a rollback, audited as such.
    rollback = new.activated_at is not None and (old is None or old.id != new.id)
    if new.activated_at is None:
        new.activated_at = datetime.now(UTC)  # first activation (migration 0013)
    audit.record(
        db,
        EventType.ACTIVE_MODEL_CHANGED,
        user_id=actor,
        request=request,
        detail={
            "tipo": model_type.value,
            "tarea": task.value,
            "antes": old.version if old else None,
            "despues": new.version,
            "reversion": rollback,
        },
    )
    db.commit()  # (2)
    store.swap(loaded)  # (3)
    return new
