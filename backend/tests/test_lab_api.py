"""Datasets through the API: dry run, confirmation with hash matching, record, deletion,
retention purge and upload security. Synthetic CSVs and users only."""

import hashlib
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
from sqlalchemy import func, select, update

from app.config import get_settings
from app.db.enums import EventType, JobState
from app.db.models import AuditEvent, Dataset, DatasetClass, DatasetClassification, Training
from app.lab import storage
from app.services import datasets as svc
from tests.conftest import logged_in
from tests.test_lab_analysis import make_csv, synthetic

CSV = {"Content-Type": "text/csv"}


def ip_csv(n_per_class=15) -> bytes:
    rows, header = synthetic(n_per_class=n_per_class)
    return make_csv([[f"10.1.0.{i}", *r] for i, r in enumerate(rows)], ["ip_cliente", *header])


def analyze(client, content, **params):
    params = {"purpose": "entrenamiento", "label_column": "clase", **params}
    return client.post("/api/datasets/analyze", params=params, content=content, headers=CSV)


def confirm(client, content, sha=None, **params):
    params = {
        "purpose": "entrenamiento",
        "label_column": "clase",
        "name": "Sintético",
        "raw_sha256": sha or hashlib.sha256(content).hexdigest(),
        **params,
    }
    return client.post("/api/datasets", params=params, content=content, headers=CSV)


