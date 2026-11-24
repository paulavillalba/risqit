"""Alerts (severity, states, assignment, comments), analyst feedback and its export, CSV
injection protection. Synthetic models, rows and users only."""

import io
import re
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import func, select

from app.db.enums import EventType, FlowOrigin, JobState, ModelType, Task, TrafficClass
from app.db.models import Alert, AuditEvent, Classification, ClassificationRequest, Feedback
from app.registry.store import STORE
from app.services import alerts
from app.services.export import safe_cell, to_csv
from app.worker import queue
from tests.artifacts import FEATURES, synthetic_test_set
from tests.conftest import logged_in, make_user
from tests.test_lab_analysis import LIMITS

A, B = TrafficClass.ATTACK, TrafficClass.BENIGN


def make_request(db, user_id: int, preds: dict[ModelType, TrafficClass | None]) -> int:
    """A synthetic manual request with chosen predictions (None = QSVC still pending)."""
    req = ClassificationRequest(
        user_id=user_id,
        origin=FlowOrigin.MANUAL,
        task=Task.BINARY,
        features={f: 0.0 for f in FEATURES},
    )
    now = datetime.now(UTC)
    for model_type, cls in preds.items():
        model = STORE.get(model_type, Task.BINARY)
        if cls is None:
            req.classifications.append(
                Classification(model_id=model.model_id, state=JobState.PENDING)
            )
        else:
            req.classifications.append(
                Classification(
                    model_id=model.model_id,
                    state=JobState.DONE,
                    predicted_class=cls,
                    score=0.9,
                    time_ms=1.0,
                    attempts=1,
                    started_at=now,
                    finished_at=now,
                )
            )
    db.add(req)
    db.flush()
    alerts.ensure_alert(db, req.id)
    db.commit()
    return req.id


def severity(client, request_id: int) -> str | None:
    item = client.get("/api/history", params={"page_size": 100}).json()["items"]
    match = [i for i in item if i["request_id"] == request_id]
    return match[0]["alert"]["severity"] if match and match[0]["alert"] else None


RF, XGB, QSVC = ModelType.RF, ModelType.XGB, ModelType.QSVC


def test_severity_from_agreement(registry, db):
    user = make_user(db, "synthetic-analyst", "Analista")
    admin = logged_in(db, "synthetic-admin")
    high = make_request(db, user.id, {RF: A, XGB: A, QSVC: A})
    medium = make_request(db, user.id, {RF: A, XGB: A, QSVC: B})
    low = make_request(db, user.id, {RF: A, XGB: B, QSVC: B})
    none = make_request(db, user.id, {RF: B, XGB: B, QSVC: B})
    assert severity(admin, high) == "alta"
    assert severity(admin, medium) == "media"
    assert severity(admin, low) == "baja"
    assert severity(admin, none) is None
    assert db.execute(select(func.count()).select_from(Alert)).scalar_one() == 3


def test_late_qsvc_updates_or_creates_the_alert(registry, db):
    user = make_user(db, "synthetic-analyst", "Analista")
    admin = logged_in(db, "synthetic-admin")
    upgraded = make_request(db, user.id, {RF: A, XGB: B, QSVC: None})
    assert severity(admin, upgraded) == "baja"  # 1 of 2 completed
    only_qsvc = make_request(db, user.id, {RF: B, XGB: B, QSVC: None})
    assert severity(admin, only_qsvc) is None
    for rid in (upgraded, only_qsvc):
        job = db.execute(
            select(Classification).where(
                Classification.request_id == rid, Classification.state == JobState.PENDING
            )
        ).scalar_one()
        job.state, job.started_at, job.attempts = JobState.RUNNING, datetime.now(UTC), 1
        db.commit()
        queue.complete(db, job.id, "Ataque", 1.5, 2.0)  # the worker's completion path
    assert severity(admin, upgraded) == "media"
    assert severity(admin, only_qsvc) == "baja"


