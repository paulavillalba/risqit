"""Lab trainings and dataset classifications: the experiment's own pipeline and search, the
trainer queue (one job at a time, attempts, time limit, recovery) and the split comparison.
Synthetic datasets only; every figure is computed from them."""

import hashlib
import io
import time

import pandas as pd
import pytest
from sklearn.metrics import confusion_matrix, f1_score
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker

from app.db.enums import EventType, JobState
from app.db.models import AuditEvent, DatasetClassification, Model, TrainedModel, Training
from app.lab import storage
from app.lab.analysis import LABEL
from app.lab.training import fold_ids, lab_config, train
from app.trainer import __main__ as trainer
from app.trainer import jobs
from tests.conftest import EXPERIMENT_CONFIG, logged_in
from tests.test_lab_analysis import make_csv, synthetic

CSV = {"Content-Type": "text/csv"}
CONFIG = str(EXPERIMENT_CONFIG)


def frame(n_per_class=20, classes=("normal", "anomalo"), seed=0) -> pd.DataFrame:
    rows, header = synthetic(n_per_class=n_per_class, classes=classes, seed=seed)
    df = pd.DataFrame(rows, columns=header).rename(columns={"clase": LABEL})
    return df.astype({"a": float, "b": float, "c": float})


def upload(client, content: bytes, purpose: str, label: str | None = "clase") -> dict:
    params = {
        "purpose": purpose,
        "name": f"sintético {purpose}",
        "raw_sha256": hashlib.sha256(content).hexdigest(),
    }
    if label:
        params["label_column"] = label
    r = client.post("/api/datasets", params=params, content=content, headers=CSV)
    assert r.status_code == 201, r.text
    return r.json()


def factory(db_url) -> sessionmaker:
    return sessionmaker(bind=create_engine(db_url), expire_on_commit=False)


# --- same code as the experiment --------------------------------------------------------------


def test_lab_config_is_the_experiments_with_the_documented_derivations():
    from risqit_exp.config import load_config

    exp = load_config(CONFIG)
    lab = lab_config(CONFIG, 3)
    assert lab["pipeline"]["pca_components"] == 3
    assert lab["models"]["rf"] == exp["models"]["rf"]
    assert lab["models"]["xgb"] == exp["models"]["xgb"]
    assert lab["models"]["svm"] == exp["models"]["svm"]
    assert lab["cv"] == exp["cv"] and lab.seed == exp.seed == 42
    q_exp, q_lab = exp["models"]["qsvc"], lab["models"]["qsvc"]
    pruned = {float(b) for b in q_exp["reuse_cv"]["bandwidth"]}
    assert [float(b) for b in q_lab["bandwidth"]] == [
        float(b) for b in q_exp["bandwidth"] if float(b) not in pruned
    ]
    assert q_lab["C"] == q_exp["C"] and q_lab["max_iter"] == q_exp["max_iter"]
    assert q_lab["reuse_cv"]["enabled"] is False


def test_training_equals_calling_the_experiment_directly():
    """train() must give exactly what the experiment's functions give on the same rows."""
    from risqit_exp.cv import build_folds
    from risqit_exp.models import MODELS
    from risqit_exp.pipeline import pipeline_from_config

    df = frame()
    features = ["a", "b", "c"]
    trained = {key: (obj, man) for key, obj, man in train(df, features, CONFIG)}
    assert list(trained) == ["rf", "xgb", "qsvc", "svm"]

    cfg = lab_config(CONFIG, 3)
    x, y = df[features].to_numpy(float), df[LABEL].to_numpy(str)
    classes = tuple(sorted(set(y)))
    folds = build_folds(x, y, fold_ids(y, 5, 42), cfg)
    z = pipeline_from_config(cfg).fit_transform(x)
    for key in ("xgb", "svm"):  # the fast ones; rf and qsvc go through the same code path
        search = MODELS[key].search(folds, classes, cfg)
        final = MODELS[key].fit_final(z, y, search.best_params, classes, cfg)
        obj, manifest = trained[key]
        assert manifest["hyperparameters"] == search.best_params
        assert [c["f1_macro_mean"] for c in manifest["cv"]["candidates"]] == [
            c["f1_macro_mean"] for c in search.table
        ]
        expected = MODELS[key].predict(final.payload, z)
        got = MODELS[key].predict(obj["model"], obj["pipeline"].transform(x))
        assert list(got.y_pred) == list(expected.y_pred)
    qsvc = trained["qsvc"][1]
    assert qsvc["pipeline"]["qubits"] == 3 and qsvc["circuit"]["num_qubits"] == 3
    assert qsvc["role"] == "compared" and trained["svm"][1]["role"] == "control"
    assert all(m["origen"] == "usuario" for _, m in trained.values())


# --- trainer end to end ------------------------------------------------------------------------


