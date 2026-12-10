"""Parent side of the retraining job (item 9): claim, build the verdict flows from the database,
run the child (app.trainer.jobs.run_retraining) with a time limit, register the new models
INACTIVE in `modelo` (path "lab:reentrenamientos/<id>/<algorithm>") and audit the end."""

import logging
import os
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.enums import EventType, JobState, Task
from app.db.models import Model, Retraining
from app.lab import storage
from app.registry.manifest import file_sha256, parse_manifest
from app.registry.scan import manifest_metrics
from app.services import audit, queues
from app.services import retraining as svc
from app.trainer import jobs

log = logging.getLogger("risqit.trainer")


def _finish(db: Session, job: Retraining, detail: dict) -> None:
    audit.record(
        db,
        EventType.TRAINING_FINISHED,
        user_id=None,
        detail={"idReentrenamiento": job.id, "estado": job.state.value, **detail},
    )
    db.commit()


def _fail(db: Session, job_id: int, message: str) -> None:
    state = queues.fail(db, Retraining, job_id, message)
    job = db.get(Retraining, job_id)
    if state == JobState.FAILED:
        _finish(db, job, {"error": job.error})


def _reference(db: Session) -> Model | None:
    """An active multiclass model: its manifest gives the attributes and the hashes of the
    common test set the new models must be evaluated on."""
    return (
        db.execute(
            select(Model).where(Model.active, Model.task == Task.MULTICLASS).order_by(Model.id)
        )
        .scalars()
        .first()
    )


def register(db: Session, job: Retraining, key: str, folder: Path, manifest: dict) -> Model:
    manifest = svc.complete_manifest(manifest, key, job)
    info = parse_manifest(manifest, manifest["version_id"])
    rel = svc.model_path(job.id, key)
    final = Path(get_settings().lab_dir) / rel.removeprefix("lab:")
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists():
        shutil.rmtree(final)
    os.replace(folder, final)
    for name, expected in (
        ("model.joblib", info.model_sha256),
        ("test_predictions.parquet", info.predictions_sha256),
    ):
        if file_sha256(final / name) != expected:
            raise RuntimeError(f"integridad: {name} cambió al moverlo")
    model = Model(
        version=info.version,
        model_type=info.model_type,
        task=info.task,
        size=info.size,
        attack_proportion=info.attack_proportion,
        path=rel,
        sha256=info.model_sha256,
        predictions_sha256=info.predictions_sha256,
        manifest=manifest,
        artifact_verified=True,
        retraining_id=job.id,
    )
    db.add(model)
    db.flush()
    for metric in manifest_metrics(manifest):
        metric.model_id = model.id
        db.add(metric)
    return model


def process_retraining(
    factory: sessionmaker,
    config_path: str,
    target: Callable = jobs.run_retraining,
    timeout_s: float | None = None,
    min_timeout_s: float = 0.0,
) -> bool:
    settings = get_settings()
    with factory() as db:
        claimed = queues.claim(db, Retraining)
        if claimed is None:
            return False
        job_id, _ = claimed
        job = db.get(Retraining, job_id)
        ref = _reference(db)
        entry, reason = svc.base_entry(job.condition)
        if ref is None or entry is None:
            _fail(db, job_id, reason or "No hay modelos multiclase activos.")
            return True
        data = ref.manifest.get("data", {})
        spec = {
            "keys": list(svc.keys_for(job.classic_only)),
            "features": list(data.get("features", [])),
            "schema_sha256": data.get("schema_sha256"),
            "test_content_sha256": data.get("test_content_sha256"),
        }
        test_path = Path(settings.testset_dir) / "test.parquet"
        base_path = Path(settings.retrain_dir) / f"{job.condition}.parquet"
        if not spec["test_content_sha256"] or not test_path.is_file():
            _fail(db, job_id, "El conjunto de prueba común no está disponible (make testset).")
            return True
        try:
            verdicts = svc.verdict_frame(db, job, spec["features"])
        except svc.RetrainingError as exc:
            _fail(db, job_id, str(exc))
            return True
        timeout = timeout_s or max(min_timeout_s or _setting_timeout(db), 3 * (job.estimate_s or 0))
    staging = storage.staging_path("")
    staging.mkdir(parents=True)
    verdict_path = staging / "veredictos.parquet"
    verdicts.to_parquet(verdict_path, index=False)
    args = (
        jobs.FileRef(str(base_path), entry["sha256"]),
        jobs.FileRef(str(verdict_path), file_sha256(verdict_path)),
        jobs.FileRef(str(test_path), file_sha256(test_path)),
        spec,
        config_path,
        str(staging),
    )
    kind, payload = jobs.run_with_timeout(target, args, timeout)
    try:
        with factory() as db:
            job = db.get(Retraining, job_id)
            if kind != "ok":
                _fail(db, job_id, payload)
                log.warning("Reentrenamiento %s: %s", job_id, payload)
                return True
            try:
                versions = {
                    key: register(db, job, key, Path(folder), manifest).version
                    for key, folder, manifest in payload
                }
            except Exception as exc:  # a bad manifest or a move error: nothing registered
                db.rollback()
                _fail(db, job_id, f"No se pudieron registrar los modelos: {exc}"[:1000])
                return True
            job.state, job.finished_at, job.error = JobState.DONE, datetime.now(UTC), None
            db.commit()
            _finish(db, job, {"versiones": versions})
            log.info("Reentrenamiento %s completado: %s", job_id, versions)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return True


def _setting_timeout(db: Session) -> float:
    from app.trainer.__main__ import _timeout_s

    return _timeout_s(db)
