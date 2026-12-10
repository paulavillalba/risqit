"""Item 11: live prequential evaluation (sliding window) on SYNTHETIC sensor flows."""

from sklearn.metrics import f1_score

from app.db.enums import EventType, TrafficClass
from app.services import audit
from tests.conftest import logged_in, make_user
from tests.test_ids import QSVC, RF, XGB, _sensor_request

B, DOS, SCAN = TrafficClass.BENIGN, TrafficClass.DOS, TrafficClass.PORTSCAN


def test_prequential_window_metrics_and_activation_markers(registry, db):
    user = make_user(db, "synthetic-owner")
    truth = [B, B, DOS, DOS, B, SCAN, DOS, B]
    rf = [B, DOS, DOS, DOS, B, SCAN, B, B]
    for i, (t, p) in enumerate(zip(truth, rf, strict=True)):
        req, _ = _sensor_request(
            db, user.id, {RF: p, XGB: t, QSVC: B}, source=f"198.51.100.{i + 1}"
        )
        req.true_label = t  # the dataset label: used ONLY by the live evaluation
        db.commit()
    audit.record(
        db,
        EventType.ACTIVE_MODEL_CHANGED,
        user_id=user.id,
        detail={
            "tipo": "rf",
            "tarea": "multiclase",
            "antes": "a",
            "despues": "b",
            "reversion": True,
        },
    )
    audit.record(
        db,
        EventType.ACTIVE_MODEL_CHANGED,
        user_id=user.id,
        detail={"tipo": "rf", "tarea": "binaria", "antes": "a", "despues": "c"},
    )
    db.commit()

    auditor = logged_in(db, "synthetic-auditor", "Auditor")
    body = auditor.get("/api/live-evaluation", params={"window": 100}).json()
    assert body["window"] == 100 and body["flows"] == len(truth)
    series = {s["model_type"]: s["points"] for s in body["series"]}
    assert set(series) == {"rf", "xgb", "qsvc"}
    last = series["rf"][-1]
    labels = sorted({x.value for x in truth} | {x.value for x in rf})
    expected = f1_score(
        [x.value for x in truth], [x.value for x in rf], labels=labels, average="macro"
    )
    assert abs(last["f1_macro"] - expected) < 1e-9 and last["n"] == len(truth)
    assert last["accuracy"] == 6 / 8
    assert series["xgb"][-1]["f1_macro"] == 1.0  # XGBoost always right in this synthetic stream
    assert [m["version"] for m in body["markers"]] == ["b"]  # multiclass changes only
    assert body["markers"][0]["rollback"] is True

    # sliding window: the oldest flows leave it
    small = auditor.get("/api/live-evaluation", params={"window": 100}).json()
    assert small["series"][0]["points"][0]["n"] == 1
    assert auditor.get("/api/live-evaluation", params={"window": 50}).status_code == 422


def test_window_slides(registry, db):
    from app.services.live_eval import series

    user = make_user(db, "synthetic-owner")
    for i in range(3):
        req, _ = _sensor_request(
            db, user.id, {RF: DOS, XGB: DOS, QSVC: DOS}, source=f"203.0.113.{i}"
        )
        req.true_label = B if i == 0 else DOS
        db.commit()
    points = series(db, window=2)[RF]
    assert [p.n for p in points] == [1, 2, 2]
    assert [p.accuracy for p in points] == [0.0, 0.5, 1.0]  # the wrong first flow leaves the window
