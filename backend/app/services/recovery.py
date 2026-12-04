"""Password recovery by email (contract 2.4.0).

A request for a username or an email always gets the same generic answer. When it matches an
active user with an email, and the rate limits allow it, a recovery is issued: a one-time link
token (32 random bytes) and a 6-digit code, both valid for 30 minutes and for a single use. The
database keeps only the SHA-256 of the token and an HMAC-SHA256 of the code keyed with
SESSION_SECRET (so a leaked database does not allow testing the 10^6 codes offline). A new
request replaces the previous recovery. Five wrong codes invalidate it. A successful reset
applies the usual password policy, clears the lockout and revokes every session.

Rate limits are computed from the audit log (`solicitud_recuperacion` events), not stored: at
most 3 requests per account and 10 per IP address in 15 minutes.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.enums import EventType
from app.db.models import AuditEvent, User
from app.security import passwords
from app.services import audit, auth
from app.services.mail import OUTBOX, MailJob

VALIDITY = timedelta(minutes=30)
MAX_CODE_ATTEMPTS = 5
WINDOW = timedelta(minutes=15)
MAX_PER_ACCOUNT = 3
MAX_PER_IP = 10
GENERIC_REQUEST = (
    "Si el usuario o el correo corresponde a una cuenta activa con correo registrado, te "
    "enviamos un enlace y un código para restablecer la contraseña. Revisá tu bandeja de entrada "
    "(y la carpeta de spam). Vencen en 30 minutos."
)
INVALID = "El enlace o el código no es válido o ya venció. Pedí uno nuevo."


class RecoveryError(ValueError):
    pass


@dataclass(frozen=True)
class Issued:
    token: str
    code: str


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def code_hash(user_id: int, code: str) -> str:
    key = get_settings().session_secret.encode()
    return hmac.new(key, f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def find_user(db: Session, identifier: str, *, lock: bool = False) -> User | None:
    value = identifier.strip().lower()
    if not value:
        return None
    column = User.email if "@" in value else User.username
    stmt = select(User).where(column == value)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()


def _recent(db: Session, *conditions) -> int:
    since = auth.now() - WINDOW
    return db.execute(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.event_type == EventType.RECOVERY_REQUESTED,
            AuditEvent.occurred_at >= since,
            *conditions,
        )
    ).scalar_one()


def issue(db: Session, user: User) -> Issued:
    """New recovery for this user (replaces any previous one). The caller commits."""
    token = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    user.recovery_token_hash = token_hash(token)
    user.recovery_code_hash = code_hash(user.id, code)
    user.recovery_expires_at = auth.now() + VALIDITY
    user.recovery_attempts = 0
    return Issued(token, code)


def clear(user: User) -> None:
    user.recovery_token_hash = None
    user.recovery_code_hash = None
    user.recovery_expires_at = None
    user.recovery_attempts = 0


def request_recovery(
    db: Session, identifier: str, request: Request | None, *, by_admin: int | None = None
) -> MailJob | None:
    """Issue and send a recovery if allowed; always audited. Returns the mail job or None.

    `by_admin`: id of an administrator who sends it from Usuarios (no rate limit per IP)."""
    ip = audit.client_ip(request)
    user = find_user(db, identifier, lock=True)
    detail: dict = {"identificador": identifier.strip().lower()[:254]}
    if by_admin is not None:
        detail["enviadoPor"] = by_admin
    reason = None
    if by_admin is None and ip is not None and _recent(db, AuditEvent.ip == ip) >= MAX_PER_IP:
        reason = "limite_ip"
    elif user is None:
        reason = "inexistente"
    elif not user.active:
        reason = "usuario_inactivo"
    elif not user.email:
        reason = "sin_correo"
    elif user.password_hash is None:
        # Created with "Continuar con Google" (contract 3.2.0): there is no password to recover.
        reason = "sin_contrasena_local"
    elif _recent(db, AuditEvent.user_id == user.id) >= MAX_PER_ACCOUNT:
        reason = "limite_cuenta"
    if reason is not None:
        audit.record(
            db,
            EventType.RECOVERY_REQUESTED,
            user_id=user.id if user else None,
            request=request,
            detail={**detail, "emitida": False, "motivo": reason},
        )
        db.commit()
        return None
    assert user is not None and user.email is not None
    issued = issue(db, user)
    audit.record(
        db,
        EventType.RECOVERY_REQUESTED,
        user_id=user.id,
        request=request,
        detail={**detail, "emitida": True},
    )
    db.commit()
    subject, text, html = recovery_email(user, issued, link_origin(request))
    return OUTBOX.send(
        kind="recuperacion",
        to=user.email,
        subject=subject,
        text=text,
        html=html,
        actor_id=user.id,
        audit_detail={"idUsuario": user.id},
    )


def reset_password(
    db: Session,
    *,
    new_password: str,
    token: str | None,
    identifier: str | None,
    code: str | None,
    request: Request | None,
) -> User:
    """Validate the link token or the code and set the new password. Raises RecoveryError
    (generic message) or PasswordPolicyError. The caller commits."""
    current = auth.now()
    user: User | None
    if token:
        user = db.execute(
            select(User).where(User.recovery_token_hash == token_hash(token)).with_for_update()
        ).scalar_one_or_none()
        method = "enlace"
    elif identifier and code:
        user = find_user(db, identifier, lock=True)
        method = "codigo"
    else:
        raise RecoveryError(INVALID)

    def fail(reason: str, target: User | None = None) -> RecoveryError:
        audit.record(
            db,
            EventType.PASSWORD_RESET,
            user_id=target.id if target else None,
            request=request,
            detail={"exito": False, "metodo": method, "motivo": reason},
        )
        db.commit()
        return RecoveryError(INVALID)

    if user is None or user.recovery_expires_at is None or not user.active:
        raise fail("sin_recuperacion_vigente", user)
    if user.recovery_expires_at <= current:
        clear(user)
        raise fail("vencida", user)
    if method == "codigo":
        normalized = "".join((code or "").split())
        if not hmac.compare_digest(user.recovery_code_hash or "", code_hash(user.id, normalized)):
            user.recovery_attempts += 1
            if user.recovery_attempts >= MAX_CODE_ATTEMPTS:
                clear(user)
                raise fail("codigo_incorrecto_invalidada", user)
            raise fail("codigo_incorrecto", user)
    passwords.check_policy(new_password, user.username, own=True)  # raises PasswordPolicyError
    user.password_hash = passwords.hash_password(new_password)
    user.failed_attempts = 0
    user.locked_until = None
    # The user chose this password themselves: a pending forced change no longer applies.
    user.must_change_password = False
    clear(user)
    auth.revoke_user_sessions(db, user.id)
    audit.record(
        db,
        EventType.PASSWORD_RESET,
        user_id=user.id,
        request=request,
        detail={"exito": True, "metodo": method},
    )
    return user


def link_origin(request: Request | None) -> str:
    """Origin for the link: the one the request came from if it is allowed (the user opened the
    app there, e.g. the tailnet name), otherwise the first configured origin."""
    allowed = get_settings().allowed_origins
    origin = request.headers.get("origin") if request is not None else None
    return origin if origin in allowed else allowed[0]


def reset_link(token: str, origin: str | None = None) -> str:
    return f"{origin or get_settings().allowed_origins[0]}/restablecer?token={token}"


def recovery_email(user: User, issued: Issued, origin: str | None = None) -> tuple[str, str, str]:
    link = reset_link(issued.token, origin)
    name = user.full_name or user.username
    code = f"{issued.code[:3]} {issued.code[3:]}"
    subject = f"RisQit: código {issued.code} para restablecer tu contraseña"
    text = (
        f"Hola, {name}:\n\n"
        "Pediste restablecer la contraseña de RisQit (usuario "
        f"{user.username}).\n\n"
        f"Tu código: {code}\n\n"
        "Escribilo en la pantalla «Restablecer contraseña», o abrí este enlace en la "
        f"computadora donde corre RisQit:\n{link}\n\n"
        "El código y el enlace vencen en 30 minutos y sirven una sola vez.\n"
        "Si no lo pediste, ignorá este correo: tu contraseña no cambia.\n\n"
        "RisQit — Plataforma de experimentación clásico-cuántica\n"
    )
    html = _layout(
        f"""
