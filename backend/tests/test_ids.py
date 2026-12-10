"""Contract 5.0.0: the NIDS (sensor, detection, alerts, triage, notifications, SOC dashboard).

Everything here is synthetic: the synthetic artifacts of tests/artifacts.py and synthetic
streams (flow ids far from the synthetic test set's 1..40)."""

import ipaddress
import json
import time
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import select, update

from app.db.enums import (
    AlertState,
    EventType,
    FlowOrigin,
    JobState,
    ModelType,
    SettingKey,
    Severity,
    Task,
    TrafficClass,
)
from app.db.models import (
    Alert,
    AlertFlow,
    AuditEvent,
    Classification,
    ClassificationRequest,
    Notification,
    Setting,
    User,
    Verdict,
)
from app.registry.manifest import file_sha256
from app.registry.store import STORE
from app.sensor import stream as stream_mod
from app.sensor import synthetic
from app.services import alerts, notifications, simulation
from app.worker import queue
from tests.artifacts import FEATURES, synthetic_test_set
from tests.conftest import logged_in, make_user

RF, XGB, QSVC = ModelType.RF, ModelType.XGB, ModelType.QSVC
B = TrafficClass.BENIGN
DOS, DDOS, SCAN = TrafficClass.DOS, TrafficClass.DDOS, TrafficClass.PORTSCAN
DOC_NETS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]


# --- severity rules (pure) -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ({RF: DOS, XGB: DOS, QSVC: DOS}, Severity.CRITICAL),
        ({RF: DOS, XGB: DDOS, QSVC: DOS}, Severity.HIGH),
        ({RF: DOS, XGB: DOS, QSVC: B}, Severity.MEDIUM),
        ({RF: DOS, XGB: B, QSVC: B}, Severity.LOW),
        ({RF: B, XGB: B, QSVC: SCAN}, Severity.LOW),
        ({RF: B, XGB: B, QSVC: B}, None),
        # QSVC pending: severity from the two answers, out of three models
        ({RF: DOS, XGB: DOS}, Severity.MEDIUM),
        ({RF: DOS, XGB: B}, Severity.LOW),
        ({RF: B, XGB: B}, None),
    ],
)
def test_severity_rules(answers, expected):
    assert alerts.severity_of(answers) == expected


def test_majority_family_and_ties():
    assert alerts.majority_family({RF: DOS, XGB: DDOS, QSVC: DDOS}) == DDOS
    assert alerts.majority_family({RF: SCAN, XGB: DOS}) == SCAN  # tie: RF first
    assert alerts.majority_family({RF: B, XGB: DOS, QSVC: SCAN}) == DOS
    assert alerts.majority_family({RF: B, XGB: B}) is None


# --- the stream: exclusion of the common test set -------------------------------------------


def _write_stream(directory, ids, x, family, *, synthetic_flag=True):
    frame = pd.DataFrame({"flow_id": np.asarray(ids, dtype=np.int64), "family": family})
    for i, name in enumerate(FEATURES):
        frame[name] = np.asarray(x)[:, i].astype("float32")
    directory.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(directory / "stream.parquet", index=False)
    manifest = {
        "synthetic": synthetic_flag,
        "features": FEATURES,
        "sha256": file_sha256(directory / "stream.parquet"),
    }
    (directory / "stream.json").write_text(json.dumps(manifest))


def _test_frame():
    ids, x, _, family = synthetic_test_set("multiclass")
    frame = pd.DataFrame({"flow_id": ids, "family": family})
    for i, name in enumerate(FEATURES):
        frame[name] = x[:, i].astype("float32")
    return ids, frame


