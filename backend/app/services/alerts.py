"""Detection and alerts (contract 5.0.0): severity, grouping and the analyst's triage.

Every flow of the simulated stream is classified by the three active multiclass models (RF,
XGBoost, QSVC). A model says "attack" when its predicted class is not Benigno. Severity of a
flow (only from the models' answers, never from the dataset label):

- 3 of 3 attack, same family -> crítica
- 3 of 3 attack, different families -> alta
- 2 of 3 attack -> media
- 1 of 3 attack -> baja

The alert is born with the RF and XGBoost answers (the QSVC shown as pending) and its severity
is recalculated when the QSVC answers. If neither RF nor XGBoost says attack, the alert is born
only if the QSVC does (baja).

Grouping (alert fatigue): a flow joins an open alert (nueva or en revisión) with the same
simulated source and the same majority family whose last flow is within the grouping window;
the alert counts its occurrences and keeps the highest severity of its flows. The family is
fixed when the alert is born (majority of the attack answers; a tie goes to the model listed
first: RF, XGBoost, QSVC).

Triage: nueva -> en revisión -> confirmada | falso positivo -> cerrada (an analyst can send an
alert in review back to nueva, and reopen a confirmed or false-positive one). The verdict is the
real class (Benigno or a family) and a comment: Benigno means falso positivo, a family means
confirmada. Every flow of the alert becomes a labeled example (table `veredicto`).
"""

from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import (
    OPEN_ALERT_STATES,
    SEVERITY_RANK,
    AlertState,
    EventType,
    JobState,
    ModelType,
    SettingKey,
    Severity,
    TrafficClass,
)
from app.db.models import (
    Alert,
    AlertFlow,
    Classification,
    ClassificationRequest,
    Model,
    Setting,
    User,
    Verdict,
)
from app.services import audit

BENIGN = TrafficClass.BENIGN
FAMILIES = tuple(c for c in TrafficClass if c not in (TrafficClass.BENIGN, TrafficClass.ATTACK))
VERDICT_CLASSES = (BENIGN, *FAMILIES)
MODEL_ORDER = (ModelType.RF, ModelType.XGB, ModelType.QSVC)
N_MODELS = len(MODEL_ORDER)
DEFAULT_GROUPING_MINUTES = 5

TRANSITIONS: dict[AlertState, set[AlertState]] = {
    AlertState.NEW: {AlertState.IN_REVIEW},
    AlertState.IN_REVIEW: {AlertState.NEW, AlertState.CONFIRMED, AlertState.FALSE_POSITIVE},
    AlertState.CONFIRMED: {AlertState.CLOSED, AlertState.IN_REVIEW},
    AlertState.FALSE_POSITIVE: {AlertState.CLOSED, AlertState.IN_REVIEW},
    AlertState.CLOSED: set(),
}


class AlertRuleError(ValueError):
    """Message in Spanish, shown as is (422)."""


class AlertConflictError(ValueError):
    """Message in Spanish, shown as is (409)."""


def now() -> datetime:
    return datetime.now(UTC)


def setting(db: Session, key: SettingKey, default):
    value = db.execute(select(Setting.value).where(Setting.key == key)).scalar_one_or_none()
    return default if value is None else value


# --- severity -----------------------------------------------------------------------------


def answers_of(db: Session, request_id: int) -> tuple[dict[ModelType, TrafficClass], bool]:
    """Completed answers by model type, and whether the QSVC is still pending."""
    rows = db.execute(
        select(Model.model_type, Classification.state, Classification.predicted_class)
        .join(Model, Model.id == Classification.model_id)
        .where(Classification.request_id == request_id)
    ).all()
    answers = {t: c for t, state, c in rows if state == JobState.DONE and c is not None}
    pending = any(
        t == ModelType.QSVC and state in (JobState.PENDING, JobState.RUNNING)
        for t, state, _ in rows
    )
    return answers, pending


def attack_answers(answers: dict[ModelType, TrafficClass]) -> list[tuple[ModelType, TrafficClass]]:
    return [(t, answers[t]) for t in MODEL_ORDER if t in answers and answers[t] != BENIGN]


def severity_of(answers: dict[ModelType, TrafficClass]) -> Severity | None:
    """Severity from the answers so far (None: no model says attack)."""
    attacks = attack_answers(answers)
    if not attacks:
        return None
    if len(attacks) >= N_MODELS:
        families = {c for _, c in attacks}
        return Severity.CRITICAL if len(families) == 1 else Severity.HIGH
    if len(attacks) == 2:
        return Severity.MEDIUM
    return Severity.LOW


def majority_family(answers: dict[ModelType, TrafficClass]) -> TrafficClass | None:
    attacks = attack_answers(answers)
    if not attacks:
        return None
    counts = Counter(c for _, c in attacks)
    best = max(counts.values())
    # Ties: the family of the model listed first (RF, XGBoost, QSVC).
    return next(c for _, c in attacks if counts[c] == best)


def max_severity(values: Iterable[Severity]) -> Severity:
    return max(values, key=lambda s: SEVERITY_RANK[s])


# --- detection ------------------------------------------------------------------------------