<p style="margin:0 0 12px">Hola, {_esc(name)}:</p>
<p style="margin:0 0 20px">Pediste restablecer la contraseña de RisQit (usuario
<strong>{_esc(user.username)}</strong>).</p>
<p style="margin:0 0 6px;color:#464c6e;font-size:13px">Tu código</p>
<p style="margin:0 0 20px;font:700 32px/1.2 'Courier New',monospace;letter-spacing:6px;
color:#0b1024">{code}</p>
<p style="margin:0 0 16px">Escribilo en la pantalla «Restablecer contraseña», o abrí el enlace
en la computadora donde corre RisQit:</p>
<p style="margin:0 0 24px"><a href="{_esc(link)}" style="display:inline-block;background:#6d28d9;
color:#ffffff;text-decoration:none;padding:12px 20px;border-radius:8px;font-weight:600">
Restablecer contraseña</a></p>
<p style="margin:0 0 8px;color:#464c6e;font-size:13px">El código y el enlace vencen en
<strong>30 minutos</strong> y sirven una sola vez.</p>
<p style="margin:0;color:#464c6e;font-size:13px">Si no lo pediste, ignorá este correo: tu
contraseña no cambia.</p>"""
    )
    return subject, text, html


def test_email(name: str) -> tuple[str, str, str]:
    subject = "RisQit: correo de prueba"
    text = (
        f"Hola, {name}:\n\nEste es un correo de prueba de RisQit. Si lo recibiste, el envío de "
        "correos funciona y la recuperación de contraseña puede usarse.\n\nRisQit\n"
    )
    html = _layout(
        f"""<p style="margin:0 0 12px">Hola, {_esc(name)}:</p>
<p style="margin:0">Este es un correo de prueba de RisQit. Si lo recibiste, el envío de correos
funciona y la recuperación de contraseña puede usarse.</p>"""
    )
    return subject, text, html


def _esc(value: str) -> str:
    return (
        value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def _layout(body: str) -> str:
    return f"""<!doctype html>
<html lang="es"><body style="margin:0;padding:24px;background:#f6f5ff;
font-family:Arial,Helvetica,sans-serif;color:#0b1024;font-size:15px;line-height:1.5">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
<table role="presentation" width="520" cellspacing="0" cellpadding="0" style="max-width:520px;
background:#ffffff;border:1px solid #e4e2f3;border-radius:12px">
<tr><td style="padding:24px 32px 8px"><img src="cid:logo" alt="RisQit" width="184"
style="display:block;width:184px;height:auto"></td></tr>
<tr><td style="padding:8px 32px 28px">{body}</td></tr>
</table>
<p style="color:#5b6285;font-size:12px;margin:16px 0 0">RisQit — Plataforma de experimentación
para comparar clasificadores clásicos y cuánticos simulados</p>
</td></tr></table></body></html>"""
