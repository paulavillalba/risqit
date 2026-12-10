"""Alert digests by email (contract 5.0.0), sent by the quantum worker every 30 s.

- Recipients: active users with "gestionar alertas" (administrators and analysts) who turned
  notifications on in "Mi cuenta" and have an email.
- What is notified: alerts not yet notified whose severity is at least the configured minimum
  (default alta), born in the last 24 h (an alert that reaches the minimum later, when the QSVC
  answers, is included then).
- Digest window (default 5 min): at most one email per window, with every pending alert in it.
- Hard cap: at most `notificacion_correos_maximos_hora` digests per hour (default 12); alerts
  wait for the next allowed digest.
- Content: severity, family, occurrences, time and a link to the alert. No secrets and no flow
  data (no attributes, no IPs).

Each digest is one row of `notificacion`, and each email an `envio_correo` / `fallo_envio_correo`
event. A failed email never blocks the worker.
"""

import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.enums import SEVERITY_RANK, EventType, Permission, SettingKey, Severity
from app.db.models import Alert, Notification, PermissionRow, ProfilePermission, User
from app.services import audit, mail
from app.services.alerts import setting
from app.services.recovery import _esc, _layout

log = logging.getLogger("risqit.notifications")
TZ = ZoneInfo("America/Argentina/Buenos_Aires")
MAX_LISTED = 50  # alerts listed in one email; the rest are counted
LOOKBACK = timedelta(hours=24)
SEVERITY_LABEL = {
    Severity.CRITICAL: "Crítica",
    Severity.HIGH: "Alta",
    Severity.MEDIUM: "Media",
    Severity.LOW: "Baja",
}


def now() -> datetime:
    return datetime.now(UTC)


def recipients(db: Session) -> list[User]:
    can_manage = (
        select(ProfilePermission.profile_id)
        .join(PermissionRow, PermissionRow.id == ProfilePermission.permission_id)
        .where(PermissionRow.code == Permission.MANAGE_ALERTS.value)
    )
    return list(
        db.execute(
            select(User)
            .where(
                User.active,
                User.notifications,
                User.email.is_not(None),
                User.profile_id.in_(can_manage),
            )
            .order_by(User.id)
        )
        .scalars()
        .unique()
    )


