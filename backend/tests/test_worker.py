"""Quantum worker: SKIP LOCKED claim, subprocess time limit, 3 attempts, recovery and RNF-04
(a worker failure never affects classical results). Synthetic artifacts and rows only."""

import os
import threading
import time

from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.enums import EventType, JobState, ModelType, Task
from app.db.models import AuditEvent, Classification
from app.registry.inference import predict
from app.registry.store import STORE
from app.worker import __main__ as worker
from app.worker import queue
from app.worker.runner import InferenceProcess, ModelRef
from tests.artifacts import synthetic_test_set
from tests.conftest import logged_in, point_registry


# Inference-process loops for failure injection (module level: the forkserver child imports
# them by name). Each one answers every request the same way.
def boom(conn, artifacts_dir):
    while True:
        conn.recv()
        conn.send(("error", "RuntimeError: falla inducida (sintética)"))


def sleepy(conn, artifacts_dir):
    conn.recv()
    time.sleep(30)


def crash(conn, artifacts_dir):
    conn.recv()
    os._exit(3)


def _proc(target=None, artifacts_dir=None) -> InferenceProcess:
    root = artifacts_dir or get_settings().artifacts_dir
    return InferenceProcess(str(root), target) if target else InferenceProcess(str(root))


def _factory(db_url) -> sessionmaker:
    return sessionmaker(bind=create_engine(db_url), expire_on_commit=False)


def _manual(client, i=0, task="binaria"):
    _, x, _, _ = synthetic_test_set("binary" if task == "binaria" else "multiclass")
    row = ",".join(str(v) for v in x[i])
    body = client.post("/api/classify/manual", json={"task": task, "csv_row": row}).json()
    return body, x[i]


def _results(db, request_id):
    db.expire_all()
    rows = (
        db.execute(
            select(Classification)
            .where(Classification.request_id == request_id)
            .order_by(Classification.id)
        )
        .scalars()
        .all()
    )
    return {r.model.model_type: r for r in rows}


