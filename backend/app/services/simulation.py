"""Live simulation: replays the common test set as incoming traffic, through the normal
test-flow classification (origin `simulacion`), which also creates alerts.

One simulation at a time per API process (a lock). Flows are replayed in a fixed shuffled order
(seed 42) so attacks and benign traffic interleave, cycling when the set ends. The schedule is
absolute (no drift): after t seconds, about rate × t flows were sent. It has no table: start and
stop are audited, and its flows are the requests with origin `simulacion`.
"""

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np
from sqlalchemy.orm import sessionmaker

from app.db.enums import EventType, FlowOrigin, ModelType, Task
from app.db.session import get_engine
from app.registry.store import ActiveModels
from app.services import audit
from app.services import classification as svc

log = logging.getLogger("risqit.simulation")
SEED = 42


class SimulationError(RuntimeError):
    pass


@dataclass
class State:
    running: bool = False
    task: Task | None = None
    rate: float | None = None
    user_id: int | None = None
    started_at: datetime | None = None
    stopped_at: datetime | None = None
    flows: int = 0
    first_request_id: int | None = None
    last_request_id: int | None = None
    error: str | None = None
    stop_reason: str | None = None
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _thread: threading.Thread | None = field(default=None, repr=False)


class Simulator:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state = State()

    def start(
        self, store: ActiveModels, task: Task, rate: float, user_id: int, ip: str | None
    ) -> State:
        with self._lock:
            if self.state.running:
                raise SimulationError("Ya hay una simulación en curso: detenela primero.")
            svc.active_models(store, task)  # 503 upstream if a model is missing
            flows = store.get(ModelType.RF, task).predictions.index.to_numpy()
            order = np.random.default_rng(SEED).permutation(flows)
            self.state = State(
                running=True, task=task, rate=rate, user_id=user_id, started_at=datetime.now(UTC)
            )
            factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
            with factory() as db:
                audit.record(
                    db,
                    EventType.SIMULATION_STARTED,
                    user_id=user_id,
                    detail={"tarea": task.value, "flujosPorSegundo": rate, "ip": ip},
                )
                db.commit()
            thread = threading.Thread(
                target=self._loop, args=(store, order, factory), name="simulacion", daemon=True
            )
            self.state._thread = thread
            thread.start()
            return self.state

    def _loop(self, store: ActiveModels, order: np.ndarray, factory) -> None:
        state = self.state
        t0 = time.monotonic()
        reason = "pedido"
        try:
            while not state._stop.is_set():
                due = t0 + state.flows / state.rate
                if state._stop.wait(max(0.0, due - time.monotonic())):
                    break
                flow_id = int(order[state.flows % len(order)])
                with factory() as db:
                    request = svc.classify_test_flow(
                        db, store, state.user_id, state.task, flow_id, origin=FlowOrigin.SIMULATION
                    )
                state.flows += 1
                state.first_request_id = state.first_request_id or request.id
                state.last_request_id = request.id
        except Exception as exc:  # e.g. the active model became unavailable
            log.exception("La simulación se detuvo por un error.")
            state.error, reason = f"{exc.__class__.__name__}: {exc}", "error"
        finally:
            state.running = False
            state.stopped_at = datetime.now(UTC)
            state.stop_reason = reason
            with factory() as db:
                audit.record(
                    db,
                    EventType.SIMULATION_STOPPED,
                    user_id=state.user_id,
                    detail={
                        "tarea": state.task.value,
                        "flujosPorSegundo": state.rate,
                        "flujos": state.flows,
                        "motivo": reason,
                        "error": state.error,
                    },
                )
                db.commit()

    def stop(self, timeout_s: float = 1.0) -> State:
        state = self.state
        if not state.running:
            raise SimulationError("No hay ninguna simulación en curso.")
        state._stop.set()
        if state._thread is not None:
            state._thread.join(timeout_s)
        return state


SIMULATOR = Simulator()


def get_simulator() -> Simulator:
    return SIMULATOR