def test_alerts_from_test_flows_and_one_per_request(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    rf = STORE.get(RF, Task.BINARY).predictions
    attack_flow = int(rf.index[rf["y_pred"] == "Ataque"][0])
    body = analyst.post(
        "/api/classify/test-flow", json={"flow_id": attack_flow, "task": "binaria"}
    ).json()
    assert body["alert"]["state"] == "nueva"
    alerts.ensure_alert(db, body["request_id"])
    db.commit()
    assert db.execute(select(func.count()).select_from(Alert)).scalar_one() == 1


def test_alert_workflow_assignment_comments_and_verdict(registry, db):
    user = make_user(db, "synthetic-requester", "Analista")
    rid = make_request(db, user.id, {RF: A, XGB: A, QSVC: B})
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    page = auditor.get("/api/alerts", params={"severity": "media"}).json()
    assert page["total"] == 1
    alert_id = page["items"][0]["id"]
    assert page["items"][0]["request"]["request_id"] == rid

    me = analyst.get("/api/auth/me").json()["id"]
    auditor_id = auditor.get("/api/auth/me").json()["id"]
    assert {u["username"] for u in analyst.get("/api/alerts/assignees").json()} >= {
        "synthetic-analyst"
    }
    assert (
        analyst.patch(f"/api/alerts/{alert_id}", json={"assignee_id": auditor_id}).status_code
        == 422
    )
    r = analyst.patch(f"/api/alerts/{alert_id}", json={"assignee_id": me, "state": "en_revision"})
    assert r.status_code == 200 and r.json()["assignee"]["id"] == me
    assert (
        analyst.post(
            f"/api/alerts/{alert_id}/comments", json={"text": "Revisando el flujo sintético"}
        ).status_code
        == 201
    )
    assert (
        auditor.post(f"/api/alerts/{alert_id}/comments", json={"text": "no"}).status_code == 403
    )  # Auditor: read-only

    bad = analyst.patch(f"/api/alerts/{alert_id}", json={"state": "confirmada"})
    assert bad.status_code == 422 and "clase de ataque" in bad.json()["detail"]
    wrong_task = analyst.patch(
        f"/api/alerts/{alert_id}", json={"state": "confirmada", "verdict_class": "DoS"}
    )
    assert wrong_task.status_code == 422
    ok = analyst.patch(
        f"/api/alerts/{alert_id}", json={"state": "confirmada", "verdict_class": "Ataque"}
    )
    assert ok.status_code == 200 and ok.json()["closed_at"]
    assert ok.json()["comment_history"][0]["text"] == "Revisando el flujo sintético"
    fb = db.execute(select(Feedback).where(Feedback.request_id == rid)).scalar_one()
    assert fb.true_class == A and fb.origin.value == "alerta"
    assert (
        analyst.patch(f"/api/alerts/{alert_id}", json={"state": "nueva"}).status_code == 422
    )  # must reopen first
    reopened = analyst.patch(f"/api/alerts/{alert_id}", json={"state": "en_revision"}).json()
    assert reopened["closed_at"] is None
    fp = analyst.patch(f"/api/alerts/{alert_id}", json={"state": "falso_positivo"}).json()
    assert fp["request"]["verdict"]["true_class"] == "Benigno"
    unassigned = analyst.patch(f"/api/alerts/{alert_id}", json={"assignee_id": 0}).json()
    assert unassigned["assignee"] is None
    types = [e.event_type for e in db.execute(select(AuditEvent)).scalars()]
    for expected in (
        EventType.ALERT_ASSIGNED,
        EventType.ALERT_STATE_CHANGED,
        EventType.ALERT_COMMENTED,
        EventType.FEEDBACK,
    ):
        assert expected in types


def test_alert_export(registry, db):
    user = make_user(db, "synthetic-requester", "Analista")
    make_request(db, user.id, {RF: A, XGB: A, QSVC: A})
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    r = auditor.get("/api/alerts/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith("﻿".encode())  # BOM for Excel
    frame = pd.read_csv(io.StringIO(r.text.lstrip("﻿")), sep=";")
    assert frame.loc[0, "Severidad"] == "Alta" and frame.loc[0, "Clase QSVC"] == "Ataque"
    assert frame.loc[0, "Estado"] == "Nueva" and frame.loc[0, "Origen"] == "Registro manual"
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}", frame.loc[0, "Fecha"])
    assert (
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.EXPORT))
        .scalar_one()
        .detail["reporte"]
        == "alertas"
    )


