"""Quantum worker entry point: `python -m app.worker`.

Increment 0: placeholder loop that only stays alive and stops cleanly on SIGTERM/SIGINT.
The queue (FOR UPDATE SKIP LOCKED, subprocess timeout, retries) arrives in increment 6.
"""

import logging
import signal
import threading

from app.config import get_settings

log = logging.getLogger("risqit.worker")


def run(stop: threading.Event, poll_seconds: float) -> int:
    """Main loop; returns the number of iterations executed."""
    iterations = 0
    while not stop.is_set():
        iterations += 1
        stop.wait(poll_seconds)
    return iterations


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    log.info("Trabajador cuántico iniciado (sin cola todavía: incremento 6).")
    run(stop, get_settings().worker_poll_seconds)
    log.info("Trabajador cuántico detenido.")


if __name__ == "__main__":
    main()