def pending(db: Session, min_severity: Severity) -> list[Alert]:
    allowed = [s for s in Severity if SEVERITY_RANK[s] >= SEVERITY_RANK[min_severity]]
    return list(
        db.execute(
            select(Alert)
            .where(
                Alert.notified_at.is_(None),
                Alert.severity.in_(allowed),
                Alert.created_at >= now() - LOOKBACK,
            )
            .order_by(Alert.created_at)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .unique()
    )


def digest_email(alerts: list[Alert], origin: str) -> tuple[str, str, str]:
    order = sorted(alerts, key=lambda a: (-SEVERITY_RANK[a.severity], a.created_at))
    top = SEVERITY_LABEL[order[0].severity]
    plural = "s" if len(alerts) != 1 else ""
    subject = f"RisQit: {len(alerts)} alerta{plural} nueva{plural} (severidad máxima: {top})"
    listed = order[:MAX_LISTED]
    lines, rows = [], []
    for a in listed:
        when = a.created_at.astimezone(TZ).strftime("%d/%m/%Y %H:%M:%S")
        link = f"{origin}/alertas/{a.id}"
        sev, fam = SEVERITY_LABEL[a.severity], a.family.value
        lines.append(
            f"- #{a.id} · {sev} · {fam} · {a.occurrences} ocurrencia(s) · {when}\n  {link}"
        )
        rows.append(
            f'<tr><td style="padding:4px 8px"><a href="{_esc(link)}">#{a.id}</a></td>'
            f'<td style="padding:4px 8px"><strong>{_esc(sev)}</strong></td>'
            f'<td style="padding:4px 8px">{_esc(fam)}</td>'
            f'<td style="padding:4px 8px;text-align:right">{a.occurrences}</td>'
            f'<td style="padding:4px 8px">{_esc(when)}</td></tr>'
        )
    more = len(order) - len(listed)
    tail = f"\n... y {more} alerta(s) más en la consola.\n" if more else ""
    text = (
        "Alertas nuevas de RisQit (tráfico simulado):\n\n"
        + "\n".join(lines)
        + tail
        + f"\n\nAbrí la consola para revisarlas: {origin}/alertas\n\n"
        "Recibís este correo porque activaste las notificaciones en «Mi cuenta».\n"
    )
    html = _layout(
        '<p style="margin:0 0 12px">Alertas nuevas de RisQit (tráfico simulado):</p>'
        '<table role="presentation" cellspacing="0" cellpadding="0" style="font-size:14px">'
        '<tr style="color:#464c6e"><th align="left" style="padding:4px 8px">Alerta</th>'
        '<th align="left" style="padding:4px 8px">Severidad</th>'
        '<th align="left" style="padding:4px 8px">Familia</th>'
        '<th align="right" style="padding:4px 8px">Ocurrencias</th>'
        '<th align="left" style="padding:4px 8px">Hora</th></tr>'
        + "".join(rows)
        + "</table>"
        + (f'<p style="margin:12px 0 0">... y {more} alerta(s) más.</p>' if more else "")
        + f'<p style="margin:20px 0 0"><a href="{_esc(origin)}/alertas">Abrir la consola</a></p>'
        '<p style="margin:16px 0 0;color:#464c6e;font-size:13px">Recibís este correo porque '
        "activaste las notificaciones en «Mi cuenta».</p>"
    )
    return subject, text, html


def send_digest(db: Session, *, sender=None, at: datetime | None = None) -> int:
    """Send one digest if the window and the hourly cap allow it. Returns the alerts notified."""
    t = at or now()
    window = timedelta(minutes=float(setting(db, SettingKey.NOTIFY_WINDOW_MINUTES, 5)))
    cap = int(setting(db, SettingKey.NOTIFY_MAX_PER_HOUR, 12))
    min_severity = Severity(setting(db, SettingKey.NOTIFY_MIN_SEVERITY, Severity.HIGH.value))
    last = db.execute(select(func.max(Notification.sent_at))).scalar_one()
    if last is not None and t - last < window:
        return 0
    sent_last_hour = db.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.sent_at > t - timedelta(hours=1))
    ).scalar_one()
    if sent_last_hour >= cap:
        return 0
    alerts = pending(db, min_severity)
    if not alerts:
        db.rollback()
        return 0
    to = recipients(db)
    if not to:  # nobody to tell: the alerts are not held back for later
        for a in alerts:
            a.notified_at = t
        db.commit()
        return 0
    origin = get_settings().allowed_origins[0]
    subject, text, html = digest_email(alerts, origin)
    delivered = 0
    try:
        cfg = mail.config()
    except Exception as exc:
        cfg, error = None, mail.explain(exc)
    for user in to:
        try:
            if cfg is None:
                raise RuntimeError(error)
            msg = mail.build_message(cfg, user.email, subject, text, html)
            (sender or mail.deliver)(cfg, msg)
            delivered += 1
            event, detail_error = EventType.MAIL_SENT, None
        except Exception as exc:  # one recipient never blocks the others nor the worker
            log.warning("No se pudo enviar el resumen de alertas: %s", exc)
            event, detail_error = EventType.MAIL_FAILED, mail.explain(exc, cfg)
        audit.record(
            db,
            event,
            user_id=None,
            detail={
                "tipo": "resumen_alertas",
                "destino": mail.mask(user.email),
                "alertas": len(alerts),
                **({"error": detail_error} if detail_error else {}),
            },
        )
    for a in alerts:
        a.notified_at = t
    db.add(Notification(sent_at=t, alerts=len(alerts), recipients=len(to), sent=delivered))
    db.commit()
    return len(alerts)