def test_history_verdict(registry, db):
    user = make_user(db, "synthetic-requester", "Analista")
    rid = make_request(db, user.id, {RF: B, XGB: B, QSVC: B})
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    assert (
        analyst.put(f"/api/history/{rid}/verdict", json={"true_class": "DoS"}).status_code == 422
    )  # binary task
    r = analyst.put(f"/api/history/{rid}/verdict", json={"true_class": "Ataque"})
    assert r.status_code == 200 and r.json()["verdict"]["origin"] == "historial"
    again = analyst.put(f"/api/history/{rid}/verdict", json={"true_class": "Benigno"}).json()
    assert again["verdict"]["true_class"] == "Benigno"  # one verdict per request, updated
    assert db.execute(select(func.count()).select_from(Feedback)).scalar_one() == 1
    assert (
        auditor.put(f"/api/history/{rid}/verdict", json={"true_class": "Ataque"}).status_code == 403
    )
    assert (
        analyst.put("/api/history/99999/verdict", json={"true_class": "Ataque"}).status_code == 404
    )


def test_feedback_export_can_be_uploaded_again_for_retraining(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    _, x, _, _ = synthetic_test_set("binary")
    for i, row in enumerate(x[:24]):
        body = analyst.post(
            "/api/classify/manual",
            json={"task": "binaria", "csv_row": ",".join(str(v) for v in row)},
        ).json()
        verdict = "Ataque" if i % 2 else "Benigno"
        analyst.put(f"/api/history/{body['request_id']}/verdict", json={"true_class": verdict})
    test_flow = analyst.post("/api/classify/test-flow", json={"flow_id": 2, "task": "binaria"})
    analyst.put(
        f"/api/history/{test_flow.json()['request_id']}/verdict", json={"true_class": "Benigno"}
    )
    r = analyst.get("/api/feedback/export.csv")
    frame = pd.read_csv(io.StringIO(r.text.lstrip("﻿")), sep=";", decimal=",")
    assert list(frame.columns[:4]) == ["Solicitud", "Origen", "Tarea", "Flujo de prueba"]
    assert FEATURES[0] in frame.columns and len(frame) == 25
    test_row = frame[frame["Origen"] == "Flujo de prueba"].iloc[0]
    # Contract 2.4.0: test flows carry their attributes, read from the verified test set.
    assert test_row["Flujo de prueba"] == "F2"
    assert test_row[FEATURES[0]] == pytest.approx(float(np.float32(x[1][0])), rel=1e-5)
    assert "," in r.text.split("\r\n")[1]  # decimal comma

    from app.lab import analysis

    result = analysis.analyze(
        r.content, "entrenamiento", "Clase verificada", [], LIMITS, "", registry[1]
    )
    assert result.report.ok, [c for c in result.report.checklist if not c.ok]
    assert result.report.attributes == FEATURES  # ids and metadata excluded automatically


@pytest.mark.parametrize(
    "value,expected",
    [
        ("=SUM(A1)", "'=SUM(A1)"),
        ("+1", "'+1"),
        ("-cmd", "'-cmd"),
        ("@x", "'@x"),
        ("\tx", "'\tx"),
        ("\rx", "'\rx"),
        ("normal", "normal"),
        (-1.5, "-1,5"),  # numbers are formatted by us: never prefixed
        (3, "3"),
        (0.000125, "0,000125"),
        (None, ""),
        (True, "Sí"),
        (False, "No"),
    ],
)
def test_csv_cells_are_safe(value, expected):
    assert safe_cell(value) == expected


def test_csv_writer_protects_headers_and_rows():
    text = to_csv(["=h", "b"], [["=x", 1.5], [-2, "ok"]])
    assert text.splitlines() == ["'=h;b", "'=x;1,5", "-2;ok"]
