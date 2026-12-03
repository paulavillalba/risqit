"""Model registry, active models, metrics and settings (RF-TAB-01, RF-CFG-01, RF-CFG-02, RNF-02).
Synthetic artifacts only (tests/artifacts.py)."""

import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import EventType, MetricName, MetricScope, ModelType, SettingKey, Task
from app.db.models import AuditEvent, Model, ModelMetric
from app.main import start_registry
from app.registry import loader
from app.registry.loader import ArtifactIntegrityError
from app.registry.store import STORE
from app.services import models as model_service
from tests.artifacts import FEATURES
from tests.conftest import logged_in, point_registry

BIN_ACTIVE = {
    "rf-binary_n4000_p20-synthetic",
    "xgb-binary_n4000_p20-synthetic",
    "qsvc-binary_n4000_p20-synthetic",
}
MULTI_ACTIVE = {
    "rf-multiclass_n4000_p50-synthetic",
    "xgb-multiclass_n4000_p50-synthetic",
    "qsvc-multiclass_n4000_p50-synthetic",
}


def events(db, event_type):
    db.expire_all()
    return db.execute(select(AuditEvent).where(AuditEvent.event_type == event_type)).scalars().all()


def _tamper(path):
    data = bytearray(path.read_bytes())
    data[-1] ^= 0xFF
    path.write_bytes(bytes(data))


# --- scan -----------------------------------------------------------------------------------


def test_startup_scan_registers_metrics_and_initial_active_models(registry, db):
    assert db.execute(select(func.count()).select_from(Model)).scalar_one() == 16
    active = set(db.execute(select(Model.version).where(Model.active)).scalars())
    assert active == BIN_ACTIVE | MULTI_ACTIVE  # decision 5; the SVM control is never active
    assert {
        m.version for m in (STORE.for_task(Task.BINARY) + STORE.for_task(Task.MULTICLASS))
    } == active
    assert len(events(db, EventType.MODEL_REGISTERED)) == 16
    assert len(events(db, EventType.ACTIVE_MODEL_CHANGED)) == 6

    rf = db.execute(
        select(Model).where(Model.version == "rf-binary_n4000_p20-synthetic")
    ).scalar_one()
    rows = db.execute(select(ModelMetric).where(ModelMetric.model_id == rf.id)).scalars().all()
    scopes = {r.scope for r in rows}
    assert scopes == {MetricScope.TEST, MetricScope.CV, MetricScope.TEST_REPETITIONS}
    reps = {r.name: r for r in rows if r.scope == MetricScope.TEST_REPETITIONS}
    assert reps[MetricName.F1_MACRO].value == 0.5 and reps[MetricName.F1_MACRO].count == 5
    test_f1 = next(r for r in rows if r.scope == MetricScope.TEST and r.name == MetricName.F1_MACRO)
    assert test_f1.value == pytest.approx(rf.manifest["test"]["metrics"]["f1_macro"])
    per_class = [r for r in rows if r.traffic_class is not None and r.scope == MetricScope.TEST]
    assert {r.traffic_class.value for r in per_class} == {"Benigno", "Ataque"}


def test_rescan_is_idempotent(registry, db):
    start_registry()
    assert db.execute(select(func.count()).select_from(Model)).scalar_one() == 16
    assert len(events(db, EventType.MODEL_REGISTERED)) == 16


def test_tampered_or_invalid_artifacts_are_rejected_and_audited(
    db_url, db, artifact_dirs, monkeypatch
):
    artifacts, results = artifact_dirs
    _tamper(artifacts / "rf-binary_n0250_p05-synthetic" / "model.joblib")
    _tamper(artifacts / "xgb-binary_n0250_p05-synthetic" / "test_predictions.parquet")
    bad = artifacts / "svm-binary_n0250_p05-synthetic" / "manifest.json"
    bad.write_text(json.dumps({"version_id": "svm-binary_n0250_p05-synthetic"}))
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    registered = set(db.execute(select(Model.version)).scalars())
    assert len(registered) == 13
    rejected = {
        e.detail["carpeta"]: e.detail["motivo"] for e in events(db, EventType.ARTIFACT_REJECTED)
    }
    assert "model.joblib" in rejected["rf-binary_n0250_p05-synthetic"]
    assert "test_predictions.parquet" in rejected["xgb-binary_n0250_p05-synthetic"]
    assert "faltan claves" in rejected["svm-binary_n0250_p05-synthetic"]