def test_end_to_end_minimal_qsvc(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    body, x = _manual(analyst, task="multiclase")
    factory, proc = _factory(db_url), _proc()
    assert worker.process_one(factory, proc, 30) is True
    polled = analyst.get(f"/api/classifications/{body['request_id']}").json()
    qsvc = polled["results"][2]
    assert qsvc["state"] == "completado" and qsvc["attempts"] == 1
    expected = predict(STORE.get(ModelType.QSVC, Task.MULTICLASS).model_obj, x.reshape(1, -1))
    assert qsvc["predicted_class"] == expected.predicted[0]
    assert qsvc["score"] == expected.score[0]
    assert worker.process_one(factory, proc, 30) is False  # queue empty
    proc.close()


def test_worker_failure_never_affects_classical_results(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    body, _ = _manual(analyst)
    before = {
        t: (r.state, r.predicted_class, r.score)
        for t, r in _results(db, body["request_id"]).items()
        if t != ModelType.QSVC
    }
    factory, failing = _factory(db_url), _proc(boom)
    for attempt in (1, 2, 3):
        worker.process_one(factory, failing, 30)
        qsvc = _results(db, body["request_id"])[ModelType.QSVC]
        assert qsvc.attempts == attempt
        assert qsvc.state == (JobState.FAILED if attempt == 3 else JobState.PENDING)
    assert "falla inducida" in qsvc.error and qsvc.finished_at is not None
    after = {
        t: (r.state, r.predicted_class, r.score)
        for t, r in _results(db, body["request_id"]).items()
        if t != ModelType.QSVC
    }
    assert after == before and all(s == JobState.DONE for s, _, _ in after.values())
    polled = analyst.get(f"/api/classifications/{body['request_id']}").json()
    assert [m["state"] for m in polled["results"]] == ["completado", "completado", "fallido"]
    assert worker.process_one(factory, failing, 30) is False  # not retried
    failing.close()


def test_timeout_kills_the_child_and_requeues(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    body, _ = _manual(analyst)
    t0 = time.perf_counter()
    worker.process_one(_factory(db_url), _proc(sleepy), 0.5)
    assert time.perf_counter() - t0 < 10
    qsvc = _results(db, body["request_id"])[ModelType.QSVC]
    assert qsvc.state == JobState.PENDING and qsvc.attempts == 1
    assert "tiempo máximo de 0.5 s" in qsvc.error


def test_crashed_child_is_reported(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    body, _ = _manual(analyst)
    worker.process_one(_factory(db_url), _proc(crash), 10)
    qsvc = _results(db, body["request_id"])[ModelType.QSVC]
    assert qsvc.state == JobState.PENDING and "código 3" in qsvc.error


def test_worker_verifies_the_artifact_hash(db_url, db, artifact_dirs, monkeypatch):
    from app.main import start_registry

    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    body, _ = _manual(analyst)
    path = artifacts / "qsvc-binary_n4000_p20-synthetic" / "model.joblib"
    path.write_bytes(path.read_bytes() + b"\0")  # tampered after the API loaded it
    worker.process_one(_factory(db_url), _proc(artifacts_dir=artifacts), 30)
    qsvc = _results(db, body["request_id"])[ModelType.QSVC]
    assert qsvc.state == JobState.PENDING and "SHA-256" in qsvc.error
    event = (
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.ARTIFACT_REJECTED))
        .scalars()
        .all()[-1]
    )
    assert event.detail["etapa"] == "trabajador"


def test_two_workers_never_take_the_same_job(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    _manual(analyst, 0)
    _manual(analyst, 1)
    engine = create_engine(db_url)
    a, b, c = Session(engine), Session(engine), Session(engine)
    first = a.execute(_claim_stmt()).scalar_one()  # A holds its row lock (not committed)
    second = b.execute(_claim_stmt()).scalar_one()
    third = c.execute(_claim_stmt()).scalar_one_or_none()
    assert first != second and third is None
    for s in (a, b, c):
        s.rollback()
        s.close()
    engine.dispose()


def _claim_stmt():
    next_id = (
        select(Classification.id)
        .where(Classification.state == JobState.PENDING)
        .order_by(Classification.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    return (
        update(Classification)
        .where(Classification.id == next_id)
        .values(
            state=JobState.RUNNING,
            started_at=queue.func.now(),
            attempts=Classification.attempts + 1,
        )
        .returning(Classification.id)
    )


def test_concurrent_claims_through_the_queue_module(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    for i in range(4):
        _manual(analyst, i)
    factory, taken, barrier = _factory(db_url), [], threading.Barrier(4)

    def take():
        barrier.wait()
        with factory() as s:
            job = queue.claim(s)
            taken.append(job.classification_id if job else None)

    threads = [threading.Thread(target=take) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert None not in taken and len(set(taken)) == 4


def test_recovery_on_startup(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    first, _ = _manual(analyst, 0)
    second, _ = _manual(analyst, 1)
    ids = [_results(db, r["request_id"])[ModelType.QSVC].id for r in (first, second)]
    db.execute(
        update(Classification)
        .where(Classification.id == ids[0])
        .values(state=JobState.RUNNING, attempts=1, started_at=queue.func.now())
    )
    db.execute(
        update(Classification)
        .where(Classification.id == ids[1])
        .values(state=JobState.RUNNING, attempts=3, started_at=queue.func.now())
    )
    db.commit()
    stop = threading.Event()
    stop.set()
    assert worker.run(stop, 0.01, factory=_factory(db_url)) == 0  # recovers, then stops
    db.expire_all()
    a, b = (db.get(Classification, i) for i in ids)
    assert a.state == JobState.PENDING and a.error == queue.RECOVERED_ERROR
    assert b.state == JobState.FAILED and b.finished_at is not None


def test_loop_processes_until_stopped(registry, db, db_url):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    body, _ = _manual(analyst)
    stop = threading.Event()
    thread = threading.Thread(
        target=worker.run, args=(stop, 0.05), kwargs={"factory": _factory(db_url), "timeout_s": 30}
    )
    thread.start()
    deadline = time.time() + 20
    while time.time() < deadline:
        if _results(db, body["request_id"])[ModelType.QSVC].state == JobState.DONE:
            break
        time.sleep(0.1)
    stop.set()
    thread.join(10)
    assert _results(db, body["request_id"])[ModelType.QSVC].state == JobState.DONE


def test_kernel_cache_is_built_once_and_dropped_on_restart(registry, db, db_url):
    """The second job of the same model reuses the cached states; after a timeout restart the
    cache is rebuilt; and every cached prediction equals the uncached one."""
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    factory, proc = _factory(db_url), _proc()
    model = STORE.get(ModelType.QSVC, Task.BINARY)
    hits = []
    for i in range(3):
        body, x = _manual(analyst, i)
        job = _claim_job(factory)
        outcome = proc.run(job, 30)
        hits.append(outcome.cache_hit)
        expected = predict(model.model_obj, x.reshape(1, -1))  # uncached Qiskit kernel
        assert outcome.predicted == expected.predicted[0] and outcome.score == expected.score[0]
    assert hits == [False, True, True]
    proc.close()  # what a timeout does
    _manual(analyst, 3)
    assert proc.run(_claim_job(factory), 30).cache_hit is False
    proc.close()


def _claim_job(factory):
    with factory() as s:
        return queue.claim(s)


def test_active_qsvc_models_are_warmed(registry, db, db_url):
    factory, proc = _factory(db_url), _proc()
    warmer = worker.Warmer(proc)
    warmed = warmer(factory, 30)
    assert set(warmed) == {"qsvc-binary_n4000_p20-synthetic", "qsvc-multiclass_n4000_p50-synthetic"}
    assert warmer(factory, 30) == []  # already built: nothing to do until the active model changes
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    _manual(analyst)
    assert proc.run(_claim_job(factory), 30).cache_hit is True
    admin = logged_in(db, "synthetic-admin")
    admin.put(
        "/api/config/active",
        json={
            "model_type": "qsvc",
            "task": "binaria",
            "version": "qsvc-binary_n0250_p05-synthetic",
        },
    )
    assert warmer(factory, 30) == ["qsvc-binary_n0250_p05-synthetic"]
    # A file that is not there is reported as missing (an empty mount), not as tampering.
    assert proc.warm(ModelRef("x", "nope", "0" * 64), 30).kind == "missing"
    proc.close()
