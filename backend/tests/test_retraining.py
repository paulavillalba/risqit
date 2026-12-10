"""Item 9: retraining with the analysts' verdicts (migration 0013). Everything is SYNTHETIC: the
synthetic artifacts of tests/artifacts.py, a synthetic retraining base and synthetic verdicts."""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db.enums import EventType, JobState, ModelType, TrafficClass
from app.db.models import AuditEvent, Model, Retraining, Verdict
from app.registry.manifest import file_sha256
from app.services import retraining as svc
from app.trainer.retraining import process_retraining
from tests.artifacts import FAMILIES, FEATURES
from tests.conftest import EXPERIMENT_CONFIG, logged_in, make_user
from tests.test_ids import QSVC, RF, XGB, _sensor_request

CLASSES = ["Benigno", *FAMILIES]


def _base(directory, condition, *, flow_ids=None):
    """Synthetic base: 20 flows per class, separable on the first attribute."""
    rng = np.random.default_rng(3)
    labels = np.repeat(CLASSES, 20)
    ids = flow_ids if flow_ids is not None else np.arange(50_000, 50_000 + len(labels))
    frame = pd.DataFrame({"flow_id": np.asarray(ids, dtype=np.int64), "label": labels})
    for i, f in enumerate(FEATURES):
        frame[f] = (rng.normal(size=len(labels)) + (i == 0) * np.repeat(range(7), 20)).astype(
            "float32"
        )
    directory.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(directory / f"{condition}.parquet", index=False)
    index = {
        "synthetic": True,
        "features": FEATURES,
        "conditions": {
            condition: {
                "rows": len(frame),
                "sha256": file_sha256(directory / f"{condition}.parquet"),
            }
        },
    }
    (directory / "retrain.json").write_text(json.dumps(index))


def _verdicts(db, user_id, n, start=0):
    rng = np.random.default_rng(9 + start)
    for i in range(start, start + n):
        req, alert = _sensor_request(
            db,
            user_id,
            {RF: TrafficClass.DOS, XGB: TrafficClass.DOS, QSVC: TrafficClass.DOS},
            source=f"203.0.113.{i + 1}",
        )
        values = rng.normal(size=len(FEATURES))
        req.features = {f: float(v) for f, v in zip(FEATURES, values, strict=True)}
        req.stream_flow_id = 900_000 + i
        db.add(Verdict(alert_id=alert.id, user_id=user_id, true_class=TrafficClass.DOS))
    db.commit()


@pytest.fixture
def base_dir(registry, tmp_path, monkeypatch, db):
    directory = tmp_path / "retrain"
    monkeypatch.setenv("RETRAIN_DIR", str(directory))
    get_settings.cache_clear()
    return directory


def test_readiness_needs_20_verdicts_and_the_base(base_dir, db):
    admin = logged_in(db, "synthetic-admin")
    body = admin.get("/api/retraining").json()["readiness"]
    assert body["can_start"] is False and body["min_verdicts"] == 20
    assert any("20 veredictos" in r for r in body["reasons"])
    assert any("make retrain-base" in r for r in body["reasons"])
    assert admin.post("/api/retraining", json={}).status_code == 409
    for profile in ("Analista", "Auditor"):
        other = logged_in(db, f"synthetic-{profile.lower()}", profile)
        assert other.get("/api/retraining").status_code == 403
        assert other.post("/api/retraining", json={}).status_code == 403


