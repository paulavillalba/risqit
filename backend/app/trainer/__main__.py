"""Trainer service: `python -m app.trainer` (same image as the API).

One job at a time from two queues, oldest training first: `entrenamiento` (the 4 models with the
experiment's pipeline and search) and `clasificacionConjunto` (classify a dataset with a
training's models). Each job runs in a child process with a time limit
(entrenamiento_tiempo_maximo_min); attempts: 2 for trainings, 3 for classifications; jobs left
`en_proceso` are recovered at startup. Heartbeat in `trabajador`.
"""

import logging
import signal
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.enums import EventType, JobState, ModelType, SettingKey, WorkerType
from app.db.models import DatasetClassification, Retraining, Setting, TrainedModel, Training
from app.db.session import get_engine
from app.lab import storage
from app.registry import mounts
from app.services import audit, queues
from app.trainer import jobs

log = logging.getLogger("risqit.trainer")
NAME = "entrenamiento"


def _timeout_s(db: Session) -> float:
    minutes = db.execute(
        select(Setting.value).where(Setting.key == SettingKey.TRAINING_MAX_MINUTES)
    ).scalar_one()
    return float(minutes) * 60


def _finish_audit(db: Session, training: Training, detail: dict) -> None:
    audit.record(
        db,
        EventType.TRAINING_FINISHED,
        user_id=None,
        detail={
            "idEntrenamiento": training.id,
            "idConjuntoDatos": training.dataset_id,
            "estado": training.state.value,
            **detail,
        },
    )
    db.commit()


def process_training(
    factory: sessionmaker,
    config_path: str,
    target: Callable = jobs.run_training,
    timeout_s: float | None = None,
) -> bool:
    with factory() as db:
        claimed = queues.claim(db, Training)
        if claimed is None:
            return False
        job_id, attempts = claimed
        training = db.get(Training, job_id)
        dataset = training.dataset
        if dataset.path is None:
            state = queues.fail(db, Training, job_id, "El conjunto de datos fue eliminado.")
            if state == JobState.FAILED:
                _finish_audit(db, training, {"error": training.error})
            return True
        ref = jobs.FileRef(str(storage.resolve(dataset.path)), dataset.sha256)
        features = list(dataset.report["attributes"])
        timeout = timeout_s or _timeout_s(db)
    staging = storage.staging_path("")
    staging.mkdir(parents=True)
    kind, payload = jobs.run_with_timeout(
        target, (ref, features, config_path, str(staging)), timeout
    )
    with factory() as db:
        training = db.get(Training, job_id)
        if kind != "ok":
            state = queues.fail(db, Training, job_id, payload)
            if state == JobState.FAILED:
                _finish_audit(db, training, {"error": training.error})
            log.warning("Entrenamiento %s: %s (%s, intento %d)", job_id, payload, state, attempts)
        else:
            summary = {}
            for key, staged, sha, manifest in payload:
                model = TrainedModel(
                    training_id=job_id,
                    model_type=ModelType(key),
                    path="-",
                    sha256=sha,
                    manifest=manifest,
                )
                db.add(model)
                db.flush()
                model.path = storage.model_path(model.id)
                storage.place(Path(staged), model.path)
                summary[key] = manifest["cv"]["summary"].get("f1_macro", {}).get("mean")
            training.state, training.finished_at = JobState.DONE, datetime.now(UTC)
            training.error = None
            db.commit()
            _finish_audit(db, training, {"f1MacroCv": summary})
            log.info("Entrenamiento %s completado.", job_id)
    for leftover in staging.glob("*"):
        leftover.unlink(missing_ok=True)
    staging.rmdir()
    return True


def process_classification(
    factory: sessionmaker,
    target: Callable = jobs.run_classification,
    timeout_s: float | None = None,
) -> bool:
    with factory() as db:
        claimed = queues.claim(db, DatasetClassification)
        if claimed is None:
            return False
        job_id, attempts = claimed
        job = db.get(DatasetClassification, job_id)
        models = {m.model_type.value: m for m in job.training.models}
        unusable = job.dataset.path is None or any(m.path is None for m in models.values())
        if unusable or len(models) != 4:
            queues.fail(
                db,
                DatasetClassification,
                job_id,
                "El conjunto o los modelos del entrenamiento fueron eliminados.",
            )
            return True
        dataset = jobs.FileRef(str(storage.resolve(job.dataset.path)), job.dataset.sha256)
        refs = {k: jobs.FileRef(str(storage.resolve(m.path)), m.sha256) for k, m in models.items()}
        timeout = timeout_s or _timeout_s(db)
    staging = storage.staging_path("")
    staging.mkdir(parents=True)
    kind, payload = jobs.run_with_timeout(target, (dataset, refs, str(staging)), timeout)
    with factory() as db:
        job = db.get(DatasetClassification, job_id)
        if kind != "ok":
            state = queues.fail(db, DatasetClassification, job_id, payload)
            log.warning(
                "Clasificación de conjunto %s: %s (%s, intento %d)",
                job_id,
                payload,
                state,
                attempts,
            )
        else:
            staged, sha = payload
            job.path, job.sha256 = storage.result_path(job_id), sha
            storage.place(Path(staged), job.path)
            job.state, job.finished_at, job.error = JobState.DONE, datetime.now(UTC), None
            db.commit()
    for leftover in staging.glob("*"):
        leftover.unlink(missing_ok=True)
    staging.rmdir()
    return True


def run(
    stop: threading.Event,
    poll_seconds: float,
    *,
    factory: sessionmaker | None = None,
    config_path: str | None = None,
) -> int:
    factory = factory or sessionmaker(bind=get_engine(), expire_on_commit=False)
    config_path = config_path or get_settings().experiment_config
    started = datetime.now(UTC)
    with factory() as db:
        for cls in (Training, DatasetClassification, Retraining):
            if n := queues.recover(db, cls):
                log.info("Recuperadas %d tareas de %s.", n, cls.__tablename__)
    iterations = 0
    while not stop.is_set():
        iterations += 1
        try:
            with factory() as db:
                queues.heartbeat(db, NAME, WorkerType.TRAINING, started)
            from app.trainer.retraining import process_retraining

            busy = (
                process_retraining(factory, config_path)
                or process_training(factory, config_path)
                or process_classification(factory)
            )
        except Exception:
            log.exception("Error del servicio de entrenamiento; se reintenta.")
            busy = False
        if not busy:
            stop.wait(poll_seconds)
    return iterations


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    settings = get_settings()
    if not Path(settings.experiment_config).is_file():
        # Empty ./config mount (Docker Desktop + WSL, see app.registry.mounts): exit after a
        # while so Docker restarts the container with its mounts.
        log.error(
            "No se encuentra %s: el montaje de ./config no está disponible. %s",
            settings.experiment_config,
            mounts.RESTART_HINT,
        )
        stop.wait(settings.mount_restart_seconds)
        return 3
    log.info("Servicio de entrenamiento iniciado.")
    run(stop, settings.worker_poll_seconds)
    log.info("Servicio de entrenamiento detenido.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
