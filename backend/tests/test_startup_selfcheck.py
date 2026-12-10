"""Startup of the active models and its self-check (testing round of 25/11).

After a Docker Desktop + WSL restart the containers came back with ./artifacts and ./results
mounted as empty directories: the database still had six active models, nothing could be loaded,
every classification answered "No hay modelo activo disponible" and the missing files were
audited as SHA-256 mismatches. Synthetic artifacts only (tests/artifacts.py).
"""

import shutil

from sqlalchemy import select

from app.cli.__main__ import main as cli
from app.db.enums import EventType, ModelType, Task
from app.db.models import AuditEvent, Model
from app.main import start_registry
from app.registry import mounts, selfcheck
from app.registry.store import CLASSIFYING_TYPES, STORE
from app.worker.__main__ import mounts_ready
from tests.conftest import logged_in, point_registry

PAIRS = [(t, task) for task in Task for t in CLASSIFYING_TYPES]


def rejections(db) -> list[AuditEvent]:
    db.expire_all()
    return list(
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.ARTIFACT_REJECTED))
        .scalars()
        .all()
    )


def empty_dir(path):
    shutil.rmtree(path)
    path.mkdir()


def test_healthy_start_loads_the_six_models_and_passes_the_selfcheck(
    db_url, db, artifact_dirs, monkeypatch, capsys
):
    point_registry(monkeypatch, *artifact_dirs)
    assert start_registry() == []
    assert all(STORE.get(t, task) is not None for t, task in PAIRS)
    payload, found = selfcheck.wait_and_check(timeout_s=1)
    assert found == [] and len(payload["models"]) == 6
    assert cli(["selfcheck", "--wait", "1"]) == 0
    assert "los 6 modelos activos están cargados" in capsys.readouterr().out


def test_empty_artifacts_mount_is_reported_not_audited_and_fails_the_selfcheck(
    db_url, db, artifact_dirs, monkeypatch, capsys
):
    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()  # first start: the models are registered and activated
    STORE.clear()
    empty_dir(artifacts)  # the restart after which the mount came back empty

    found = start_registry()
    assert found and "montaje de ./artifacts no está disponible" in found[0]
    for t, task in PAIRS:
        assert STORE.get(t, task) is None
        assert "montaje de ./artifacts" in STORE.unavailable[(t, task)]
        assert "make down && make up" in STORE.unavailable[(t, task)]
    assert rejections(db) == []  # an empty mount is not tampering

    # The reason reaches Modelos (config/active) and Estado del sistema (system/status).
    admin = logged_in(db, "synthetic-admin")
    active = admin.get("/api/config/active").json()
    assert all(not m["loaded"] and "montaje" in m["unavailable_reason"] for m in active)
    status = admin.get("/api/system/status").json()
    assert all(not m["loaded"] and "montaje" in m["reason"] for m in status["models"])
    r = admin.post("/api/classify/test-flow", json={"flow_id": 1, "task": "binaria"})
    assert r.status_code == 503

    assert cli(["selfcheck", "--wait", "1"]) == 1
    err = capsys.readouterr().err
    assert "Autocomprobación FALLIDA" in err and "montaje de ./artifacts" in err


def test_one_missing_artifact_names_the_file_and_the_others_still_load(
    db_url, db, artifact_dirs, monkeypatch, capsys
):
    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    STORE.clear()
    (artifacts / "xgb-binary_n4000_p20-synthetic" / "model.joblib").unlink()

    assert start_registry() == []  # the mount itself is fine
    reason = STORE.unavailable[(ModelType.XGB, Task.BINARY)]
    assert "Falta el artefacto" in reason and "model.joblib" in reason
    assert "SHA-256" not in reason
    loaded = [(t, task) for t, task in PAIRS if STORE.get(t, task) is not None]
    assert len(loaded) == 5
    assert rejections(db) == []
    assert cli(["selfcheck", "--wait", "1"]) == 1
    assert "xgb binaria: Falta el artefacto" in capsys.readouterr().err


def test_a_tampered_artifact_is_still_audited(db_url, db, artifact_dirs, monkeypatch):
    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    STORE.clear()
    path = artifacts / "rf-multiclass_n4000_p50-synthetic" / "model.joblib"
    data = bytearray(path.read_bytes())
    data[-1] ^= 0xFF
    path.write_bytes(bytes(data))
    start_registry()
    assert "no pasó la verificación" in STORE.unavailable[(ModelType.RF, Task.MULTICLASS)]
    assert [e.detail["version"] for e in rejections(db)] == ["rf-multiclass_n4000_p50-synthetic"]