def test_train_classify_compare_and_delete(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    train_set = upload(analyst, make_csv(*synthetic(n_per_class=20)), "entrenamiento")
    r = analyst.post("/api/trainings", json={"dataset_id": train_set["id"]})
    assert r.status_code == 201 and r.json()["state"] == "pendiente"
    t_id = r.json()["id"]

    assert trainer.process_training(factory(db_url), CONFIG) is True
    detail = analyst.get(f"/api/trainings/{t_id}").json()
    assert detail["state"] == "completado"
    assert [m["model_type"] for m in detail["classical"]] == ["rf", "xgb", "svm"]
    assert [m["model_type"] for m in detail["quantum"]] == ["qsvc"]
    assert detail["classical"][2]["role"] == "control"
    assert detail["quantum"][0]["qubits"] == 3
    assert all(
        m["cv_folds"] == 5 and m["cv_f1_macro"] is not None
        for m in detail["classical"] + detail["quantum"]
    )
    db.expire_all()
    models = (
        db.execute(select(TrainedModel).where(TrainedModel.training_id == t_id)).scalars().all()
    )
    for m in models:
        assert m.path == f"modelos/{m.id}/model.joblib"
        assert storage.verified(m.path, m.sha256)
    assert (
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.TRAINING_FINISHED))
        .scalar_one()
        .detail["estado"]
        == "completado"
    )

    # A labeled set to classify, with the same attributes plus a formula-looking label.
    rows, header = synthetic(n_per_class=12, seed=5)
    rows[0][3] = '=HYPERLINK("http://evil")'
    to_classify = upload(analyst, make_csv(rows, header), "clasificacion")
    r = analyst.post(
        "/api/dataset-classifications", json={"training_id": t_id, "dataset_id": to_classify["id"]}
    )
    assert r.status_code == 201
    job_id = r.json()["id"]
    assert trainer.process_classification(factory(db_url)) is True
    comp = analyst.get(f"/api/dataset-classifications/{job_id}").json()
    assert comp["state"] == "completado" and comp["labeled"] and comp["rows"] == 24
    assert comp["rows_with_unknown_label"] == 1
    db.expire_all()
    job = db.get(DatasetClassification, job_id)
    result = storage.read_parquet(job.path, job.sha256)
    known = result[LABEL].isin(["anomalo", "normal"])
    for summary in comp["classical"] + comp["quantum"]:
        k = summary["model_type"]
        y_true, y_pred = result[LABEL][known], result[f"pred_{k}"][known]
        assert summary["f1_macro"] == pytest.approx(
            f1_score(y_true, y_pred, labels=["anomalo", "normal"], average="macro", zero_division=0)
        )
        assert (
            summary["confusion_matrix"]["matrix"]
            == confusion_matrix(y_true, y_pred, labels=["anomalo", "normal"]).tolist()
        )
        assert sum(summary["counts"].values()) == 24 and summary["time_per_flow_ms"] > 0
    preds = result[[f"pred_{k}" for k in ("rf", "xgb", "qsvc", "svm")]].to_numpy()
    assert comp["disagreements"] == int((preds != preds[:, :1]).any(axis=1).sum())
    page = analyst.get(f"/api/dataset-classifications/{job_id}/disagreements").json()
    assert page["total"] == comp["disagreements"]

    # Dashboard view (contract 3.0.0): CV from the manifests, test = the labeled classification.
    res = analyst.get(f"/api/trainings/{t_id}/results").json()
    assert [m["model_type"] for m in res["models"]] == ["rf", "xgb", "qsvc", "svm"]
    assert res["labeled_classifications"] == 1 and res["test"]["id"] == job_id
    assert res["test"]["classical"] == comp["classical"]
    for m in res["models"]:
        summary = next(x for x in models if x.model_type.value == m["model_type"]).manifest["cv"][
            "summary"
        ]
        assert m["cv"]["f1_macro"]["mean"] == pytest.approx(summary["f1_macro"]["mean"])
        assert m["cv"]["f1_macro"]["std"] == pytest.approx(summary["f1_macro"]["std"])
        assert set(m["cv_per_class"]) == {"anomalo", "normal"}
        assert m["total_train_s"] == pytest.approx(m["cv_search_s"] + m["train_s"])
    other = logged_in(db, "synthetic-other", "Investigador")
    assert other.get(f"/api/trainings/{t_id}/results").status_code == 404
    reader = logged_in(db, "synthetic-reader", "Lector")
    seen = reader.get(f"/api/trainings/{t_id}/results").json()
    assert seen["user"] == "synthetic-analyst" and seen["test"]["id"] == job_id

    csv_text = analyst.get(f"/api/dataset-classifications/{job_id}/export.csv").text
    exported = pd.read_csv(io.StringIO(csv_text.lstrip("﻿")), sep=";")
    assert '\'=HYPERLINK("http://evil")' in exported["Etiqueta real"].tolist()
    assert not exported["Etiqueta real"].astype(str).str.startswith("=").any()

    # Lab models live in their own table: the experiment's registry and dashboard never see them.
    assert db.execute(select(func.count()).select_from(Model)).scalar_one() == 0
    assert analyst.get("/api/models").json() == []

    # Deleting the training set removes the derived model files but keeps the lineage.
    assert analyst.delete(f"/api/datasets/{train_set['id']}").status_code == 200
    db.expire_all()
    for m in db.execute(select(TrainedModel)).scalars():
        assert m.path is None and m.deleted_at is not None and m.manifest["cv"]["summary"]
    lineage = analyst.get(f"/api/datasets/{train_set['id']}").json()
    assert lineage["trainings"][0]["models"] and all(
        m["deleted"] for m in lineage["trainings"][0]["models"]
    )
    again = analyst.post(
        "/api/dataset-classifications", json={"training_id": t_id, "dataset_id": to_classify["id"]}
    )
    assert again.status_code == 409