def lab_files() -> list:
    root = storage.root()
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def test_limits_are_published(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    limits = analyst.get("/api/datasets/limits").json()
    assert limits["max_mb"] == 50 and limits["max_train_rows"] == 2000
    assert limits["max_classify_rows"] == 10000 and "25.326" in limits["personal_data_policy"]


def test_dry_run_persists_nothing(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    r = analyze(analyst, ip_csv(), pseudonymize=["ip_cliente"])
    assert r.status_code == 200 and r.json()["ok"] is True
    assert db.execute(select(func.count()).select_from(Dataset)).scalar_one() == 0
    assert lab_files() == []


def test_upload_size_limits(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    admin = logged_in(db, "synthetic-admin")
    admin.put("/api/config/settings", json={"key": "conjunto_tamano_maximo_mb", "value": 1})
    too_big = b"a,b,clase\n" + b"1,2,x\n" * 200_000  # > 1 MB
    assert analyze(analyst, too_big).status_code == 413
    assert confirm(analyst, too_big).status_code == 413

    def chunks():  # no Content-Length: the stream itself is cut at the limit
        for _ in range(300):
            yield b"1,2,x\n" * 1000

    r = analyst.post(
        "/api/datasets/analyze",
        params={"purpose": "entrenamiento", "label_column": "clase"},
        content=chunks(),
        headers=CSV,
    )
    assert r.status_code == 413
    assert (
        analyst.post(
            "/api/datasets/analyze", params={"purpose": "entrenamiento"}, content=b"", headers=CSV
        ).status_code
        == 422
    )


def test_confirm_requires_the_same_file(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    r = confirm(analyst, ip_csv(), sha="0" * 64)
    assert r.status_code == 409 and "huella" in r.json()["detail"]
    assert lab_files() == []


def test_confirm_with_failing_checklist_stores_nothing(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    r = confirm(analyst, ip_csv(n_per_class=5))
    assert r.status_code == 422
    assert r.json()["detail"]["report"]["ok"] is False
    assert (
        lab_files() == []
        and db.execute(select(func.count()).select_from(Dataset)).scalar_one() == 0
    )


def test_confirm_stores_only_the_processed_table(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    content = ip_csv()
    r = confirm(analyst, content, pseudonymize=["ip_cliente"])
    assert r.status_code == 201
    body = r.json()
    assert body["raw_sha256"] == hashlib.sha256(content).hexdigest()
    assert body["task"] == "binaria" and body["attributes"] == 3
    assert {c["name"]: c["count"] for c in body["classes"]} == {"anomalo": 15, "normal": 15}
    assert body["report"]["checklist"] and body["trainings"] == []
    files = lab_files()
    assert [f.relative_to(storage.root()).as_posix() for f in files] == [
        f"conjuntos/{body['id']}.parquet"
    ]
    raw = files[0].read_bytes()
    assert b"10.1.0." not in raw  # the identifiers never reached disk in clear
    frame = pd.read_parquet(files[0])
    assert frame["__seud__ip_cliente"].str.startswith("seud_").all()
    d = db.get(Dataset, body["id"])
    assert d.sha256 == hashlib.sha256(raw).hexdigest()
    assert db.execute(select(func.count()).select_from(DatasetClass)).scalar_one() == 2
    event = db.execute(
        select(AuditEvent).where(AuditEvent.event_type == EventType.DATASET_UPLOADED)
    ).scalar_one()
    assert event.detail["seudonimizadas"] == ["ip_cliente"]


def test_listing_detail_and_permissions(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    admin = logged_in(db, "synthetic-admin")
    reader = logged_in(db, "synthetic-reader", "Lector")
    ds = confirm(analyst, ip_csv()).json()
    assert [d["id"] for d in admin.get("/api/datasets").json()] == [ds["id"]]
    assert admin.get(f"/api/datasets/{ds['id']}").json()["owner"] == "synthetic-analyst"
    # Lector (replanteo 01/12): never the datasets, and read-only
    assert reader.get("/api/datasets").json() == []
    assert reader.get(f"/api/datasets/{ds['id']}").status_code == 404
    assert analyze(reader, ip_csv()).status_code == 403
    assert reader.delete(f"/api/datasets/{ds['id']}").status_code == 403
    assert admin.get("/api/datasets/999").status_code == 404


def test_port_opt_in_is_recorded_in_the_dataset_record_and_audited(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    rows, header = synthetic()
    content = make_csv([[443 + i % 3, *r] for i, r in enumerate(rows)], ["dst_port", *header])
    r = confirm(analyst, content, keep_ports=["dst_port"])
    assert r.status_code == 201, r.text
    ds = r.json()
    assert ds["report"]["ports_kept"] == ["dst_port"] and ds["attributes"] == 4
    stored = db.get(Dataset, ds["id"])
    assert stored.report["ports_kept"] == ["dst_port"]  # informeConjuntoDatos
    event = db.execute(
        select(AuditEvent).where(AuditEvent.event_type == EventType.DATASET_UPLOADED)
    ).scalar_one()
    assert event.detail["puertosIncluidos"] == ["dst_port"]
    # without opting in, the same file keeps the port out
    other = confirm(analyst, content, name="Sin puerto").json()
    assert other["report"]["ports_kept"] == [] and other["attributes"] == 3


def test_analysts_see_only_their_own_datasets_trainings_and_classifications(db_url, db):
    """Least privilege (Ley 25.326): without `ver_todos_los_conjuntos`, a user sees only what
    they uploaded; Administrador has it and sees everything. Lector (`ver_todos_los_experimentos`,
    replanteo 01/12) sees every training and dataset classification, never the datasets nor the
    row-level results."""
    ana = logged_in(db, "synthetic-ana", "Investigador")
    beto = logged_in(db, "synthetic-beto", "Investigador")
    admin = logged_in(db, "synthetic-admin")
    auditor = logged_in(db, "synthetic-auditor", "Lector")
    mine = confirm(ana, ip_csv()).json()
    theirs = confirm(beto, ip_csv(n_per_class=16)).json()
    to_classify = confirm(beto, ip_csv(n_per_class=17), purpose="clasificacion").json()
    t_mine = ana.post("/api/trainings", json={"dataset_id": mine["id"]}).json()
    t_theirs = beto.post("/api/trainings", json={"dataset_id": theirs["id"]}).json()
    beto_id = db.execute(select(Dataset.user_id).where(Dataset.id == theirs["id"])).scalar_one()
    job = DatasetClassification(  # queued directly: the trainer is not running here
        training_id=t_theirs["id"], dataset_id=to_classify["id"], user_id=beto_id
    )
    db.add(job)
    db.commit()

    assert [d["id"] for d in ana.get("/api/datasets").json()] == [mine["id"]]
    assert [t["id"] for t in ana.get("/api/trainings").json()] == [t_mine["id"]]
    assert ana.get("/api/dataset-classifications").json() == []
    for path in (
        f"/api/datasets/{theirs['id']}",
        f"/api/datasets/{to_classify['id']}",
        f"/api/trainings/{t_theirs['id']}",
        f"/api/trainings/{t_theirs['id']}/export.csv",
        f"/api/dataset-classifications/{job.id}",
        f"/api/dataset-classifications/{job.id}/disagreements",
        f"/api/dataset-classifications/{job.id}/export.csv",
    ):
        assert ana.get(path).status_code == 404, path  # as if it did not exist
    # nor can they act on someone else's data
    assert ana.post("/api/trainings", json={"dataset_id": theirs["id"]}).status_code == 404
    assert (
        ana.post(
            "/api/dataset-classifications",
            json={"training_id": t_theirs["id"], "dataset_id": to_classify["id"]},
        ).status_code
        == 404
    )
    assert ana.delete(f"/api/datasets/{theirs['id']}").status_code == 404

    everything = {mine["id"], theirs["id"], to_classify["id"]}
    assert {d["id"] for d in admin.get("/api/datasets").json()} == everything
    for viewer in (admin, auditor):
        trainings = viewer.get("/api/trainings").json()
        assert len(trainings) == 2
        assert {t["user"] for t in trainings} == {"synthetic-ana", "synthetic-beto"}
        assert [j["id"] for j in viewer.get("/api/dataset-classifications").json()] == [job.id]
        assert viewer.get(f"/api/trainings/{t_mine['id']}").status_code == 200
        assert viewer.get(f"/api/trainings/{t_mine['id']}/results").status_code == 200
    assert auditor.get("/api/datasets").json() == []
    for path in (
        f"/api/datasets/{theirs['id']}",
        f"/api/dataset-classifications/{job.id}/disagreements",
        f"/api/dataset-classifications/{job.id}/export.csv",
    ):
        assert auditor.get(path).status_code == 404, path  # row-level data: never
    assert db.execute(select(func.count()).select_from(Training)).scalar_one() == 2


def test_view_all_is_seeded_as_in_the_replanteo(db_url, db):
    """ver_todos_los_conjuntos: Administrador only; ver_todos_los_experimentos: Administrador and
    Lector (docs/db-schema.md, section 22)."""
    for profile, datasets, experiments in (
        ("Administrador", True, True),
        ("Lector", False, True),
        ("Investigador", False, False),
    ):
        client = logged_in(db, f"synthetic-{profile.lower()}", profile)
        perms = client.get("/api/auth/me").json()["permissions"]
        assert ("ver_todos_los_conjuntos" in perms) is datasets, profile
        assert ("ver_todos_los_experimentos" in perms) is experiments, profile


def test_delete_keeps_the_record_and_only_owner_or_admin(db_url, db):
    owner = logged_in(db, "synthetic-owner", "Investigador")
    other = logged_in(db, "synthetic-other", "Investigador")
    admin = logged_in(db, "synthetic-admin")
    a = confirm(owner, ip_csv()).json()
    b = confirm(owner, ip_csv(n_per_class=16)).json()
    assert other.delete(f"/api/datasets/{a['id']}").status_code == 404  # not even visible
    r = owner.delete(f"/api/datasets/{a['id']}")
    assert r.status_code == 200 and r.json()["deletion_reason"] == "pedido"
    assert r.json()["deleted_at"] and r.json()["sha256"] == a["sha256"]  # record kept
    assert owner.delete(f"/api/datasets/{a['id']}").status_code == 409
    assert admin.delete(f"/api/datasets/{b['id']}").status_code == 200
    assert lab_files() == []
    assert (
        len(
            db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.DATASET_DELETED))
            .scalars()
            .all()
        )
        == 2
    )


def test_retention_purge(db_url, db):
    owner = logged_in(db, "synthetic-owner", "Investigador")
    old = confirm(owner, ip_csv()).json()
    fresh = confirm(owner, ip_csv(n_per_class=16)).json()
    db.execute(
        update(Dataset)
        .where(Dataset.id == old["id"])
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    db.commit()
    assert svc.purge_expired(db) == [old["id"]]
    db.expire_all()
    assert db.get(Dataset, old["id"]).deletion_reason.value == "retencion"
    assert db.get(Dataset, fresh["id"]).deleted_at is None
    event = db.execute(
        select(AuditEvent).where(AuditEvent.event_type == EventType.DATASET_DELETED)
    ).scalar_one()
    assert event.user_id is None and event.detail["motivo"] == "retencion"


def test_retention_days_are_fixed_at_upload(db_url, db):
    owner = logged_in(db, "synthetic-owner", "Investigador")
    d = confirm(owner, ip_csv()).json()
    uploaded = datetime.fromisoformat(d["uploaded_at"])
    expires = datetime.fromisoformat(d["expires_at"])
    assert timedelta(days=29, hours=23) < expires - uploaded <= timedelta(days=30, minutes=1)


@pytest.mark.parametrize("rel", ["../etc/passwd", "/etc/passwd", "conjuntos/../../x"])
def test_lab_paths_cannot_escape_the_volume(db_url, rel):
    with pytest.raises(ValueError):
        storage.resolve(rel)
    assert storage.dataset_path(7) == "conjuntos/7.parquet"
    assert get_settings().lab_dir in str(storage.resolve(storage.dataset_path(7)))


def test_names_from_users_never_build_paths(db_url, db):
    owner = logged_in(db, "synthetic-owner", "Investigador")
    r = confirm(owner, ip_csv(), name="../../../etc/passwd")
    assert r.status_code == 201
    assert [f.name for f in lab_files()] == [f"{r.json()['id']}.parquet"]


def test_training_quota_per_user_is_enforced_audited_and_configurable(db_url, db):
    """Replanteo 01/12: at most `entrenamientos_maximos_usuario` (default 2) trainings queued or
    running per user; the next one answers 409 in Spanish and is audited. Synthetic data."""
    ana = logged_in(db, "synthetic-ana", "Investigador")
    beto = logged_in(db, "synthetic-beto", "Investigador")
    admin = logged_in(db, "synthetic-admin")
    mine = confirm(ana, ip_csv()).json()
    theirs = confirm(beto, ip_csv(n_per_class=16)).json()
    for _ in range(2):
        assert ana.post("/api/trainings", json={"dataset_id": mine["id"]}).status_code == 201
    r = ana.post("/api/trainings", json={"dataset_id": mine["id"]})
    assert r.status_code == 409
    assert "máximo por usuario es 2" in r.json()["detail"]
    # the quota is per user: someone else can still train
    assert beto.post("/api/trainings", json={"dataset_id": theirs["id"]}).status_code == 201
    db.expire_all()
    rejected = (
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.TRAINING_REJECTED))
        .scalars()
        .all()
    )
    assert len(rejected) == 1
    assert rejected[0].detail == {
        "idConjuntoDatos": mine["id"],
        "motivo": "cupo_por_usuario",
        "limite": 2,
        "enCurso": 2,
    }
    # a finished training frees a slot
    db.execute(
        update(Training)
        .where(Training.id == db.execute(select(func.min(Training.id))).scalar_one())
        .values(state=JobState.FAILED, started_at=func.now(), finished_at=func.now(), error="x")
    )
    db.commit()
    assert ana.post("/api/trainings", json={"dataset_id": mine["id"]}).status_code == 201
    # configurable by an administrator, within bounds
    key = "entrenamientos_maximos_usuario"
    assert admin.put("/api/config/settings", json={"key": key, "value": 0}).status_code == 422
    assert admin.put("/api/config/settings", json={"key": key, "value": 3}).status_code == 200
    assert ana.post("/api/trainings", json={"dataset_id": mine["id"]}).status_code == 201
    assert ana.post("/api/trainings", json={"dataset_id": mine["id"]}).status_code == 409
