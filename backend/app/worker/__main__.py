"""Quantum worker entry point: `python -m app.worker` (same image as the API).

Loop: recover jobs left `en_proceso`, then claim one `pendiente` QSVC job at a time, run it in a
child process with a 60 s limit and record the outcome (3 attempts, then `fallido`). It only
ever writes the claimed QSVC row, so its failures cannot affect classical results (RNF-04).
"""

import logging
import signal
import threading
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.enums import EventType
from app.db.session import get_engine
from app.services import audit
from app.worker import queue, runner

log = logging.getLogger("risqit.worker")


def process_one(
    factory: sessionmaker[Session],
    artifacts_dir: str,
    timeout_s: float,
    target: Callable = runner.infer,
) -> bool:
    """Claim and run one job. Returns False when the queue was empty."""
    with factory() as db:
        job = queue.claim(db)
    if job is None:
        return False
    outcome = runner.run(job, artifacts_dir, timeout_s, target)
    with factory() as db:
        if outcome.kind == "ok":
            queue.complete(
                db, job.classification_id, outcome.predicted, outcome.score, outcome.time_ms
            )
            log.info("Clasificación %s completada.", job.classification_id)
            return True
        if outcome.kind == "integrity":
            audit.record(
                db,
                EventType.ARTIFACT_REJECTED,
                user_id=None,
                detail={
                    "version": job.version,
                    "etapa": "trabajador",
                    "motivo": "SHA-256 no coincide con el registrado",
                },
            )
            db.commit()
        state = queue.fail(db, job.classification_id, outcome.message or outcome.kind)
        log.warning(
            "Clasificación %s: %s (%s, intento %d).",
            job.classification_id,
            outcome.message,
            state.value,
            job.attempts,
        )
    return True


def run(
    stop: threading.Event,
    poll_seconds: float,
    *,
    factory: sessionmaker | None = None,
    artifacts_dir: str | None = None,
    timeout_s: float = queue.TIMEOUT_S,
    target: Callable = runner.infer,
) -> int:
    """Main loop; returns the number of iterations executed."""
    factory = factory or sessionmaker(bind=get_engine(), expire_on_commit=False)
    artifacts_dir = artifacts_dir or get_settings().artifacts_dir
    with factory() as db:
        recovered = queue.recover(db)
    if recovered:
        log.info("Recuperadas %d tareas que habían quedado en proceso.", recovered)
    iterations = 0
    while not stop.is_set():
        iterations += 1
        try:
            busy = process_one(factory, artifacts_dir, timeout_s, target)
        except Exception:  # the database may be briefly unreachable: keep the worker alive
            log.exception("Error del trabajador; se reintenta.")
            busy = False
        if not busy:
            stop.wait(poll_seconds)
    return iterations


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    from app.registry.inference import preload

    preload()
    log.info("Trabajador cuántico iniciado.")
    run(stop, get_settings().worker_poll_seconds)
    log.info("Trabajador cuántico detenido.")


if __name__ == "__main__":
    main()
