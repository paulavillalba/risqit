"""Alert retention (item 12, migration 0014): run by the worker once a day.

A CLOSED alert whose closing is older than `alerta_retencion_dias` (0 = never) is either:

- **anonimizar** (default): the simulated IPs of the alert and of its flows become 0.0.0.0, the
  assignee and the verdict's comment are removed; the verdict's class, the models' answers and
  the flows' attributes stay (they hold no personal data and keep feeding the retraining and
  the live evaluation). `fechaAnonimizacionAlerta` records it, so it runs once per alert;
- **eliminar**: the alert's flows (sensor requests) are deleted, and with them, by cascade, the
  alert, its flow list, its verdict and the models' answers.

Open alerts are never touched. Each run that changed something is audited (`retencion_alertas`)
with the counts only; the audit log keeps its own history.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.enums import AlertState, EventType, SettingKey
from app.db.models import Alert, AlertFlow, ClassificationRequest, Verdict
from app.services import audit
from app.services.alerts import setting

ACTIONS = ("anonimizar", "eliminar")
ANONYMOUS_IP = "0.0.0.0"


def apply(db: Session, now: datetime | None = None) -> dict | None:
    days = int(setting(db, SettingKey.ALERT_RETENTION_DAYS, 365))
    action = str(setting(db, SettingKey.ALERT_RETENTION_ACTION, "anonimizar"))
    if days <= 0 or action not in ACTIONS:
        return None
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    due = select(Alert.id).where(Alert.state == AlertState.CLOSED, Alert.closed_at < cutoff)
    if action == "anonimizar":
        due = due.where(Alert.anonymized_at.is_(None))
    alert_ids = list(db.execute(due).scalars())
    if not alert_ids:
        return None
    request_ids = set(
        db.execute(select(AlertFlow.request_id).where(AlertFlow.alert_id.in_(alert_ids))).scalars()
    ) | set(db.execute(select(Alert.request_id).where(Alert.id.in_(alert_ids))).scalars())
    if action == "anonimizar":
        db.execute(
            update(Alert)
            .where(Alert.id.in_(alert_ids))
            .values(source_ip=ANONYMOUS_IP, assignee_id=None, anonymized_at=datetime.now(UTC))
        )
        db.execute(
            update(ClassificationRequest)
            .where(ClassificationRequest.id.in_(request_ids))
            .values(source_ip=ANONYMOUS_IP, destination_ip=ANONYMOUS_IP)
        )
        db.execute(update(Verdict).where(Verdict.alert_id.in_(alert_ids)).values(comment=None))
    else:
        # The alert, its flow list and its verdict go by cascade with the requests.
        db.execute(delete(ClassificationRequest).where(ClassificationRequest.id.in_(request_ids)))
    detail = {
        "accion": action,
        "dias": days,
        "alertas": len(alert_ids),
        "flujos": len(request_ids),
    }
    audit.record(db, EventType.ALERT_RETENTION, user_id=None, detail=detail)
    db.commit()
    return detail
