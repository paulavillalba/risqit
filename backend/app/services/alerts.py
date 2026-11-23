"""Alerts on network-traffic classifications and the analyst's verdict (feedback).

An alert exists for a request as soon as one completed classification predicts an attack (any
class other than Benigno). Severity is never stored: it is computed from the completed
classifications (all predict attack → alta; a strict majority → media; otherwise baja), so it
updates by itself when the QSVC result arrives later.
"""

from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import Integer, case, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.enums import (
    CLOSED_ALERT_STATES,
    AlertState,
    EventType,
    FeedbackOrigin,
    JobState,
    Severity,
    Task,
    TrafficClass,
)
from app.db.models import Alert, Classification, ClassificationRequest, Feedback
from app.services import audit

BENIGN = TrafficClass.BENIGN
TRANSITIONS = {
    AlertState.NEW: {AlertState.IN_REVIEW, *CLOSED_ALERT_STATES},
    AlertState.IN_REVIEW: {AlertState.NEW, *CLOSED_ALERT_STATES},
    AlertState.CONFIRMED: {AlertState.IN_REVIEW},  # reopen
    AlertState.FALSE_POSITIVE: {AlertState.IN_REVIEW},
}


class AlertRuleError(ValueError):
    pass


def ensure_alert(db: Session, request_id: int) -> None:
    """Create the request's alert if a completed classification predicts an attack (idempotent;
    runs inside the caller's transaction)."""
    attack = exists(
        select(Classification.id).where(
            Classification.request_id == request_id,
            Classification.state == JobState.DONE,
            Classification.predicted_class != BENIGN,
        )
    )
    if db.execute(select(attack)).scalar():
        db.execute(
            insert(Alert)
            .values(request_id=request_id)
            .on_conflict_do_nothing(index_elements=[Alert.__table__.c.idSolicitud])
        )


def severity_expr():
    """SQL expression (correlated on Alert.request_id) giving 'alta' | 'media' | 'baja'."""
    done = (Classification.request_id == Alert.request_id) & (Classification.state == JobState.DONE)
    completed = select(func.count()).where(done).correlate(Alert).scalar_subquery()
    attacks = (
        select(func.count())
        .where(done, Classification.predicted_class != BENIGN)
        .correlate(Alert)
        .scalar_subquery()
    )
    return case(
        (attacks == completed, Severity.HIGH.value),
        (attacks * 2 > completed, Severity.MEDIUM.value),
        else_=Severity.LOW.value,
    )


def severity_of(completed_attacks: int, completed: int) -> Severity:
    if completed_attacks == completed:
        return Severity.HIGH
    if completed_attacks * 2 > completed:
        return Severity.MEDIUM
    return Severity.LOW


def valid_classes(task: Task) -> set[TrafficClass]:
    if task == Task.BINARY:
        return {TrafficClass.BENIGN, TrafficClass.ATTACK}
    return {c for c in TrafficClass if c != TrafficClass.ATTACK}


def record_feedback(
    db: Session,
    request: ClassificationRequest,
    true_class: TrafficClass,
    origin: FeedbackOrigin,
    *,
    actor: int,
    http: Request | None,
) -> Feedback:
    if true_class not in valid_classes(request.task):
        raise AlertRuleError(
            f"La clase {true_class.value} no corresponde a la tarea {request.task.value}."
        )
    row = db.execute(select(Feedback).where(Feedback.request_id == request.id)).scalar_one_or_none()
    before = None
    if row is None:
        row = Feedback(request_id=request.id, user_id=actor, true_class=true_class, origin=origin)
        db.add(row)
    else:
        before = {
            "clase": row.true_class.value,
            "origen": row.origin.value,
            "idUsuario": row.user_id,
        }
        row.true_class, row.origin, row.user_id = true_class, origin, actor
        row.recorded_at = datetime.now(UTC)
    audit.record(
        db,
        EventType.FEEDBACK,
        user_id=actor,
        request=http,
        detail={
            "idSolicitud": request.id,
            "antes": before,
            "despues": {"clase": true_class.value, "origen": origin.value},
        },
    )
    return row


def change_state(
    db: Session,
    alert: Alert,
    new: AlertState,
    verdict: TrafficClass | None,
    *,
    actor: int,
    http: Request | None,
) -> None:
    if new == alert.state:
        return
    if new not in TRANSITIONS[alert.state]:
        raise AlertRuleError(f"No se puede pasar de {alert.state.value} a {new.value}.")
    request = db.get(ClassificationRequest, alert.request_id)
    if new == AlertState.FALSE_POSITIVE:
        if verdict not in (None, BENIGN):
            raise AlertRuleError("Un falso positivo implica que la clase real es Benigno.")
        verdict = BENIGN
    if new == AlertState.CONFIRMED:
        if verdict is None or verdict == BENIGN:
            raise AlertRuleError("Para confirmar la alerta indicá la clase de ataque real.")
    before = alert.state
    alert.state = new
    alert.closed_at = datetime.now(UTC) if new in CLOSED_ALERT_STATES else None
    audit.record(
        db,
        EventType.ALERT_STATE_CHANGED,
        user_id=actor,
        request=http,
        detail={
            "idAlerta": alert.id,
            "antes": before.value,
            "despues": new.value,
            "veredicto": verdict.value if verdict else None,
        },
    )
    if new in CLOSED_ALERT_STATES:
        record_feedback(db, request, verdict, FeedbackOrigin.ALERT, actor=actor, http=http)


def comment_count_expr():
    from app.db.models import AlertComment

    return (
        select(func.count(AlertComment.id))
        .where(AlertComment.alert_id == Alert.id)
        .correlate(Alert)
        .scalar_subquery()
        .cast(Integer)
    )