def test_classic_retraining_end_to_end_activation_and_rollback(base_dir, db, db_url):
    condition = svc.active_condition(db)
    _base(base_dir, condition)
    user = make_user(db, "synthetic-owner")
    _verdicts(db, user.id, 19)
    admin = logged_in(db, "synthetic-admin")
    assert admin.post("/api/retraining", json={"classic_only": True}).status_code == 409
    _verdicts(db, user.id, 1, start=19)
    ready = admin.get("/api/retraining").json()["readiness"]
    assert ready["can_start"] and ready["verdicts"] == 20 and ready["verdict_flows"] == 20
    assert ready["base_rows"] == 140 and ready["condition"] == condition
    assert 0 < ready["estimate_classic_s"] < ready["estimate_qsvc_s"]
    created = admin.post("/api/retraining", json={"classic_only": True})
    assert created.status_code == 202, created.text
    assert created.json()["state"] == "pendiente"
    assert admin.post("/api/retraining", json={}).status_code == 409  # one at a time

    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    assert process_retraining(factory, str(EXPERIMENT_CONFIG), timeout_s=600)
    db.expire_all()
    job = db.execute(select(Retraining)).scalar_one()
    assert job.state == JobState.DONE, job.error
    models = {m.model_type: m for m in job.models}
    assert set(models) == {ModelType.RF, ModelType.XGB}  # classical only
    lab = get_settings().lab_dir
    for m in models.values():
        assert not m.active and m.activated_at is None and m.path.startswith("lab:")
        folder = Path(lab) / m.path.removeprefix("lab:")
        assert file_sha256(folder / "model.joblib") == m.sha256
        assert file_sha256(folder / "test_predictions.parquet") == m.predictions_sha256
        data = m.manifest["data"]
        assert data["verdict_flows"] == 20 and data["base_rows"] == 140
        assert data["rows"] == 160  # base + verdict flows, never the test set
        assert m.manifest["test"]["metrics"]["n"] == 40  # the synthetic common test set

    items = admin.get("/api/retraining").json()["items"]
    side = {r["model_type"]: r for r in items[0]["models"]}
    assert side["rf"]["active"]["version"] != side["rf"]["new"]["version"]
    assert side["rf"]["is_active"] is False

    # Item 10: evolution, v1 = the reference model; the new one is "no activada".
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    evo = {e["model_type"]: e for e in auditor.get("/api/models/evolution").json()}
    assert set(evo) == {"rf", "xgb", "qsvc"}
    rf = evo["rf"]["versions"]
    assert [v["number"] for v in rf] == [1, 2]
    assert rf[0]["retraining_id"] is None and rf[0]["active"] and rf[0]["activated_at"]
    assert rf[1]["retraining_id"] == job.id and rf[1]["activated_at"] is None
    assert rf[1]["verdicts"] == 20 and rf[1]["f1_macro"] is not None
    assert len(evo["qsvc"]["versions"]) == 1  # classical only: the QSVC was not retrained
    rollback = {"model_type": "rf", "task": "multiclase", "version": rf[0]["version"]}
    assert auditor.put("/api/config/active", json=rollback).status_code == 403

    before = side["rf"]["active"]["version"]
    switch = admin.put(
        "/api/config/active",
        json={"model_type": "rf", "task": "multiclase", "version": models[RF].version},
    )
    assert switch.status_code == 200, switch.text
    back = admin.put(
        "/api/config/active", json={"model_type": "rf", "task": "multiclase", "version": before}
    )
    assert back.status_code == 200
    events = (
        db.execute(
            select(AuditEvent.detail)
            .where(AuditEvent.event_type == EventType.ACTIVE_MODEL_CHANGED)
            .order_by(AuditEvent.id)
        )
        .scalars()
        .all()
    )
    assert [e["reversion"] for e in events[-2:]] == [False, True]
    db.expire_all()
    assert db.get(Model, models[RF].id).activated_at is not None
    rf = {e["model_type"]: e for e in auditor.get("/api/models/evolution").json()}["rf"]
    assert rf["versions"][0]["active"] and rf["versions"][1]["activated_at"] is not None


def test_a_base_with_a_test_flow_is_refused(base_dir, db):
    condition = svc.active_condition(db)
    _base(base_dir, condition, flow_ids=[*range(1, 6), *range(60_000, 60_135)])
    user = make_user(db, "synthetic-owner")
    _verdicts(db, user.id, 20)
    admin = logged_in(db, "synthetic-admin")
    assert admin.post("/api/retraining", json={"classic_only": True}).status_code == 202
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    process_retraining(factory, str(EXPERIMENT_CONFIG), timeout_s=600)
    db.expire_all()
    job = db.execute(select(Retraining)).scalar_one()
    assert job.state == JobState.FAILED and "prueba" in job.error
    assert not job.models
    assert datetime.now(UTC) >= job.finished_at