def on_flow_classified(db: Session, request: ClassificationRequest) -> Alert | None:
    """Create, extend or update the alert of a stream flow after a model answered (inside the
    caller's transaction; the caller commits). Idempotent."""
    answers, _ = answers_of(db, request.id)
    severity = severity_of(answers)
    link = db.execute(
        select(AlertFlow).where(AlertFlow.request_id == request.id)
    ).scalar_one_or_none()
    if link is not None:
        if severity is not None and link.severity != severity:
            link.severity = severity
            alert = db.execute(
                select(Alert).where(Alert.id == link.alert_id).with_for_update()
            ).scalar_one()
            db.flush()
            alert.severity = max_severity(
                db.execute(
                    select(AlertFlow.severity).where(AlertFlow.alert_id == alert.id)
                ).scalars()
            )
            return alert
        return None
    if severity is None:
        return None
    family = majority_family(answers)
    window = timedelta(
        minutes=float(setting(db, SettingKey.ALERT_GROUPING_MINUTES, DEFAULT_GROUPING_MINUTES))
    )
    t = now()
    alert = None
    if window.total_seconds() > 0:
        alert = db.execute(
            select(Alert)
            .where(
                Alert.source_ip == request.source_ip,
                Alert.family == family,
                Alert.state.in_(OPEN_ALERT_STATES),
                Alert.last_seen_at >= t - window,
            )
            .order_by(Alert.last_seen_at.desc())
            .limit(1)
            .with_for_update()
        ).scalar_one_or_none()
    if alert is None:
        alert = Alert(
            request_id=request.id,
            source_ip=request.source_ip,
            family=family,
            severity=severity,
            created_at=t,
            last_seen_at=t,
        )
        db.add(alert)
        db.flush()
    else:
        alert.occurrences += 1
        alert.last_seen_at = t
        alert.severity = max_severity((alert.severity, severity))
    db.add(AlertFlow(alert_id=alert.id, request_id=request.id, severity=severity, added_at=t))
    return alert


# --- triage ---------------------------------------------------------------------------------


def _record(db, event, actor, http, alert, **detail) -> None:
    audit.record(db, event, user_id=actor, request=http, detail={"idAlerta": alert.id, **detail})


def change_state(
    db: Session,
    alert: Alert,
    new: AlertState,
    *,
    actor: User,
    http: Request | None,
    comment: str | None = None,
) -> None:
    if new in (AlertState.CONFIRMED, AlertState.FALSE_POSITIVE):
        raise AlertRuleError("Para confirmar o descartar la alerta registrá el veredicto.")
    if new == alert.state:
        return
    if new not in TRANSITIONS[alert.state]:
        raise AlertConflictError(f"No se puede pasar de «{alert.state.value}» a «{new.value}».")
    before = alert.state
    alert.state = new
    alert.closed_at = now() if new == AlertState.CLOSED else None
    if new == AlertState.IN_REVIEW and alert.assignee_id is None:
        alert.assignee_id = actor.id  # taking an alert assigns it
    _record(
        db,
        EventType.ALERT_STATE_CHANGED,
        actor.id,
        http,
        alert,
        antes=before.value,
        despues=new.value,
        comentario=comment,
    )


def assign(
    db: Session, alert: Alert, assignee: User | None, *, actor: User, http: Request | None
) -> None:
    if alert.state == AlertState.CLOSED:
        raise AlertConflictError("La alerta está cerrada.")
    before = alert.assignee_id
    if before == (assignee.id if assignee else None):
        return
    alert.assignee_id = assignee.id if assignee else None
    _record(
        db,
        EventType.ALERT_ASSIGNED,
        actor.id,
        http,
        alert,
        antes=before,
        despues=alert.assignee_id,
        nombreUsuario=assignee.username if assignee else None,
    )


def record_verdict(
    db: Session,
    alert: Alert,
    true_class: TrafficClass,
    comment: str | None,
    *,
    actor: User,
    http: Request | None,
) -> Verdict:
    """The analyst's real class: Benigno -> falso positivo, a family -> confirmada."""
    if true_class not in VERDICT_CLASSES:
        raise AlertRuleError("La clase real es Benigno o una de las familias de ataque.")
    if alert.state != AlertState.IN_REVIEW:
        raise AlertConflictError("El veredicto se registra con la alerta en revisión.")
    comment = (comment or "").strip() or None
    new = AlertState.FALSE_POSITIVE if true_class == BENIGN else AlertState.CONFIRMED
    before = None
    verdict = alert.verdict
    if verdict is None:
        verdict = Verdict(user_id=actor.id, true_class=true_class, comment=comment)
        alert.verdict = verdict
    else:
        before = {"clase": verdict.true_class.value, "idUsuario": verdict.user_id}
        verdict.user_id, verdict.true_class, verdict.comment = actor.id, true_class, comment
        verdict.recorded_at = now()
    state_before = alert.state
    alert.state = new
    if alert.assignee_id is None:
        alert.assignee_id = actor.id
    _record(
        db,
        EventType.FEEDBACK,
        actor.id,
        http,
        alert,
        antes=before,
        despues={"clase": true_class.value},
        comentario=comment,
        flujos=alert.occurrences,
    )
    _record(
        db,
        EventType.ALERT_STATE_CHANGED,
        actor.id,
        http,
        alert,
        antes=state_before.value,
        despues=new.value,
        comentario=None,
    )
    return verdict