def test_hash_is_checked_before_every_load_and_joblib_is_never_reached(
    db_url, db, artifact_dirs, monkeypatch
):
    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    STORE.clear()
    _tamper(artifacts / "qsvc-binary_n4000_p20-synthetic" / "model.joblib")
    real_load = loader.joblib.load
    loaded = []
    monkeypatch.setattr(
        loader.joblib, "load", lambda p: loaded.append(p.parent.name) or real_load(p)
    )
    model_service.load_active(db, STORE)
    assert "qsvc-binary_n4000_p20-synthetic" not in loaded
    assert STORE.get(ModelType.QSVC, Task.BINARY) is None
    assert "SHA-256" in STORE.unavailable[(ModelType.QSVC, Task.BINARY)]
    assert STORE.get(ModelType.RF, Task.BINARY) is not None
    load_events = [
        e for e in events(db, EventType.ARTIFACT_REJECTED) if e.detail["etapa"] == "carga"
    ]
    assert [e.detail["version"] for e in load_events] == ["qsvc-binary_n4000_p20-synthetic"]


# --- active model switch --------------------------------------------------------------------


def test_switch_active_model_updates_db_and_memory(registry, db):
    admin = logged_in(db, "synthetic-admin")
    r = admin.put(
        "/api/config/active",
        json={"model_type": "rf", "task": "binaria", "version": "rf-binary_n0250_p05-synthetic"},
    )
    assert r.status_code == 200
    rf = next(a for a in r.json() if a["model_type"] == "rf" and a["task"] == "binaria")
    assert rf["version"] == "rf-binary_n0250_p05-synthetic" and rf["loaded"] is True
    assert STORE.get(ModelType.RF, Task.BINARY).version == "rf-binary_n0250_p05-synthetic"
    last = events(db, EventType.ACTIVE_MODEL_CHANGED)[-1]
    assert last.detail["antes"] == "rf-binary_n4000_p20-synthetic"


def test_switch_is_atomic_when_the_database_write_fails(registry, db_url, monkeypatch):
    from sqlalchemy import create_engine

    engine = create_engine(db_url)
    with Session(engine) as session:
        user_id = logged_in_user_id(session)
        monkeypatch.setattr(session, "commit", lambda: (_ for _ in ()).throw(RuntimeError("bd")))
        with pytest.raises(RuntimeError):
            model_service.set_active(
                session,
                STORE,
                ModelType.RF,
                Task.BINARY,
                "rf-binary_n0250_p05-synthetic",
                actor=user_id,
                request=None,
            )
    engine.dispose()
    assert STORE.get(ModelType.RF, Task.BINARY).version == "rf-binary_n4000_p20-synthetic"
    with Session(create_engine(db_url)) as check:
        active = check.execute(
            select(Model.version).where(
                Model.model_type == ModelType.RF, Model.task == Task.BINARY, Model.active
            )
        ).scalar_one()
    assert active == "rf-binary_n4000_p20-synthetic"


def logged_in_user_id(session) -> int:
    from tests.conftest import make_user

    return make_user(session, "synthetic-switcher").id