def test_selfcheck_fails_when_the_api_never_wrote_its_report(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("REGISTRY_STATUS_FILE", str(tmp_path / "missing.json"))
    from app.config import get_settings

    get_settings.cache_clear()
    assert cli(["selfcheck", "--wait", "0"]) == 1
    assert "no escribió el informe de inicio" in capsys.readouterr().err


def test_mount_problems_need_registered_models(tmp_path):
    empty = tmp_path / "artifacts"
    empty.mkdir()
    assert mounts.problems(empty, models_registered=False) == []  # a fresh install
    assert mounts.problems(empty, models_registered=True)
    results = tmp_path / "results"
    results.mkdir()
    assert "./results" in mounts.problems(tmp_path, models_registered=True, results_dir=results)[0]


def test_worker_detects_the_empty_mount(db_url, db, artifact_dirs, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from app.db.session import get_engine

    artifacts, results = artifact_dirs
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    assert mounts_ready(factory, str(artifacts)) == []
    empty_dir(artifacts)
    assert "montaje de ./artifacts" in mounts_ready(factory, str(artifacts))[0]
    assert db.execute(select(Model).where(Model.active)).scalars().first() is not None


# --- reference results without the artifacts (replanteo 01/12) ------------------------------


def _reference_only(artifact_dirs):
    """A fresh clone: results/referencia/ committed, ./artifacts empty."""
    from app.registry import reference

    artifacts, results = artifact_dirs
    reference.build(artifacts, results)
    keep = artifacts.parent / "kept-artifacts"
    shutil.copytree(artifacts, keep)
    empty_dir(artifacts)
    return artifacts, results, keep


def test_fresh_clone_shows_the_reference_experiment_without_artifacts(
    db_url, db, artifact_dirs, monkeypatch, capsys
):
    artifacts, results, keep = _reference_only(artifact_dirs)
    point_registry(monkeypatch, artifacts, results)
    assert start_registry() == []  # an empty ./artifacts is expected here, not a broken mount
    db.expire_all()
    rows = db.execute(select(Model)).scalars().all()
    assert len(rows) == 16 and not any(m.artifact_verified for m in rows)
    assert all(STORE.get(t, task) is None for t, task in PAIRS)
    assert all("solo con sus resultados" in STORE.unavailable[p] for p in PAIRS)
    assert rejections(db) == []
    # the dashboard works from the registered manifests and metrics
    viewer = logged_in(db, "synthetic-reader", "Auditor")
    cond = viewer.get("/api/metrics/conditions").json()[0]
    summary = viewer.get(
        "/api/metrics/summary",
        params={"task": cond["task"], "size": cond["size"], "prop": cond["attack_proportion"]},
    ).json()
    assert summary["rows"] and summary["rows"][0]["test"]["f1"]["value"] is not None
    assert all(r["model"]["artifact_verified"] is False for r in summary["rows"])
    # classification is unavailable, with the reason; the self-check passes in results-only mode
    payload, found = selfcheck.wait_and_check(timeout_s=1)
    assert payload["results_only"] is True and found == []
    assert cli(["selfcheck", "--wait", "1"]) == 0
    assert "modo solo resultados" in capsys.readouterr().out
    admin = logged_in(db, "synthetic-admin")
    rf = next(m for m in rows if m.model_type == ModelType.RF)
    r = admin.put(
        "/api/config/active",
        json={"model_type": "rf", "task": rf.task.value, "version": rf.version},
    )
    assert r.status_code == 503 and "solo con sus resultados" in r.json()["detail"]

    # The artifacts arrive (e.g. downloaded): the next start verifies them and loads the models.
    shutil.rmtree(artifacts)
    shutil.copytree(keep, artifacts)
    STORE.clear()
    assert start_registry() == []
    db.expire_all()
    assert all(m.artifact_verified for m in db.execute(select(Model)).scalars())
    assert all(STORE.get(t, task) is not None for t, task in PAIRS)


def test_a_tampered_artifact_never_upgrades_a_results_only_model(
    db_url, db, artifact_dirs, monkeypatch
):
    artifacts, results, keep = _reference_only(artifact_dirs)
    point_registry(monkeypatch, artifacts, results)
    start_registry()
    folder = sorted(keep.iterdir())[0]
    shutil.copytree(folder, artifacts / folder.name)
    with (artifacts / folder.name / "model.joblib").open("ab") as fh:
        fh.write(b"tampered")
    STORE.clear()
    start_registry()
    db.expire_all()
    row = db.execute(select(Model).where(Model.version == folder.name)).scalar_one()
    assert row.artifact_verified is False
    assert [e.detail["carpeta"] for e in rejections(db)] == [folder.name]
