"""Contract 2.4.0: reports in CSV (Spanish Excel) and PDF, every export audited, and the common
test set's attributes (read-only, verified against the manifests). All data are synthetic."""

import io
import json
import shutil

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import select

from app.db.enums import EventType
from app.db.models import AuditEvent
from app.lab.analysis import _to_float
from app.registry.store import STORE
from app.registry.testset import TESTSET, TestSetUnavailableError, frame_fingerprint
from app.services import pdf
from app.services.export import Report, fmt_number
from tests.artifacts import FEATURES, synthetic_test_set
from tests.conftest import logged_in, point_registry
from tests.test_alerts_feedback import QSVC, RF, XGB, A, make_request

PDF_EXPORTS = [
    "/api/history/export.pdf",
    "/api/alerts/export.pdf",
    "/api/feedback/export.pdf",
    "/api/metrics/summary/export.pdf?task=binaria&size=4000&prop=0.2",
]
CSV_EXPORTS = [
    "/api/history/export.csv",
    "/api/alerts/export.csv",
    "/api/feedback/export.csv",
    "/api/metrics/summary/export.csv?task=binaria&size=4000&prop=0.2",
]


def _exports(db) -> list[AuditEvent]:
    db.expire_all()
    return list(
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.EXPORT))
        .scalars()
        .all()
    )


def test_every_export_in_both_formats_is_audited(registry, db):
    admin = logged_in(db, "synthetic-admin")
    make_request(db, admin.get("/api/auth/me").json()["id"], {RF: A, XGB: A, QSVC: A})
    for path in CSV_EXPORTS:
        r = admin.get(path)
        assert r.status_code == 200, path
        assert r.headers["content-type"].startswith("text/csv")
        assert r.content.startswith(b"\xef\xbb\xbf") and b";" in r.content.splitlines()[0]
    for path in PDF_EXPORTS:
        r = admin.get(path)
        assert r.status_code == 200, path
        assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
        assert ".pdf" in r.headers["content-disposition"]
    events = _exports(db)
    assert [e.detail["formato"] for e in events] == ["csv"] * 4 + ["pdf"] * 4
    assert {e.detail["reporte"] for e in events} == {
        "historial",
        "alertas",
        "retroalimentacion",
        "panel-binary_n4000_p20",
    }


def test_dashboard_summary_csv_is_readable(registry, db):
    viewer = logged_in(db, "synthetic-analyst", "Analista")
    r = viewer.get("/api/metrics/summary/export.csv?task=binaria&size=4000&prop=0.2")
    frame = pd.read_csv(io.StringIO(r.text.lstrip("﻿")), sep=";", decimal=",")
    assert list(frame["Modelo"]) == [
        "Random Forest",
        "XGBoost",
        "QSVC (simulado)",
        "SVM clásico (control)",
    ]
    assert frame["Rol"].tolist()[-1] == "Control"
    assert frame["F1 macro (prueba)"].between(0, 1).all()
    summary = viewer.get("/api/metrics/summary?task=binaria&size=4000&prop=0.2").json()
    assert frame["F1 macro (prueba)"].iloc[0] == pytest.approx(
        summary["rows"][0]["test"]["f1"]["value"], abs=1e-4
    )
    assert (
        viewer.get("/api/metrics/summary/export.csv?task=binaria&size=1&prop=0.2").status_code
        == 404
    )


@pytest.mark.parametrize(
    "value,places,text",
    [
        (0.98765, None, "0,98765"),
        (1234567.5, None, "1234567,5"),
        (-0.5, 2, "-0,50"),
        (7, None, "7"),
    ],
)
def test_numbers_use_a_decimal_comma_without_thousands_separators(value, places, text):
    assert fmt_number(value, places) == text


def test_pdf_has_the_header_on_every_page_and_page_x_of_y(monkeypatch):
    footers: list[str] = []
    original = pdf._NumberedCanvas.drawRightString

    def spy(self, x, y, text, *args, **kwargs):
        footers.append(text)
        return original(self, x, y, text, *args, **kwargs)

    monkeypatch.setattr(pdf._NumberedCanvas, "drawRightString", spy)
    repeated: list[int] = []
    original_table = pdf.Table.__init__

    def table_spy(self, data, *args, **kwargs):
        repeated.append(kwargs.get("repeatRows", 0))
        return original_table(self, data, *args, **kwargs)

    monkeypatch.setattr(pdf.Table, "__init__", table_spy)
    report = Report(
        name="sintetico",
        title="Reporte sintético",
        columns=[f"Columna {i}" for i in range(9)],
        rows=[[i, *(["texto sintético"] * 8)] for i in range(300)],
        filters=[("Filtro", "valor")],
    )
    from datetime import UTC, datetime

    content = pdf.render(
        report, generated_by="Sintético (synthetic)", generated_at=datetime.now(UTC)
    )
    assert content.startswith(b"%PDF")
    pages = len(footers)
    assert pages > 1 and footers == [f"Página {i} de {pages}" for i in range(1, pages + 1)]
    assert repeated and set(repeated) == {1}  # the header row repeats on every page (split)
    assert b"/MediaBox [ 0 0 841.8898 595.2756 ]" in content  # 9 columns: landscape A4