def test_stream_is_verified_and_never_contains_the_test_set(tmp_path):
    test_ids, test_frame = _test_frame()
    rng = np.random.default_rng(3)
    good = tmp_path / "good"
    _write_stream(good, np.arange(1000, 1050), rng.normal(size=(50, 6)), ["Benigno"] * 50)
    s = stream_mod.load(good, FEATURES, test_ids, test_frame)
    assert len(s) == 50 and s.synthetic

    # a flow_id of the common test set
    bad_id = tmp_path / "bad-id"
    _write_stream(bad_id, [1000, 5], rng.normal(size=(2, 6)), ["Benigno"] * 2)
    with pytest.raises(stream_mod.StreamUnavailableError, match="conjunto de prueba"):
        stream_mod.load(bad_id, FEATURES, test_ids, test_frame)

    # a row identical to a test row under another id
    copied = tmp_path / "copied"
    x = np.vstack([rng.normal(size=(1, 6)), test_frame[FEATURES].to_numpy()[:1]])
    _write_stream(copied, [2000, 2001], x, ["Benigno", "DoS"])
    with pytest.raises(stream_mod.StreamUnavailableError, match="idénticas"):
        stream_mod.load(copied, FEATURES, test_ids, test_frame)

    # tampered file
    tampered = tmp_path / "tampered"
    _write_stream(tampered, np.arange(3000, 3010), rng.normal(size=(10, 6)), ["Benigno"] * 10)
    manifest = json.loads((tampered / "stream.json").read_text())
    manifest["sha256"] = "0" * 64
    (tampered / "stream.json").write_text(json.dumps(manifest))
    with pytest.raises(stream_mod.StreamUnavailableError, match="SHA-256"):
        stream_mod.load(tampered, FEATURES, test_ids, test_frame)

    with pytest.raises(stream_mod.StreamUnavailableError, match="make stream"):
        stream_mod.load(tmp_path / "missing", FEATURES, test_ids, test_frame)


def test_simulated_ips_are_deterministic_documentation_addresses():
    seen = {}
    for flow_id in range(500):
        src, dst = stream_mod.simulated_ips(flow_id)
        assert stream_mod.simulated_ips(flow_id) == (src, dst)
        for ip in (src, dst):
            assert any(ipaddress.ip_address(ip) in net for net in DOC_NETS), ip
        assert ipaddress.ip_address(dst) in DOC_NETS[0]  # internal hosts: 192.0.2.0/24
        seen.setdefault(src, set()).add(src)
    assert 2 <= len(seen) <= stream_mod.N_SOURCES


# --- detection end to end with the synthetic models ----------------------------------------


@pytest.fixture
def sensor(registry, tmp_path, monkeypatch):
    """Synthetic stream at STREAM_DIR (flow ids 9e9.., values around the training statistics)."""
    from app.config import get_settings

    model = STORE.get(RF, Task.MULTICLASS)
    directory = tmp_path / "stream"
    synthetic.write(directory, model.features, 300, stats=synthetic.scaler_stats(model.model_obj))
    monkeypatch.setenv("STREAM_DIR", str(directory))
    get_settings.cache_clear()
    stream_mod.STREAM.clear()
    simulation.SIMULATOR.state = simulation.State()
    yield directory
    if simulation.SIMULATOR.state.running:
        simulation.SIMULATOR.stop()
    stream_mod.STREAM.clear()


def _stream_until_alert(db, user_id, limit=300):
    s = simulation.load_stream(STORE)
    for position in range(limit):
        request, alert = simulation.stream_flow(db, STORE, s, position, user_id)
        if alert is not None:
            return request, alert
    raise AssertionError("ningún flujo sintético generó una alerta")


def test_a_streamed_flow_is_classified_and_raises_an_alert(sensor, db):
    admin = make_user(db, "synthetic-admin")
    request, alert = _stream_until_alert(db, admin.id)
    db.expire_all()
    request = db.get(ClassificationRequest, request.id)
    assert request.origin == FlowOrigin.SENSOR and request.task == Task.MULTICLASS
    assert request.stream_flow_id >= synthetic.FIRST_FLOW_ID
    assert request.true_label is not None  # kept only for the live evaluation
    for ip in (request.source_ip, request.destination_ip):
        assert any(ipaddress.ip_address(str(ip)) in net for net in DOC_NETS)
    states = {c.model.model_type: c.state for c in request.classifications}
    assert states == {RF: JobState.DONE, XGB: JobState.DONE, QSVC: JobState.PENDING}
    alert = db.get(Alert, alert.id)
    assert alert.state == AlertState.NEW and alert.occurrences >= 1
    assert alert.severity in (Severity.MEDIUM, Severity.LOW)  # QSVC still pending
    assert alert.family not in (B, TrafficClass.ATTACK)

    # The API never shows the dataset label of a stream flow.
    client = logged_in(db, "synthetic-analyst", "Analista")
    detail = client.get(f"/api/alerts/{alert.id}").json()
    assert detail["qsvc_pending"] is True
    assert {r["model_type"] for r in detail["results"]} == {"rf", "xgb", "qsvc"}
    flow = client.get(f"/api/classifications/{request.id}").json()
    assert flow["true_label"] is None and flow["source_ip"] == str(request.source_ip)
    assert "true_label" not in json.dumps(detail) or '"true_label": null' in json.dumps(detail)