def test_switch_to_a_tampered_artifact_changes_nothing(db_url, db, artifact_dirs, monkeypatch):
    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    admin = logged_in(db, "synthetic-admin")
    _tamper(artifacts / "xgb-binary_n0250_p05-synthetic" / "model.joblib")
    r = admin.put(
        "/api/config/active",
        json={"model_type": "xgb", "task": "binaria", "version": "xgb-binary_n0250_p05-synthetic"},
    )
    assert r.status_code == 503
    assert STORE.get(ModelType.XGB, Task.BINARY).version == "xgb-binary_n4000_p20-synthetic"
    db.expire_all()
    assert (
        db.execute(
            select(Model.active).where(Model.version == "xgb-binary_n4000_p20-synthetic")
        ).scalar_one()
        is True
    )
    assert events(db, EventType.ARTIFACT_REJECTED)[-1].detail["etapa"] == "carga"


def test_switch_rejections(registry, db):
    admin = logged_in(db, "synthetic-admin")
    svm = admin.put(
        "/api/config/active",
        json={"model_type": "svm", "task": "binaria", "version": "svm-binary_n0250_p05-synthetic"},
    )
    assert svm.status_code == 422
    wrong_task = admin.put(
        "/api/config/active",
        json={"model_type": "rf", "task": "multiclase", "version": "rf-binary_n0250_p05-synthetic"},
    )
    assert wrong_task.status_code == 404


