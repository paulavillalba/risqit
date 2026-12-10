"""Trainer service: `python -m app.trainer` (same image as the API).

One job at a time from the `reentrenamiento` queue (phase 2: retraining with the analysts'
verdicts, app.trainer.retraining). Each job runs in a child process with a time limit
(entrenamiento_tiempo_maximo_min, or 3 × the estimate when longer); one attempt; jobs left
`en_proceso` are recovered at startup. Heartbeat in `trabajador`. The lab queues
(`entrenamiento`, `clasificacionConjunto`) were dropped by migration 0015.
"""

import logging
import signal
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.enums import SettingKey, WorkerType
from app.db.models import Retraining, Setting
from app.db.session import get_engine
from app.registry import mounts
from app.services import queues

log = logging.getLogger("risqit.trainer")
NAME = "entrenamiento"


def _timeout_s(db: Session) -> float:
    minutes = db.execute(
        select(Setting.value).where(Setting.key == SettingKey.TRAINING_MAX_MINUTES)
    ).scalar_one()
    return float(minutes) * 60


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
        if n := queues.recover(db, Retraining):
            log.info("Recuperadas %d tareas de reentrenamiento.", n)
    iterations = 0
    while not stop.is_set():
        iterations += 1
        try:
            with factory() as db:
                queues.heartbeat(db, NAME, WorkerType.TRAINING, started)
            from app.trainer.retraining import process_retraining

            busy = process_retraining(factory, config_path)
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