def _sensor_request(db, user_id, answers, source="198.51.100.10", pending_qsvc=False):
    """A synthetic stream request with chosen answers (for grouping and severity tests)."""
    now = datetime.now(UTC)
    req = ClassificationRequest(
        user_id=user_id,
        origin=FlowOrigin.SENSOR,
        task=Task.MULTICLASS,
        features={f: 0.0 for f in FEATURES},
        stream_flow_id=int(time.time_ns() % 10**12),
        true_label=B,
        source_ip=source,
        destination_ip="192.0.2.10",
    )
    for model_type in (RF, XGB, QSVC):
        model = STORE.get(model_type, Task.MULTICLASS)
        if model_type == QSVC and pending_qsvc:
            req.classifications.append(Classification(model_id=model.model_id))
            continue
        req.classifications.append(
            Classification(
                model_id=model.model_id,
                state=JobState.DONE,
                predicted_class=answers[model_type],
                score=0.9,
                time_ms=1.0,
                attempts=1,
                started_at=now,
                finished_at=now,
            )
        )
    db.add(req)
    db.flush()
    alert = alerts.on_flow_classified(db, req)
    db.commit()
    return req, alert


def test_grouping_by_source_and_family_within_the_window(registry, db):
    user = make_user(db, "synthetic-admin")
    _, a1 = _sensor_request(db, user.id, {RF: DOS, XGB: DOS, QSVC: B})
    _, a2 = _sensor_request(db, user.id, {RF: DOS, XGB: DOS, QSVC: DOS})
    assert a1.id == a2.id
    db.refresh(a1)
    assert a1.occurrences == 2 and a1.severity == Severity.CRITICAL  # highest of its flows
    _, other_family = _sensor_request(db, user.id, {RF: SCAN, XGB: SCAN, QSVC: SCAN})
    _, other_source = _sensor_request(
        db, user.id, {RF: DOS, XGB: B, QSVC: B}, source="203.0.113.11"
    )
    assert len({a1.id, other_family.id, other_source.id}) == 3
    # outside the window: a new alert
    db.execute(
        update(Alert)
        .where(Alert.id == a1.id)
        .values(
            created_at=datetime.now(UTC) - timedelta(minutes=30),
            last_seen_at=datetime.now(UTC) - timedelta(minutes=10),
        )
    )
    db.commit()
    _, late = _sensor_request(db, user.id, {RF: DOS, XGB: DOS, QSVC: B})
    assert late.id != a1.id
    # window 0: never grouped
    db.execute(
        update(Setting).where(Setting.key == SettingKey.ALERT_GROUPING_MINUTES).values(value=0)
    )
    db.commit()
    _, again = _sensor_request(db, user.id, {RF: DOS, XGB: DOS, QSVC: B})
    assert again.id != late.id
    # no model says attack: no alert
    _, none = _sensor_request(db, user.id, {RF: B, XGB: B, QSVC: B})
    assert none is None


def test_severity_is_recalculated_when_the_qsvc_answers(registry, db):
    user = make_user(db, "synthetic-admin")
    req, alert = _sensor_request(db, user.id, {RF: DOS, XGB: DOS}, pending_qsvc=True)
    assert alert.severity == Severity.MEDIUM
    job = queue.claim(db)
    assert job is not None
    queue.complete(db, job.classification_id, "DoS", 0.7, 12.0)
    db.expire_all()
    assert db.get(Alert, alert.id).severity == Severity.CRITICAL
    link = db.execute(select(AlertFlow).where(AlertFlow.request_id == req.id)).scalar_one()
    assert link.severity == Severity.CRITICAL

    # Born from the QSVC alone: RF and XGBoost say benign.
    req2, none = _sensor_request(
        db, user.id, {RF: B, XGB: B}, source="203.0.113.12", pending_qsvc=True
    )
    assert none is None
    job = queue.claim(db)
    queue.complete(db, job.classification_id, "PortScan", 0.3, 12.0)
    db.expire_all()
    born = db.execute(
        select(Alert)
        .join(AlertFlow, AlertFlow.alert_id == Alert.id)
        .where(AlertFlow.request_id == req2.id)
    ).scalar_one()
    assert born.severity == Severity.LOW and born.family == SCAN


