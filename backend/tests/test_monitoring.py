"""System status. Synthetic models and users only."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.db.enums import WorkerType
from app.db.models import Worker
from app.services import queues
from tests.conftest import logged_in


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
    admin = logged_in(db, "synthetic-admin")
    status = admin.get("/api/system/status").json()
    assert status["queues"]["clasificacion_qsvc"]["pending"] == 1
    # The lab queues went with their tables (0015); the trainer's queue is the retraining one.
    assert set(status["queues"]) == {"clasificacion_qsvc", "reentrenamiento"}
    assert {w["name"]: w["alive"] for w in status["workers"]} == {
        "cuantico": True,
        "entrenamiento": False,
    }
    assert all(m["loaded"] for m in status["models"])
    times = {t["model_type"]: t for t in status["times_last_24h"]}
    assert times["rf"]["classifications"] == 1 and times["qsvc"]["classifications"] == 0
    assert "simulation_running" not in status  # live simulation removed (0008)
    assert analyst.get("/api/system/status").status_code == 200  # Analista (5.0.0): status page
    reader = logged_in(db, "synthetic-reader", "Auditor")
    assert reader.get("/api/system/status").status_code == 200  # Auditor (5.0.0): status page
