"""Classification of test flows, manual rows and batches, and the history (RF-CLA-01,
RF-CLA-02, RF-HIS-01, RNF-03). Synthetic artifacts and synthetic rows only."""

import io
import time

from sqlalchemy import select

from app.db.enums import EventType, JobState, ModelType, Task
from app.db.models import AuditEvent, Classification
from app.registry.inference import predict
from app.registry.store import STORE
from tests.artifacts import FEATURES, synthetic_test_set
from tests.conftest import logged_in, login, make_user, new_client


def _row(values) -> str:
    return ",".join(str(v) for v in values)


def _sample(task="binary", i=0):
    _, x, _, _ = synthetic_test_set(task)
    return x[i]


def test_test_flow_listing(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    page = analyst.get("/api/test-flows", params={"task": "binaria", "page_size": 10}).json()
    assert page["total"] == 40 and len(page["items"]) == 10
    attacks = analyst.get("/api/test-flows", params={"task": "binaria", "label": "Ataque"}).json()
    assert attacks["total"] > 0 and all(i["true_label"] == "Ataque" for i in attacks["items"])
    auditor = logged_in(db, "synthetic-auditor", "Lector")
    assert auditor.get("/api/test-flows", params={"task": "binaria"}).status_code == 403


def test_classify_test_flow_returns_stored_predictions_and_true_label(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    r = analyst.post("/api/classify/test-flow", json={"flow_id": 3, "task": "multiclase"})
    assert r.status_code == 201
    body = r.json()
    assert body["origin"] == "prueba" and body["test_flow_id"] == 3
    assert [m["model_type"] for m in body["results"]] == ["rf", "xgb", "qsvc"]
    assert all(m["state"] == "completado" for m in body["results"])
    for m in body["results"]:
        model = STORE.get(ModelType(m["model_type"]), Task.MULTICLASS)
        stored = model.predictions.loc[3]
        assert m["predicted_class"] == stored["y_pred"]
        assert m["score"] == stored["score"]
        assert m["score_label"] == model.score_label
        assert body["true_label"] == stored["y_true"]
    labels = {m["predicted_class"] for m in body["results"]}
    assert body["disagreement"] is (len(labels) > 1)
    assert (
        analyst.post(
            "/api/classify/test-flow", json={"flow_id": 99999, "task": "binaria"}
        ).status_code
        == 404
    )


def test_classification_needs_loaded_models(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    r = analyst.post("/api/classify/test-flow", json={"flow_id": 1, "task": "binaria"})
    assert r.status_code == 503 and "rf" in r.json()["detail"]


def test_manual_row_classic_now_qsvc_pending(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    x = _sample()
    t0 = time.perf_counter()
    r = analyst.post("/api/classify/manual", json={"task": "binaria", "csv_row": _row(x)})
    elapsed = time.perf_counter() - t0
    assert r.status_code == 201
    assert elapsed < 2.0  # RNF-03: classical answer in under 2 s
    body = r.json()
    states = {m["model_type"]: m["state"] for m in body["results"]}
    assert states == {"rf": "completado", "xgb": "completado", "qsvc": "pendiente"}
    for m in body["results"][:2]:
        model = STORE.get(ModelType(m["model_type"]), Task.BINARY)
        expected = predict(model.model_obj, x.reshape(1, -1))
        assert m["predicted_class"] == expected.predicted[0]
        assert m["score"] == expected.score[0]
        assert m["time_ms"] >= 0
    assert body["features"] == dict(zip(FEATURES, x.tolist(), strict=True))
    polled = analyst.get(f"/api/classifications/{body['request_id']}").json()
    assert polled["results"][2]["state"] == "pendiente"
    assert analyst.get("/api/classifications/99999").status_code == 404


def test_manual_row_with_header_in_any_order(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    x = _sample(i=1)
    order = list(reversed(range(len(FEATURES))))
    text = _row([FEATURES[i] for i in order]) + "\n" + _row([x[i] for i in order])
    r = analyst.post("/api/classify/manual", json={"task": "binaria", "csv_row": text})
    assert r.status_code == 201
    assert r.json()["features"] == dict(zip(FEATURES, x.tolist(), strict=True))


def test_manual_row_validation_names_each_attribute(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    x = [str(v) for v in _sample()]

    def errors(text):
        r = analyst.post("/api/classify/manual", json={"task": "binaria", "csv_row": text})
        assert r.status_code == 422
        return {(e["attribute"], e["problem"].split(":")[0]) for e in r.json()["detail"]["errors"]}

    bad = x.copy()
    bad[1], bad[2], bad[3] = "abc", "inf", ""
    assert errors(_row(bad)) == {
        (FEATURES[1], "no es numérico"),
        (FEATURES[2], "no puede ser infinito ni NaN"),
        (FEATURES[3], "falta el valor"),
    }
    assert errors(_row(x[:-1])) == {
        (None, "se esperaban 6 valores en el orden del esquema y hay 5")
    }
    header = FEATURES[:-1] + ["intruso"]
    assert errors(_row(header) + "\n" + _row(x)) == {
        (FEATURES[-1], "falta el atributo"),
        ("intruso", "atributo desconocido"),
    }
    assert errors("1\n2\n3") == {(None, "pegá una sola fila (con o sin encabezado)")}
    assert db.execute(select(Classification)).first() is None  # nothing was stored


def _csv(rows, header=FEATURES) -> bytes:
    lines = [_row(header)] + [_row(r) for r in rows]
    return ("\n".join(lines) + "\n").encode()


def test_batch_classification(registry, db):
    admin = logged_in(db, "synthetic-admin")
    admin.put("/api/config/settings", json={"key": "lote_filas_maximas_qsvc", "value": 2})
    _, x, _, _ = synthetic_test_set("binary")
    rows = [list(x[0]), list(x[1]), ["no-numero"] + list(x[2][1:]), list(x[3])]
    r = admin.post(
        "/api/classify/batch",
        data={"task": "binaria"},
        files={"file": ("lote_sintetico.csv", io.BytesIO(_csv(rows)), "text/csv")},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["total_rows"] == 4 and body["valid_rows"] == 3
    assert body["invalid_rows"] == [
        {"row": 4, "errors": [{"attribute": FEATURES[0], "problem": "no es numérico: 'no-numero'"}]}
    ]
    assert body["qsvc_enqueued"] == 2 and body["qsvc_skipped"] == 1
    assert sum(body["summary"]["rf"].values()) == 3 and "qsvc" not in body["summary"]
    pending = (
        db.execute(select(Classification).where(Classification.state == JobState.PENDING))
        .scalars()
        .all()
    )
    assert len(pending) == 2
    event = db.execute(
        select(AuditEvent).where(AuditEvent.event_type == EventType.BATCH_CLASSIFIED)
    ).scalar_one()
    assert event.detail["archivo"] == "lote_sintetico.csv" and event.detail["invalidas"] == 1


def test_batch_limits_and_header(registry, db):
    admin = logged_in(db, "synthetic-admin")
    admin.put("/api/config/settings", json={"key": "lote_tamano_maximo_mb", "value": 1})
    big = b"x" * (1024 * 1024 + 1)
    r = admin.post(
        "/api/classify/batch",
        data={"task": "binaria"},
        files={"file": ("grande.csv", io.BytesIO(big), "text/csv")},
    )
    assert r.status_code == 413
    no_attr = _csv([[1, 2, 3, 4, 5]], header=FEATURES[:-1])
    r = admin.post(
        "/api/classify/batch",
        data={"task": "binaria"},
        files={"file": ("x.csv", io.BytesIO(no_attr), "text/csv")},
    )
    assert r.status_code == 422
    assert r.json()["detail"]["errors"] == [
        {"attribute": FEATURES[-1], "problem": "falta el atributo"}
    ]


def test_history_filters_pagination_and_disagreement(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    for flow in (1, 2, 3):
        analyst.post("/api/classify/test-flow", json={"flow_id": flow, "task": "binaria"})
    analyst.post("/api/classify/manual", json={"task": "binaria", "csv_row": _row(_sample())})
    # Replanteo 01/12: each user sees their own requests; "ver todos los experimentos" sees all.
    other = logged_in(db, "synthetic-other", "Investigador")
    assert other.get("/api/history").json()["total"] == 0
    assert other.get("/api/history/summary").json()["total"] == 0
    assert analyst.get("/api/history").json()["total"] == 4
    auditor = logged_in(db, "synthetic-admin")
    page = auditor.get("/api/history", params={"page_size": 2}).json()
    assert page["total"] == 4 and len(page["items"]) == 2
    assert page["items"][0]["origin"] == "manual"  # newest first
    assert page["items"][0]["username"] == "synthetic-analyst"
    tests_only = auditor.get("/api/history", params={"origin": "prueba"}).json()
    assert tests_only["total"] == 3
    rf_attack = auditor.get("/api/history", params={"model": "rf", "label": "Ataque"}).json()
    expected = sum(
        STORE.get(ModelType.RF, Task.BINARY).predictions.loc[f]["y_pred"] == "Ataque"
        for f in (1, 2, 3)
    ) + int(
        predict(STORE.get(ModelType.RF, Task.BINARY).model_obj, _sample().reshape(1, -1)).predicted[
            0
        ]
        == "Ataque"
    )
    assert rf_attack["total"] == expected
    future = auditor.get("/api/history", params={"from": "2100-01-01T00:00:00Z"}).json()
    assert future["total"] == 0
    for item in tests_only["items"]:
        classes = {m["predicted_class"] for m in item["results"]}
        assert item["disagreement"] is (len(classes) > 1)


def test_history_disagreement_filter_and_exact_summary(registry, db):
    """`disagreement` filters server-side and /history/summary counts exactly, for the same
    filters, what the listing shows (synthetic artifacts and rows)."""
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    for flow in range(1, 13):
        analyst.post("/api/classify/test-flow", json={"flow_id": flow, "task": "binaria"})
    manual = analyst.post(
        "/api/classify/manual", json={"task": "binaria", "csv_row": _row(_sample())}
    ).json()  # the QSVC stays pending: no worker runs in this test
    assert manual["request_id"]
    auditor = logged_in(db, "synthetic-admin")
    everything = auditor.get("/api/history", params={"page_size": 100}).json()["items"]
    assert len(everything) == 13

    def expected(items):
        return {
            "total": len(items),
            "known_label": sum(bool(i["true_label"]) for i in items),
            "disagreements": sum(i["disagreement"] for i in items),
            "pending_qsvc": sum(
                any(
                    r["model_type"] == "qsvc" and r["state"] in ("pendiente", "en_proceso")
                    for r in i["results"]
                )
                for i in items
            ),
        }

    assert auditor.get("/api/history/summary").json() == expected(everything)
    # 12 test flows (no verdicts since 0008: the manual row has no known label)
    assert expected(everything)["known_label"] == 12 and expected(everything)["pending_qsvc"] == 1

    only = auditor.get("/api/history", params={"disagreement": "true", "page_size": 100}).json()
    assert [i["request_id"] for i in only["items"]] == [
        i["request_id"] for i in everything if i["disagreement"]
    ]
    assert 0 < only["total"] < 13  # the synthetic flows include both cases
    assert all(i["disagreement"] for i in only["items"])
    agree = auditor.get("/api/history", params={"disagreement": "false", "page_size": 100}).json()
    assert agree["total"] + only["total"] == 13
    assert not any(i["disagreement"] for i in agree["items"])

    for params in ({"origin": "prueba"}, {"disagreement": "true"}, {"origin": "manual"}):
        items = auditor.get("/api/history", params={**params, "page_size": 100}).json()["items"]
        assert auditor.get("/api/history/summary", params=params).json() == expected(items)
    assert (
        auditor.get("/api/history/export.csv", params={"disagreement": "true"}).status_code == 200
    )


def test_history_requires_permission(registry, db):
    admin = logged_in(db, "synthetic-admin")
    created = admin.post("/api/profiles", json={"name": "Solo panel", "permissions": ["ver_panel"]})
    assert created.status_code == 201
    make_user(db, "synthetic-panel", "Solo panel")
    c = new_client()
    login(c, "synthetic-panel")
    assert c.get("/api/history").status_code == 403
