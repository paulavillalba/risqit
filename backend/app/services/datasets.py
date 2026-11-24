"""Datasets of the lab: limits, dry-run analysis, confirmation, deletion and retention purge.

The raw upload lives only in memory during a request. Confirming re-analyzes the same bytes
(the browser resends the file automatically) and requires the same SHA-256 as the dry run;
only the processed table is written, under an id-based path in the lab volume.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.enums import DatasetPurpose, DeletionReason, EventType, JobState, SettingKey
from app.db.models import (
    Dataset,
    DatasetClass,
    DatasetClassification,
    Setting,
    TrainedModel,
    Training,
)
from app.lab import analysis, storage
from app.services import audit


class DatasetConflictError(RuntimeError):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def limits(db: Session) -> analysis.Limits:
    values = dict(db.execute(select(Setting.key, Setting.value)).all())
    return analysis.Limits(
        max_mb=int(values[SettingKey.DATASET_MAX_MB]),
        min_attributes=int(values[SettingKey.DATASET_MIN_ATTRIBUTES]),
        max_classes=int(values[SettingKey.DATASET_MAX_CLASSES]),
        min_rows_per_class=int(values[SettingKey.DATASET_MIN_ROWS_PER_CLASS]),
        max_train_rows=int(values[SettingKey.DATASET_MAX_TRAIN_ROWS]),
        max_classify_rows=int(values[SettingKey.DATASET_MAX_CLASSIFY_ROWS]),
        retention_days=int(values[SettingKey.DATASET_RETENTION_DAYS]),
    )


def analyze(
    db: Session,
    content: bytes,
    purpose: DatasetPurpose,
    label_column: str | None,
    pseudonymize: list[str],
    keep_ports: list[str] = (),  # type: ignore[assignment]
) -> analysis.Analysis:
    settings = get_settings()
    return analysis.analyze(
        content,
        purpose.value,
        label_column,
        pseudonymize,
        limits(db),
        settings.pseudonym_secret,
        Path(settings.results_dir),
        list(keep_ports),
    )


def confirm(
    db: Session,
    *,
    user_id: int,
    name: str,
    content: bytes,
    purpose: DatasetPurpose,
    label_column: str | None,
    pseudonymize: list[str],
    expected_raw_sha256: str,
    keep_ports: list[str] = (),  # type: ignore[assignment]
    request: Request | None,
) -> tuple[Dataset | None, analysis.Analysis]:
    result = analyze(db, content, purpose, label_column, pseudonymize, keep_ports)
    if result.report.raw_sha256 != expected_raw_sha256.lower():
        raise DatasetConflictError(
            "El archivo no es el mismo que se analizó (la huella SHA-256 no coincide)."
        )
    if not result.report.ok:
        return None, result
    report = result.report
    staged, sha = storage.write_parquet_staged(result.frame)
    try:
        dataset = Dataset(
            user_id=user_id,
            name=name.strip(),
            purpose=purpose,
            label_column=report.label_column,
            raw_sha256=report.raw_sha256,
            sha256=sha,
            path="pendiente",
            raw_rows=report.rows_raw,
            raw_columns=report.columns_raw,
            rows=report.rows_final,
            columns=len(report.attributes),
            report=report.model_dump(mode="json"),
            expires_at=now() + timedelta(days=limits(db).retention_days),
        )
        db.add(dataset)
        db.flush()
        dataset.path = storage.dataset_path(dataset.id)
        for cls in report.classes:
            db.add(DatasetClass(dataset_id=dataset.id, name=cls.name, count=cls.rows_after))
        audit.record(
            db,
            EventType.DATASET_UPLOADED,
            user_id=user_id,
            request=request,
            detail={
                "idConjuntoDatos": dataset.id,
                "nombre": dataset.name,
                "proposito": purpose.value,
                "hashOrigen": report.raw_sha256,
                "hash": sha,
                "filas": report.rows_final,
                "atributos": len(report.attributes),
                "excluidas": [c.name for c in report.columns if c.role == "excluida"],
                "seudonimizadas": [c.name for c in report.columns if c.role == "seudonimizada"],
                # port columns kept on the analyst's request (a documented shortcut)
                "puertosIncluidos": report.ports_kept,
            },
        )
        db.flush()
        storage.place(staged, dataset.path)
        db.commit()
    except Exception:
        db.rollback()
        staged.unlink(missing_ok=True)
        if "dataset" in locals() and dataset.id is not None:
            storage.remove(storage.dataset_path(dataset.id))
        raise
    return dataset, result


def busy(db: Session, dataset: Dataset) -> bool:
    active = (JobState.PENDING, JobState.RUNNING)
    trainings = db.execute(
        select(Training.id).where(Training.dataset_id == dataset.id, Training.state.in_(active))
    ).first()
    jobs = db.execute(
        select(DatasetClassification.id).where(
            DatasetClassification.dataset_id == dataset.id, DatasetClassification.state.in_(active)
        )
    ).first()
    return trainings is not None or jobs is not None


def delete(
    db: Session,
    dataset: Dataset,
    reason: DeletionReason,
    *,
    actor: int | None,
    request: Request | None = None,
) -> None:
    """Remove the files (dataset, models trained with it, results computed on it); keep the
    record, the lineage and the metrics stored in the manifests."""
    if dataset.deleted_at is not None:
        return
    if busy(db, dataset):
        raise DatasetConflictError(
            "Hay un entrenamiento o una clasificación en curso con este conjunto."
        )
    t = now()
    removed_models, removed_results = [], []
    if dataset.purpose == DatasetPurpose.TRAINING:
        models = db.execute(
            select(TrainedModel)
            .join(Training)
            .where(Training.dataset_id == dataset.id, TrainedModel.deleted_at.is_(None))
        ).scalars()
        for model in models:
            storage.remove(model.path)
            model.path, model.deleted_at = None, t
            removed_models.append(model.id)
    jobs = db.execute(
        select(DatasetClassification).where(
            DatasetClassification.dataset_id == dataset.id,
            DatasetClassification.deleted_at.is_(None),
        )
    ).scalars()
    for job in jobs:
        storage.remove(job.path)
        job.path, job.deleted_at = None, t
        removed_results.append(job.id)
    storage.remove(dataset.path)
    dataset.path, dataset.deleted_at, dataset.deletion_reason = None, t, reason
    audit.record(
        db,
        EventType.DATASET_DELETED,
        user_id=actor,
        request=request,
        detail={
            "idConjuntoDatos": dataset.id,
            "nombre": dataset.name,
            "motivo": reason.value,
            "modelosEliminados": removed_models,
            "resultadosEliminados": removed_results,
        },
    )
    db.commit()


def purge_expired(db: Session) -> list[int]:
    """Daily retention purge (run by the quantum worker). Busy datasets wait for the next run."""
    expired = (
        db.execute(select(Dataset).where(Dataset.deleted_at.is_(None), Dataset.expires_at <= now()))
        .scalars()
        .all()
    )
    purged = []
    for dataset in expired:
        try:
            delete(db, dataset, DeletionReason.RETENTION, actor=None)
            purged.append(dataset.id)
        except DatasetConflictError:
            db.rollback()
    return purged