def test_only_configurers_can_switch_or_scan(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    assert analyst.get("/api/config/active").status_code == 200
    assert (
        analyst.put(
            "/api/config/active",
            json={
                "model_type": "rf",
                "task": "binaria",
                "version": "rf-binary_n0250_p05-synthetic",
            },
        ).status_code
        == 403
    )
    assert analyst.post("/api/models/scan").status_code == 403


def test_scan_route(registry, db):
    admin = logged_in(db, "synthetic-admin")
    body = admin.post("/api/models/scan").json()
    assert body == {
        "registered": [],
        "rejected": [],
        "already_registered": 16,
        "activated": [],
        "results_only": [],
        "verified": [],
    }


# --- models and metrics routes --------------------------------------------------------------


def test_models_list_and_detail(registry, db):
    viewer = logged_in(db, "synthetic-auditor", "Lector")
    all_models = viewer.get("/api/models").json()
    assert len(all_models) == 16
    qsvc = viewer.get("/api/models", params={"model_type": "qsvc", "task": "binaria"}).json()
    assert {m["condition"] for m in qsvc} == {"binary_n0250_p05", "binary_n4000_p20"}
    svm = viewer.get("/api/models/svm-binary_n4000_p20-synthetic").json()
    assert svm["role"] == "control" and svm["display_name"] == "SVM clásico (control)"
    assert svm["features"] == FEATURES and svm["active"] is False
    assert viewer.get("/api/models/nope").status_code == 404


def test_metrics_summary(registry, db):
    viewer = logged_in(db, "synthetic-analyst", "Investigador")
    r = viewer.get("/api/metrics/summary", params={"task": "binaria", "size": 4000, "prop": 0.2})
    assert r.status_code == 200
    body = r.json()
    assert body["condition"]["condition"] == "binary_n4000_p20"
    assert [row["model"]["model_type"] for row in body["rows"]] == ["rf", "xgb", "qsvc", "svm"]
    rf = body["rows"][0]
    manifest = db.execute(
        select(Model.manifest).where(Model.version == "rf-binary_n4000_p20-synthetic")
    ).scalar_one()
    assert rf["test"]["f1"]["value"] == pytest.approx(manifest["test"]["metrics"]["f1_macro"])
    assert rf["cv"]["f1"]["std"] == pytest.approx(0.01) and rf["cv"]["f1"]["n"] == 5
    assert rf["test_repetitions_f1_macro"] == {"value": 0.5, "std": 0.05, "n": 5}
    assert rf["times"]["inference_ms"]["value"] == pytest.approx(0.01)
    assert rf["times_repetitions"]["train_s"] == {"value": 1.0, "std": 0.1, "n": 5}
    micro = viewer.get(
        "/api/metrics/summary",
        params={"task": "binaria", "size": 4000, "prop": 0.2, "avg": "micro"},
    ).json()
    assert micro["rows"][0]["test"]["f1"]["value"] == pytest.approx(
        manifest["test"]["metrics"]["f1_micro"]
    )
    assert (
        viewer.get(
            "/api/metrics/summary", params={"task": "binaria", "size": 999, "prop": 0.2}
        ).status_code
        == 404
    )


def test_metrics_grid_curves_conditions(registry, db):
    viewer = logged_in(db, "synthetic-analyst", "Investigador")
    grid = viewer.get("/api/metrics/grid", params={"task": "binaria"}).json()
    assert len(grid) == 8 and all(p["repetitions"]["value"] == 0.5 for p in grid)
    size_curve = viewer.get(
        "/api/metrics/curves", params={"task": "multiclase", "axis": "size"}
    ).json()
    assert {(p["size"], p["attack_proportion"]) for p in size_curve} == {(2000, 0.5), (4000, 0.5)}
    imbalance = viewer.get(
        "/api/metrics/curves", params={"task": "multiclase", "axis": "imbalance"}
    ).json()
    assert {p["size"] for p in imbalance} == {2000}
    conds = viewer.get("/api/metrics/conditions", params={"task": "binaria"}).json()
    assert [c["condition"] for c in conds] == ["binary_n0250_p05", "binary_n4000_p20"]


def test_metric_detail_and_importance(registry, db):
    viewer = logged_in(db, "synthetic-analyst", "Investigador")
    d = viewer.get("/api/metrics/xgb-multiclass_n4000_p50-synthetic").json()
    assert d["confusion_matrix"]["labels"][0] == "Benigno"
    assert {c["traffic_class"] for c in d["per_class"]} >= {"Benigno"}
    assert set(d["per_class"][0]["test"]) == {"precision", "recall", "f1", "soporte"}
    imp = viewer.get(
        "/api/metrics/rf-binary_n4000_p20-synthetic/importance", params={"top": 3}
    ).json()
    means = [f["mean"] for f in imp["features"]]
    assert len(means) == 3 and means == sorted(means, reverse=True)
    assert "correlacionados" in imp["note"]
    assert viewer.get("/api/metrics/qsvc-binary_n4000_p20-synthetic/importance").status_code == 404


def test_settings(registry, db):
    admin = logged_in(db, "synthetic-admin")
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    assert {s["key"] for s in analyst.get("/api/config/settings").json()} == {
        k.value for k in SettingKey
    }
    assert (
        analyst.put(
            "/api/config/settings", json={"key": "lote_tamano_maximo_mb", "value": 2}
        ).status_code
        == 403
    )
    assert (
        admin.put(
            "/api/config/settings", json={"key": "lote_tamano_maximo_mb", "value": 500}
        ).status_code
        == 422
    )
    ok = admin.put("/api/config/settings", json={"key": "lote_filas_maximas_qsvc", "value": 7})
    assert ok.status_code == 200 and ok.json()["value"] == 7
    change = events(db, EventType.SETTING_CHANGED)[-1]
    assert change.detail == {"clave": "lote_filas_maximas_qsvc", "antes": 100, "despues": 7}


def test_unloadable_active_model_is_reported(db_url, db, artifact_dirs, monkeypatch):
    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    STORE.clear()
    _tamper(artifacts / "rf-multiclass_n4000_p50-synthetic" / "model.joblib")
    with pytest.raises(ArtifactIntegrityError):
        row = db.execute(
            select(Model).where(Model.version == "rf-multiclass_n4000_p50-synthetic")
        ).scalar_one()
        model_service.load_verified(db, row)
    model_service.load_active(db, STORE)
    admin = logged_in(db, "synthetic-admin")
    rf = next(
        a
        for a in admin.get("/api/config/active").json()
        if a["model_type"] == "rf" and a["task"] == "multiclase"
    )
    assert rf["loaded"] is False and "SHA-256" in rf["unavailable_reason"]
