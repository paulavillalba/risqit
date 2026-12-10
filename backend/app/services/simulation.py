"""The IDS sensor (contract 5.0.0): an administrator starts and stops a simulated stream.

Flows come from the verified stream (app.sensor.stream: the cleaned pool without the common test
set and without any training subsample), in their fixed shuffled order, cycling when it ends.
Each flow is stored as a request with origin `sensor` (synthetic IPs, the stream flow id and,
only for the live evaluation, its dataset label), classified by RF and XGBoost at once, queued
for the QSVC, and passed to the detection rules (app.services.alerts) in the same transaction.

The schedule is absolute (no drift): after t seconds, about rate x t flows were sent. One stream
at a time per API process (the API runs a single process). Start and stop are audited; the
state lives in memory, so a restart of the API stops the stream (it never restarts by itself).
"""

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np
from sqlalchemy.orm import Session, sessionmaker

from app.db.enums import EventType, FlowOrigin, JobState, ModelType, Task, TrafficClass
from app.db.models import Classification, ClassificationRequest
from app.db.session import get_engine
from app.registry.store import ActiveModels
from app.registry.testset import TESTSET, TestSetUnavailableError
from app.sensor.stream import STREAM, Stream
from app.services import alerts, audit
from app.services import classification as svc

log = logging.getLogger("risqit.simulation")
TASK = Task.MULTICLASS  # benign vs. attack family


class SimulationError(RuntimeError):
    pass


@dataclass
class State:
    running: bool = False
    rate: float | None = None
    user_id: int | None = None
    started_at: datetime | None = None
    stopped_at: datetime | None = None
    flows: int = 0
    alerts: int = 0
    position: int = 0  # next position in the stream (kept across restarts of the stream)
    error: str | None = None
    stop_reason: str | None = None
    synthetic: bool = False
    stream_size: int | None = None
    stopped_by: int | None = None
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _thread: threading.Thread | None = field(default=None, repr=False)


def load_stream(store: ActiveModels) -> Stream:
    models = svc.active_models(store, TASK)
    features = svc.features_of(models)
    test_ids = np.unique(np.concatenate([m.predictions.index.to_numpy() for m in models.values()]))
    try:
        test_frame = TESTSET.get(store).frame
    except TestSetUnavailableError:
        test_frame = None
    return STREAM.get(features, test_ids, test_frame)


def stream_flow(db: Session, store: ActiveModels, stream: Stream, position: int, user_id: int):
    """Classify one flow of the stream and apply the detection rules. Returns (request, alert)."""
    models = svc.active_models(store, TASK)
    flow = stream.flow(position)
    x = np.array([[flow.values[f] for f in stream.features]], dtype=np.float64)
    request = ClassificationRequest(
        user_id=user_id,
        origin=FlowOrigin.SENSOR,
        task=TASK,
        features=flow.values,
        stream_flow_id=flow.flow_id,
        true_label=TrafficClass(flow.family),
        source_ip=flow.source_ip,
        destination_ip=flow.destination_ip,
        destination_port=flow.destination_port,
        protocol=flow.protocol,
    )
    for model_type in (ModelType.RF, ModelType.XGB):
        result = svc.classic(models[model_type], x)
        if isinstance(result, str):
            request.classifications.append(svc.failed(models[model_type], result))
        else:
            predicted, scores, ms = result
            request.classifications.append(
                svc.done(models[model_type], predicted[0], scores[0], ms)
            )
    request.classifications.append(
        Classification(model_id=models[ModelType.QSVC].model_id, state=JobState.PENDING)
    )
    db.add(request)
    db.flush()
    alert = alerts.on_flow_classified(db, request)
    db.commit()
    return request, alert


class Simulator:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state = State()

    def start(self, store: ActiveModels, rate: float, user_id: int, ip: str | None) -> State:
        with self._lock:
            if self.state.running:
                raise SimulationError("La simulación ya está en curso: detenela primero.")
            stream = load_stream(store)  # ModelsUnavailableError / StreamUnavailableError
            position = self.state.position
            self.state = State(
                running=True,
                rate=rate,
                user_id=user_id,
                started_at=datetime.now(UTC),
                position=position,
                synthetic=stream.synthetic,
                stream_size=len(stream),
            )
            factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
            with factory() as db:
                audit.record(
                    db,
                    EventType.SIMULATION_STARTED,
                    user_id=user_id,
                    detail={
                        "flujosPorSegundo": rate,
                        "posicion": position,
                        "hashTrafico": stream.sha256,
                        "sintetico": stream.synthetic,
                        "ip": ip,
                    },
                )
                db.commit()
            thread = threading.Thread(
                target=self._loop, args=(store, stream, factory), name="simulacion", daemon=True
            )
            self.state._thread = thread
            thread.start()
            return self.state

    def _loop(self, store: ActiveModels, stream: Stream, factory) -> None:
        state = self.state
        t0 = time.monotonic()
        reason = "pedido"
        try:
            while not state._stop.is_set():
                due = t0 + state.flows / state.rate
                if state._stop.wait(max(0.0, due - time.monotonic())):
                    break
                with factory() as db:
                    _, alert = stream_flow(db, store, stream, state.position, state.user_id)
                state.flows += 1
                state.position += 1
                if alert is not None:
                    state.alerts += 1
        except Exception as exc:  # e.g. an active model became unavailable
            log.exception("La simulación se detuvo por un error.")
            state.error, reason = f"{exc.__class__.__name__}: {exc}", "error"
        finally:
            state.running = False
            state.stopped_at = datetime.now(UTC)
            state.stop_reason = reason
            try:
                with factory() as db:
                    audit.record(
                        db,
                        EventType.SIMULATION_STOPPED,
                        user_id=state.stopped_by or state.user_id,
                        detail={
                            "flujosPorSegundo": state.rate,
                            "flujos": state.flows,
                            "flujosConAlerta": state.alerts,
                            "motivo": reason,
                            "error": state.error,
                        },
                    )
                    db.commit()
            except Exception:
                log.exception("No se pudo auditar el fin de la simulación.")

    def stop(self, user_id: int | None = None, timeout_s: float = 2.0) -> State:
        state = self.state
        if not state.running:
            raise SimulationError("No hay ninguna simulación en curso.")
        state.stopped_by = user_id
        state._stop.set()
        if state._thread is not None:
            state._thread.join(timeout_s)
        return state


SIMULATOR = Simulator()


def get_simulator() -> Simulator:
    return SIMULATOR