def test_lab_numbers_accept_a_decimal_comma():
    values, bad = _to_float(["0,25", "-1,5e-3", "2.5", ""])
    assert bad is None and values[:3].tolist() == [0.25, -0.0015, 2.5] and np.isnan(values[3])
    assert _to_float(["1,2,3"])[1] == "1,2,3"


# --- common test set ---------------------------------------------------------------------


def test_fingerprint_is_the_experiments():
    from risqit_exp.fingerprint import frame_fingerprint as experiment_fingerprint

    ids, x, _, family = synthetic_test_set("binary")
    frame = pd.DataFrame({"flow_id": ids, "family": family})
    for i, name in enumerate(FEATURES):
        frame[name] = x[:, i].astype("float32")
    assert frame_fingerprint(frame) == experiment_fingerprint(frame)


def test_flow_detail_shows_the_verified_attributes(registry, db):
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    r = analyst.get("/api/test-flows/3", params={"task": "binaria"})
    assert r.status_code == 200
    body = r.json()
    _, x, y, _ = synthetic_test_set("binary")
    assert body["true_label"] == y[2] and body["attributes_unavailable"] is None
    assert [a["name"] for a in body["attributes"]] == FEATURES
    assert [a["value"] for a in body["attributes"]] == pytest.approx(
        x[2].astype("float32").tolist(), rel=1e-6
    )
    assert analyst.get("/api/test-flows/99999", params={"task": "binaria"}).status_code == 404
    attrs = analyst.get("/api/classify/attributes", params={"task": "multiclase"}).json()
    assert attrs["features"] == FEATURES
    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    assert auditor.get("/api/test-flows/3", params={"task": "binaria"}).status_code == 403


@pytest.mark.parametrize("tamper", ["schema", "test", "missing"])
def test_a_test_set_that_does_not_match_the_manifests_is_not_shown(
    tamper, db_url, db, artifact_dirs, monkeypatch
):
    artifacts, results = artifact_dirs
    folder = artifacts.parent / "testset"
    if tamper == "schema":
        schema = json.loads((folder / "schema.json").read_text())
        schema["features"][0]["name"] = "otro_nombre"
        (folder / "schema.json").write_text(json.dumps(schema))
    elif tamper == "test":
        frame = pd.read_parquet(folder / "test.parquet")
        frame.loc[0, FEATURES[0]] = np.float32(123.0)
        frame.to_parquet(folder / "test.parquet", index=False)
    else:
        shutil.rmtree(folder)
    point_registry(monkeypatch, artifacts, results)
    from app.main import start_registry

    start_registry()
    with pytest.raises(TestSetUnavailableError):
        TESTSET.get(STORE)
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    body = analyst.get("/api/test-flows/1", params={"task": "binaria"}).json()
    assert body["attributes"] is None and body["attributes_unavailable"]
    # Classification itself is never blocked by the attributes.
    r = analyst.post("/api/classify/test-flow", json={"flow_id": 1, "task": "binaria"})
    assert r.status_code == 201


def test_shared_formatter_shows_argentina_time_regardless_of_server_zone(monkeypatch):
    """27/11: dates are stored in UTC and always shown in Argentina time (UTC−03:00)."""
    import time
    from datetime import UTC, datetime

    from app.timefmt import fmt_datetime

    monkeypatch.setenv("TZ", "Asia/Tokyo")
    if hasattr(time, "tzset"):
        time.tzset()
    assert fmt_datetime(datetime(2026, 11, 27, 15, 0, 5, tzinfo=UTC)) == "27/11/2026 12:00:05"
    assert fmt_datetime(datetime(2026, 11, 27, 2, 30)) == "26/11/2026 23:30:00"  # naive = UTC


def test_total_training_time_adds_search_final_fit_and_final_kernel():
    """27/11: «Entrenamiento (total)» = CV search + final fit (+ QSVC final kernel). Synthetic."""
    from app.api.lab import _final_fit_s
    from app.api.metrics import Times, total_train_s
    from app.api.schemas import MetricValue

    times = Times(
        cv_search_s=MetricValue(value=10.0),
        train_s=MetricValue(value=0.5),
        train_kernel_s=MetricValue(value=2.0),
    )
    assert total_train_s(times) == 12.5
    assert total_train_s(Times(cv_search_s=MetricValue(value=10.0))) is None
    assert _final_fit_s({"train_s": 0.5, "train_kernel_s": None}) == 0.5
    assert _final_fit_s({"train_s": 0.5, "train_kernel_s": 2.0}) == 2.5
