"""Quantum worker entry point: `python -m app.worker` (same image as the API).

Loop: recover jobs left `en_proceso`, then claim one `pendiente` QSVC job at a time and run it in
the long-lived inference process with a 60 s limit (3 attempts, then `fallido`). Every 30 s it
also sends the alert digest by email (contract 5.0.0, app.services.notifications). The QSVC kernel
cache of the active models is warmed at startup and whenever the active model changes. The
worker only ever writes the claimed QSVC row, so its failures cannot affect classical results
(RNF-04).
"""

import logging
import signal
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.enums import EventType, ModelType, WorkerType
from app.db.models import Model
from app.db.session import get_engine
from app.registry import mounts
from app.services import audit, notifications, retention
from app.services import queues as lab_queues
from app.worker import queue, runner
from app.worker.runner import InferenceProcess, ModelRef

log = logging.getLogger("risqit.worker")
NAME = "cuantico"
DIGEST_EVERY = timedelta(seconds=30)  # alert digests (contract 5.0.0)
RETENTION_EVERY = timedelta(hours=24)  # alert retention (migration 0014), also at startup


def _audit_integrity(db: Session, version: str) -> None:
    audit.record(
        db,
        EventType.ARTIFACT_REJECTED,
        user_id=None,
        detail={
            "version": version,
            "etapa": "trabajador",
            "motivo": "SHA-256 no coincide con el registrado",
        },
    )
    db.commit()


def process_one(
    factory: sessionmaker[Session], inference: InferenceProcess, timeout_s: float = queue.TIMEOUT_S
) -> bool:
    """Claim and run one job. Returns False when the queue was empty."""
    with factory() as db:
        job = queue.claim(db)
    if job is None:
        return False
    outcome = inference.run(job, timeout_s)
    with factory() as db:
        if outcome.kind == "ok":
            queue.complete(
                db, job.classification_id, outcome.predicted, outcome.score, outcome.time_ms
            )
            log.info(
                "Clasificación %s completada (%.1f ms, caché %s).",
                job.classification_id,
                outcome.time_ms,
                "sí" if outcome.cache_hit else "no",
            )
            return True
        if outcome.kind == "integrity":
            _audit_integrity(db, job.version)
        state = queue.fail(db, job.classification_id, outcome.message or outcome.kind)
        log.warning(
            "Clasificación %s: %s (%s, intento %d).",
            job.classification_id,
            outcome.message,
            state.value,
            job.attempts,
        )
    return True


class Warmer:
    """Keeps the kernel cache of the active QSVC models built (once per model and process)."""

    def __init__(self, inference: InferenceProcess):
        self._inference = inference
        self._warm: set[tuple[str, str]] = set()
        self._restarts = inference.restarts

    def __call__(self, factory: sessionmaker[Session], timeout_s: float) -> list[str]:
        if self._inference.restarts != self._restarts:  # the child (and its cache) was replaced
            self._warm.clear()
            self._restarts = self._inference.restarts
        with factory() as db:
            active = (
                db.execute(select(Model).where(Model.active, Model.model_type == ModelType.QSVC))
                .scalars()
                .all()
            )
            refs = [ModelRef(m.version, m.path, m.sha256) for m in active]
        warmed = []
        for ref in refs:
            if (ref.version, ref.sha256) in self._warm:
                continue
            outcome = self._inference.warm(ref, timeout_s)
            if outcome.kind == "ok":
                warmed.append(ref.version)
            else:
                if outcome.kind == "integrity":
                    with factory() as db:
                        _audit_integrity(db, ref.version)
                log.warning("No se pudo preparar la caché de %s: %s", ref.version, outcome.message)
            self._warm.add((ref.version, ref.sha256))  # also on failure: no tight retry loop
            self._restarts = self._inference.restarts
        return warmed


def run(
    stop: threading.Event,
    poll_seconds: float,
    *,
    factory: sessionmaker | None = None,
    artifacts_dir: str | None = None,
    timeout_s: float = queue.TIMEOUT_S,
    target: Callable = runner.serve,
) -> int:
    """Main loop; returns the number of iterations executed."""
    factory = factory or sessionmaker(bind=get_engine(), expire_on_commit=False)
    inference = InferenceProcess(artifacts_dir or get_settings().artifacts_dir, target)
    warm = Warmer(inference)
    started = datetime.now(UTC)
    last_digest: datetime | None = None
    last_retention: datetime | None = None
    with factory() as db:
        recovered = queue.recover(db)
    if recovered:
        log.info("Recuperadas %d tareas que habían quedado en proceso.", recovered)
    iterations = 0
    try:
        while not stop.is_set():
            iterations += 1
            try:
                with factory() as db:
                    lab_queues.heartbeat(db, NAME, WorkerType.QUANTUM, started)
                if last_digest is None or datetime.now(UTC) - last_digest >= DIGEST_EVERY:
                    with factory() as db:
                        if sent := notifications.send_digest(db):
                            log.info("Resumen de alertas: %d alertas notificadas.", sent)
                    last_digest = datetime.now(UTC)
                if last_retention is None or datetime.now(UTC) - last_retention >= RETENTION_EVERY:
                    with factory() as db:
                        if done := retention.apply(db):
                            log.info("Retención de alertas: %s", done)
                    last_retention = datetime.now(UTC)
                busy = process_one(factory, inference, timeout_s)
                if not busy:
                    warmed = warm(factory, timeout_s)
                    if warmed:
                        log.info("Caché del kernel preparada: %s", ", ".join(warmed))
            except Exception:  # the database may be briefly unreachable: keep the worker alive
                log.exception("Error del trabajador; se reintenta.")
                busy = False
            if not busy:
                stop.wait(poll_seconds)
    finally:
        inference.close()
    return iterations


def mounts_ready(factory: sessionmaker[Session], artifacts_dir: str) -> list[str]:
    """Empty ./artifacts mount while the database has registered models (see registry.mounts)."""
    with factory() as db:
        registered = db.execute(select(func.count()).select_from(Model)).scalar_one() > 0
    return mounts.problems(Path(artifacts_dir), models_registered=registered)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    settings = get_settings()
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    if found := mounts_ready(factory, settings.artifacts_dir):
        for problem in found:
            log.error("%s %s", problem, mounts.RESTART_HINT)
        # Wait a little (no tight restart loop), then exit: Docker restarts the container and
        # mounts ./artifacts again.
        stop.wait(settings.mount_restart_seconds)
        return 3
    log.info("Trabajador cuántico iniciado.")
    run(stop, settings.worker_poll_seconds, factory=factory)
    log.info("Trabajador cuántico detenido.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
