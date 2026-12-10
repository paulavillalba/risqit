"""Item 12: alert retention (migration 0014) on SYNTHETIC alerts."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.db.enums import AlertState, EventType, SettingKey, TrafficClass
from app.db.models import Alert, AuditEvent, ClassificationRequest, Setting, Verdict
from app.services import retention
from tests.conftest import logged_in, make_user
from tests.test_ids import QSVC, RF, XGB, _sensor_request

DOS = TrafficClass.DOS


def _closed_alert(db, user_id, source, closed_days_ago):
    req, alert = _sensor_request(db, user_id, {RF: DOS, XGB: DOS, QSVC: DOS}, source=source)
    alert.state, alert.assignee_id = AlertState.CLOSED, user_id
    alert.closed_at = datetime.now(UTC) - timedelta(days=closed_days_ago)
    db.add(Verdict(alert_id=alert.id, user_id=user_id, true_class=DOS, comment="Sintético"))
    db.commit()
    return alert.id, req.id


def _set(db, key, value):
    db.execute(select(Setting).where(Setting.key == key)).scalar_one().value = value
    db.commit()


def test_anonymize_only_closed_alerts_past_retention_once(registry, db):
    user = make_user(db, "synthetic-owner")
    old, old_req = _closed_alert(db, user.id, "198.51.100.20", 400)
    recent, _ = _closed_alert(db, user.id, "198.51.100.21", 10)
    _, open_alert = _sensor_request(db, user.id, {RF: DOS, XGB: DOS, QSVC: DOS}, "198.51.100.22")
    db.commit()

    detail = retention.apply(db)
    assert detail == {"accion": "anonimizar", "dias": 365, "alertas": 1, "flujos": 1}
    db.expire_all()
    a = db.get(Alert, old)
    assert str(a.source_ip) == "0.0.0.0" and a.assignee_id is None and a.anonymized_at
    assert a.verdict.true_class == DOS and a.verdict.comment is None  # the class stays
    r = db.get(ClassificationRequest, old_req)
    assert str(r.source_ip) == "0.0.0.0" and r.features is not None
    assert str(db.get(Alert, recent).source_ip) == "198.51.100.21"
    assert str(db.get(Alert, open_alert.id).source_ip) == "198.51.100.22"
    assert retention.apply(db) is None  # already anonymized
    events = db.execute(
        select(func.count()).where(AuditEvent.event_type == EventType.ALERT_RETENTION)
    ).scalar_one()
    assert events == 1


def test_delete_and_disabled(registry, db):
    user = make_user(db, "synthetic-owner")
    old, old_req = _closed_alert(db, user.id, "198.51.100.30", 40)
    _set(db, SettingKey.ALERT_RETENTION_DAYS, 0)
    assert retention.apply(db) is None  # 0 = keep forever
    _set(db, SettingKey.ALERT_RETENTION_DAYS, 30)
    _set(db, SettingKey.ALERT_RETENTION_ACTION, "eliminar")
    assert retention.apply(db)["alertas"] == 1
    db.expire_all()
    assert db.get(Alert, old) is None and db.get(ClassificationRequest, old_req) is None
    assert db.execute(select(func.count(Verdict.id))).scalar_one() == 0


def test_settings_are_validated(registry, db):
    admin = logged_in(db, "synthetic-admin")
    url = "/api/config/settings"
    ok = admin.put(url, json={"key": "alerta_retencion_accion", "value": "eliminar"})
    assert ok.status_code == 200
    assert admin.put(url, json={"key": "alerta_retencion_accion", "value": "x"}).status_code == 422
    assert admin.put(url, json={"key": "alerta_retencion_dias", "value": 90}).status_code == 200
    assert admin.put(url, json={"key": "alerta_retencion_dias", "value": -1}).status_code == 422