# --- triage ----------------------------------------------------------------------------------


def test_triage_flow_verdict_assignment_and_audit(registry, db):
    user = make_user(db, "synthetic-admin")
    _, alert = _sensor_request(db, user.id, {RF: DOS, XGB: DOS, QSVC: DOS})
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    url = f"/api/alerts/{alert.id}"

    assert auditor.get(url).status_code == 200
    assert auditor.post(f"{url}/state", json={"state": "en_revision"}).status_code == 403
    # verdict only in review; confirm/discard only through the verdict
    assert analyst.post(f"{url}/verdict", json={"true_class": "DoS"}).status_code == 409
    assert analyst.post(f"{url}/state", json={"state": "confirmada"}).status_code == 422
    assert analyst.post(f"{url}/state", json={"state": "cerrada"}).status_code == 409

    taken = analyst.post(f"{url}/state", json={"state": "en_revision", "comment": "Lo miro"})
    assert taken.status_code == 200
    body = taken.json()
    assert body["state"] == "en_revision" and body["assignee"]["username"] == "synthetic-analyst"
    bad = analyst.post(f"{url}/verdict", json={"true_class": "Ataque"})
    assert bad.status_code == 422
    done = analyst.post(f"{url}/verdict", json={"true_class": "Benigno", "comment": "Backup"})
    assert done.status_code == 200 and done.json()["state"] == "falso_positivo"
    assert done.json()["verdict"]["true_class"] == "Benigno"
    closed = analyst.post(f"{url}/state", json={"state": "cerrada"}).json()
    assert closed["state"] == "cerrada"
    assert analyst.post(f"{url}/state", json={"state": "en_revision"}).status_code == 409
    history = [h["event_type"] for h in closed["history"]]
    assert history == [
        "cambio_estado_alerta",
        "retroalimentacion",
        "cambio_estado_alerta",
        "cambio_estado_alerta",
    ]
    verdict = db.execute(select(Verdict).where(Verdict.alert_id == alert.id)).scalar_one()
    assert verdict.true_class == B and verdict.comment == "Backup"

    # assignment: only to someone who can manage alerts
    _, other = _sensor_request(db, user.id, {RF: SCAN, XGB: SCAN, QSVC: SCAN})
    reader = db.execute(select(User).where(User.username == "synthetic-auditor")).scalar_one()
    admin = logged_in(db, "synthetic-admin2")
    ok = admin.post(f"/api/alerts/{other.id}/assign", json={"user_id": user.id})
    assert ok.status_code == 200 and ok.json()["assignee"]["id"] == user.id
    assert (
        admin.post(f"/api/alerts/{other.id}/assign", json={"user_id": reader.id}).status_code == 422
    )
    assignable = {u["username"] for u in admin.get("/api/alerts/assignees").json()}
    assert "synthetic-analyst" in assignable and "synthetic-auditor" not in assignable
    events = (
        db.execute(
            select(AuditEvent.event_type).where(AuditEvent.event_type == EventType.ALERT_ASSIGNED)
        )
        .scalars()
        .all()
    )
    assert len(events) == 1

    listing = analyst.get("/api/alerts", params={"state": ["cerrada"]}).json()
    assert listing["total"] == 1 and listing["items"][0]["has_verdict"]
    mine = analyst.get("/api/alerts", params={"mine": "true"}).json()
    assert mine["total"] == 1


# --- notifications ---------------------------------------------------------------------------


