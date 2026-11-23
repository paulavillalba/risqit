"""Live simulation and system status. Synthetic models and users only."""

import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update

from app.db.enums import EventType, FlowOrigin, WorkerType
from app.db.models import AuditEvent, ClassificationRequest, Worker
from app.services import queues
from app.services.simulation import SIMULATOR
from tests.conftest import logged_in


def test_simulation_rate_feed_and_single_instance(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    assert (
        analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 21}).status_code
        == 422
    )
    r = analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 10})
    assert r.status_code == 200 and r.json()["running"] is True
    assert (
        analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 5}).status_code
        == 409
    )
    time.sleep(2.0)
    t0 = time.perf_counter()
    stopped = analyst.post("/api/simulation/stop").json()
    assert time.perf_counter() - t0 < 1.0  # stops within a second
    assert stopped["running"] is False and stopped["stop_reason"] == "pedido"
    flows = stopped["flows"]
    assert 18 <= flows <= 23  # 10 flows/s for ~2 s (±10 % plus one tick at each edge)
    db.expire_all()
    stored = db.execute(
        select(func.count())
        .select_from(ClassificationRequest)
        .where(ClassificationRequest.origin == FlowOrigin.SIMULATION)
    ).scalar_one()
    assert stored == flows
    feed = analyst.get("/api/simulation/feed", params={"after_id": 0, "limit": 5}).json()
    assert len(feed["items"]) == 5 and feed["items"][0]["origin"] == "simulacion"
    rest = analyst.get("/api/simulation/feed", params={"after_id": feed["last_id"]}).json()
    assert len(rest["items"]) == flows - 5
    types = [e.event_type for e in db.execute(select(AuditEvent)).scalars()]
    assert EventType.SIMULATION_STARTED in types and EventType.SIMULATION_STOPPED in types
    assert analyst.post("/api/simulation/stop").status_code == 409


def test_simulation_needs_permission_and_models(db_url, db):
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    assert (
        auditor.post("/api/simulation/start", json={"task": "binaria", "rate": 1}).status_code
        == 403
    )
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    r = analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 1})
    assert r.status_code == 503 and not SIMULATOR.state.running


def test_system_status(registry, db):
    queues.heartbeat(db, "cuantico", WorkerType.QUANTUM, datetime.now(UTC))
    queues.heartbeat(db, "entrenamiento", WorkerType.TRAINING, datetime.now(UTC))
    db.execute(
        update(Worker)
        .where(Worker.name == "entrenamiento")
        .values(heartbeat_at=datetime.now(UTC) - timedelta(minutes=5))
    )
    db.commit()
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    analyst.post(
        "/api/classify/manual", json={"task": "binaria", "csv_row": "0.1,0.2,0.3,0.4,0.5,0.6"}
    )
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    status = auditor.get("/api/system/status").json()
    assert status["queues"]["clasificacion_qsvc"]["pending"] == 1
    assert {w["name"]: w["alive"] for w in status["workers"]} == {
        "cuantico": True,
        "entrenamiento": False,
    }
    assert all(m["loaded"] for m in status["models"])
    times = {t["model_type"]: t for t in status["times_last_24h"]}
    assert times["rf"]["classifications"] == 1 and times["qsvc"]["classifications"] == 0
    assert analyst.get("/api/system/status").status_code == 403  # Analista: no status page