def test_classification_needs_the_training_attributes(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    ds = upload(analyst, make_csv(*synthetic(n_per_class=20)), "entrenamiento")
    t = analyst.post("/api/trainings", json={"dataset_id": ds["id"]}).json()
    db.execute(
        update(Training)
        .where(Training.id == t["id"])
        .values(
            state=JobState.DONE, started_at=Training.created_at, finished_at=Training.created_at
        )
    )
    for key in ("rf", "xgb", "qsvc", "svm"):
        db.add(
            TrainedModel(
                training_id=t["id"],
                model_type=key,
                path=f"modelos/x{key}",
                sha256="0" * 64,
                manifest={"data": {"features": ["a", "b", "c"]}, "synthetic": True},
            )
        )
    db.commit()
    rows, _ = synthetic(n_per_class=12)
    other = upload(
        analyst, make_csv([[r[0], r[1]] for r in rows], ["a", "z"]), "clasificacion", label=None
    )
    r = analyst.post(
        "/api/dataset-classifications", json={"training_id": t["id"], "dataset_id": other["id"]}
    )
    assert r.status_code == 409 and "b, c" in r.json()["detail"]
    assert analyst.post("/api/trainings", json={"dataset_id": other["id"]}).status_code == 409


# --- queue behaviour ----------------------------------------------------------------------------


def failing_training(conn, *args):
    conn.send(("error", "RuntimeError: falla inducida (sintética)"))
    conn.close()


def slow_training(conn, *args):
    time.sleep(30)


def test_training_failure_retries_then_fails_without_side_effects(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    ds = upload(analyst, make_csv(*synthetic(n_per_class=20)), "entrenamiento")
    t_id = analyst.post("/api/trainings", json={"dataset_id": ds["id"]}).json()["id"]
    f = factory(db_url)
    trainer.process_training(f, CONFIG, target=failing_training)
    db.expire_all()
    assert db.get(Training, t_id).state == JobState.PENDING
    trainer.process_training(f, CONFIG, target=failing_training)
    db.expire_all()
    t = db.get(Training, t_id)
    assert t.state == JobState.FAILED and t.attempts == 2 and "falla inducida" in t.error
    assert db.execute(select(TrainedModel)).first() is None
    assert trainer.process_training(f, CONFIG) is False  # nothing left in the queue
    assert [p for p in storage.root().rglob("*.joblib")] == []


def test_training_time_limit(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    ds = upload(analyst, make_csv(*synthetic(n_per_class=20)), "entrenamiento")
    t_id = analyst.post("/api/trainings", json={"dataset_id": ds["id"]}).json()["id"]
    t0 = time.perf_counter()
    trainer.process_training(factory(db_url), CONFIG, target=slow_training, timeout_s=0.5)
    assert time.perf_counter() - t0 < 10
    db.expire_all()
    assert "tiempo máximo" in db.get(Training, t_id).error


def test_one_job_at_a_time_and_recovery(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    ds = upload(analyst, make_csv(*synthetic(n_per_class=20)), "entrenamiento")
    first = analyst.post("/api/trainings", json={"dataset_id": ds["id"]}).json()["id"]
    second = analyst.post("/api/trainings", json={"dataset_id": ds["id"]}).json()["id"]
    from app.services import queues

    f = factory(db_url)
    with f() as s:
        assert queues.claim(s, Training) == (first, 1)  # oldest first
    with f() as s:
        assert queues.recover(s, Training) == 1
    db.expire_all()
    assert db.get(Training, first).state == JobState.PENDING
    assert db.get(Training, second).state == JobState.PENDING
    busy = analyst.delete(f"/api/datasets/{ds['id']}")
    assert busy.status_code == 409  # pending trainings use it


def test_jobs_verify_files_before_reading(tmp_path):
    path = tmp_path / "x.parquet"
    pd.DataFrame({"a": [1]}).to_parquet(path)
    with pytest.raises(RuntimeError, match="integridad"):
        jobs._read_verified(jobs.FileRef(str(path), "0" * 64))