def test_digest_goes_to_opted_in_managers_once_per_window_with_a_cap(registry, db):
    user = make_user(db, "synthetic-admin")
    for name, profile, on, email in (
        ("synthetic-on", "Analista", True, "on@example.test"),
        ("synthetic-off", "Analista", False, "off@example.test"),
        ("synthetic-reader", "Auditor", True, "reader@example.test"),
    ):
        u = make_user(db, name, profile)
        u.notifications, u.email = on, email
    db.commit()
    _sensor_request(db, user.id, {RF: DOS, XGB: DOS, QSVC: DOS})  # crítica
    _sensor_request(db, user.id, {RF: SCAN, XGB: B, QSVC: B}, source="203.0.113.13")  # baja
    sent = []
    t0 = datetime.now(UTC)
    n = notifications.send_digest(db, sender=lambda cfg, msg: sent.append(msg), at=t0)
    assert n == 1  # only the crítica (minimum: alta)
    assert [m["To"] for m in sent] == ["on@example.test"]
    body = sent[0].get_body(preferencelist=("plain",)).get_content()
    assert "Crítica" in body and "DoS" in body and "/alertas/" in body
    assert "198.51.100" not in body and "atributo" not in body  # no flow data
    # same window: nothing new is sent even with a new alert
    _sensor_request(db, user.id, {RF: DDOS, XGB: DDOS, QSVC: DDOS}, source="203.0.113.14")
    assert notifications.send_digest(db, sender=lambda c, m: sent.append(m), at=t0) == 0
    later = t0 + timedelta(minutes=6)
    assert notifications.send_digest(db, sender=lambda c, m: sent.append(m), at=later) == 1
    # hourly cap
    db.execute(update(Setting).where(Setting.key == SettingKey.NOTIFY_MAX_PER_HOUR).values(value=2))
    db.commit()
    _sensor_request(db, user.id, {RF: DDOS, XGB: DDOS, QSVC: DDOS}, source="203.0.113.15")
    capped = t0 + timedelta(minutes=12)
    assert notifications.send_digest(db, sender=lambda c, m: sent.append(m), at=capped) == 0
    assert db.execute(select(Notification)).scalars().all().__len__() == 2


def test_notification_toggle_in_my_account(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    assert (
        analyst.patch("/api/auth/me", json={"notifications": True}).status_code == 422
    )  # no email
    analyst.patch("/api/auth/me", json={"email": "analyst@example.test"})
    on = analyst.patch("/api/auth/me", json={"notifications": True})
    assert on.status_code == 200 and on.json()["notifications"] is True
    auditor.patch("/api/auth/me", json={"email": "auditor@example.test"})
    assert auditor.patch("/api/auth/me", json={"notifications": True}).status_code == 422


# --- the simulation and the SOC dashboard ---------------------------------------------------


def test_simulation_start_stop_and_dashboard(sensor, db):
    admin = logged_in(db, "synthetic-admin")
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    assert analyst.post("/api/simulation/start", json={"rate": 1}).status_code == 403
    # before the first start the console already knows the stream is synthetic (stream.json)
    before = admin.get("/api/simulation").json()
    assert before["running"] is False and before["synthetic"] is True and before["stream_size"] > 0
    assert admin.post("/api/simulation/start", json={"rate": 50}).status_code == 422
    started = admin.post("/api/simulation/start", json={"rate": 5})
    assert started.status_code == 200 and started.json()["running"] is True
    assert started.json()["synthetic"] is True
    assert admin.post("/api/simulation/start", json={"rate": 5}).status_code == 409
    deadline = time.monotonic() + 15
    while admin.get("/api/simulation").json()["flows"] < 3 and time.monotonic() < deadline:
        time.sleep(0.2)
    stopped = admin.post("/api/simulation/stop").json()
    assert stopped["running"] is False and stopped["flows"] >= 3
    assert admin.post("/api/simulation/stop").status_code == 409
    summary = analyst.get("/api/soc/summary", params={"hours": 1}).json()
    assert summary["flows"] >= 3 and summary["simulation"]["flows_total"] >= 3
    assert set(summary["open_by_severity"]) == {"critica", "alta", "media", "baja"}
    assert len(summary["over_time"]) == 12  # 5-minute buckets over one hour
    kinds = (
        db.execute(
            select(AuditEvent.event_type).where(
                AuditEvent.event_type.in_(
                    [EventType.SIMULATION_STARTED, EventType.SIMULATION_STOPPED]
                )
            )
        )
        .scalars()
        .all()
    )
    assert sorted(kinds) == sorted([EventType.SIMULATION_STARTED, EventType.SIMULATION_STOPPED])


def test_simulation_needs_the_stream(registry, db, tmp_path, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("STREAM_DIR", str(tmp_path / "nothing"))
    get_settings.cache_clear()
    stream_mod.STREAM.clear()
    simulation.SIMULATOR.state = simulation.State()
    admin = logged_in(db, "synthetic-admin")
    r = admin.post("/api/simulation/start", json={"rate": 1})
    assert r.status_code == 503 and "make stream" in r.json()["detail"]
