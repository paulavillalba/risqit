"""Outgoing mail (contract 2.4.0): password recovery and the administrator's test email.

Sending never happens inside a request. `OUTBOX.send(...)` hands the message to a small thread
pool and returns at once; each message gets up to 3 attempts (waits from MAIL_RETRY_DELAYS),
and the outcome is written to the audit log (`envio_correo` / `fallo_envio_correo`) with the
SMTP error translated to plain Spanish. Messages live only in memory: a recovery email carries
the plain code and link, which are never stored anywhere (the database keeps only hashes).

MAIL_MODE=smtp sends through the real server configured in .env (STARTTLS + login, e.g. Gmail
with an app password); MAIL_MODE=mailpit sends to the local Mailpit catcher (no TLS, no login).
"""

import logging
import smtplib
import socket
import ssl
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.enums import EventType
from app.db.session import get_engine
from app.services import audit

log = logging.getLogger("risqit.mail")
LOGO = Path(__file__).resolve().parents[1] / "assets" / "risqit-logo.png"
ATTEMPTS = 3


class MailConfigError(ValueError):
    """The selected mode is not fully configured (message in Spanish)."""


@dataclass(frozen=True)
class MailConfig:
    mode: str
    host: str
    port: int
    starttls: bool
    user: str
    password: str
    sender: str
    sender_name: str
    timeout: float

    @property
    def description(self) -> str:
        if self.mode == "mailpit":
            return f"Mailpit local ({self.host}:{self.port})"
        return f"SMTP {self.host}:{self.port}" + (" con STARTTLS" if self.starttls else "")


def config(settings: Settings | None = None) -> MailConfig:
    s = settings or get_settings()
    mode = s.mail_mode.strip().lower()
    if mode == "mailpit":
        return MailConfig(
            mode="mailpit",
            host=s.mailpit_host,
            port=s.mailpit_smtp_port,
            starttls=False,
            user="",
            password="",
            sender=s.mail_from.strip() or "risqit@localhost",
            sender_name=s.mail_from_name,
            timeout=s.mail_timeout_seconds,
        )
    if mode != "smtp":
        raise MailConfigError(
            f"MAIL_MODE tiene un valor desconocido («{s.mail_mode}»): usá «smtp» o «mailpit»."
        )
    missing = [
        name
        for name, value in (
            ("SMTP_HOST", s.smtp_host),
            ("SMTP_USER", s.smtp_user),
            ("SMTP_PASSWORD", s.smtp_password),
            ("MAIL_FROM", s.mail_from),
        )
        if not value.strip() or value.strip() == "CHANGE_ME"
    ]
    if missing:
        raise MailConfigError(
            "El correo real (MAIL_MODE=smtp) no está configurado: faltan "
            + ", ".join(missing)
            + " en el archivo .env."
        )
    return MailConfig(
        mode="smtp",
        host=s.smtp_host.strip(),
        port=s.smtp_port,
        starttls=s.smtp_starttls,
        user=s.smtp_user.strip(),
        # Gmail shows app passwords in groups of 4 separated by spaces; both forms work.
        password=s.smtp_password.replace(" ", ""),
        sender=s.mail_from.strip(),
        sender_name=s.mail_from_name,
        timeout=s.mail_timeout_seconds,
    )


def build_message(
    cfg: MailConfig, to: str, subject: str, text: str, html: str | None = None
) -> EmailMessage:
    """Plain text + HTML alternative; the HTML references the logo as an inline image
    (cid:logo), which mail clients show without loading anything from the internet."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((cfg.sender_name, cfg.sender))
    msg["To"] = to
    msg["Message-ID"] = make_msgid(domain=cfg.sender.split("@")[-1] or "risqit.local")
    msg.set_content(text)
    if html is not None:
        cid = make_msgid(domain="risqit.local")
        msg.add_alternative(html.replace("cid:logo", f"cid:{cid[1:-1]}"), subtype="html")
        msg.get_payload()[1].add_related(
            LOGO.read_bytes(),
            maintype="image",
            subtype="png",
            cid=cid,
            filename="risqit.png",
            disposition="inline",
        )
    return msg


def deliver(cfg: MailConfig, msg: EmailMessage) -> None:
    """One SMTP delivery attempt (raises on failure)."""
    with smtplib.SMTP(cfg.host, cfg.port, timeout=cfg.timeout) as smtp:
        smtp.ehlo()
        if cfg.starttls:
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
        if cfg.user:
            smtp.login(cfg.user, cfg.password)
        smtp.send_message(msg)


def explain(exc: BaseException, cfg: MailConfig | None = None) -> str:
    """The delivery error in plain Spanish, for the screen and the audit log."""
    where = f"{cfg.host}:{cfg.port}" if cfg else "el servidor de correo"
    if isinstance(exc, MailConfigError):
        return str(exc)
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return (
            "El servidor de correo rechazó el usuario o la contraseña. Con Gmail hace falta una "
            "contraseña de aplicación (no la contraseña de la cuenta) y la verificación en dos "
            f"pasos activada. Respuesta del servidor: {_smtp_text(exc)}"
        )
    if isinstance(exc, smtplib.SMTPNotSupportedError):
        return (
            f"El servidor {where} no admite STARTTLS o el inicio de sesión. Revisá SMTP_PORT "
            "(587 para STARTTLS) y SMTP_STARTTLS."
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "El servidor de correo rechazó la dirección de destino."
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return (
            "El servidor de correo rechazó el remitente (MAIL_FROM). Con Gmail tiene que ser la "
            f"misma cuenta que SMTP_USER. Respuesta: {_smtp_text(exc)}"
        )
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return f"El servidor {where} cortó la conexión. Revisá el puerto y STARTTLS."
    if isinstance(exc, smtplib.SMTPResponseException):
        return f"El servidor de correo respondió con un error ({exc.smtp_code}): {_smtp_text(exc)}"
    if isinstance(exc, ssl.SSLError):
        return f"Falló el cifrado TLS con {where}: {exc.reason or exc}."
    if isinstance(exc, socket.gaierror):
        host = cfg.host if cfg else "?"
        return f"No se encontró el servidor de correo «{host}» (revisá SMTP_HOST)."
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return f"El servidor de correo {where} no respondió a tiempo."
    if isinstance(exc, ConnectionRefusedError):
        return f"El servidor de correo {where} rechazó la conexión (¿puerto correcto?)."
    if isinstance(exc, OSError):
        return f"No se pudo conectar con el servidor de correo {where}: {exc.strerror or exc}."
    return f"Error inesperado al enviar el correo: {exc}"


def _smtp_text(exc: smtplib.SMTPResponseException) -> str:
    raw = exc.smtp_error
    text = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
    return " ".join(text.split())[:300]


@dataclass
class MailJob:
    id: str
    kind: str  # "recuperacion" | "prueba"
    to: str
    state: str = "enviando"  # enviando | enviado | fallido
    attempt: int = 0
    attempts: int = ATTEMPTS
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


def mask(address: str) -> str:
    """p***@gmail.com: enough to recognize the inbox in the audit log, not to harvest it."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}"


class Outbox:
    """Background sender: a small thread pool, retries and in-memory job state (the test
    button polls it). The API runs a single process, so the state is shared by all requests."""

    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="risqit-mail")
        self._jobs: dict[str, MailJob] = {}
        self._lock = threading.Lock()
        # Tests can wait for every message handed over so far.
        self._futures: list[Any] = []

    def job(self, job_id: str) -> MailJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def send(
        self,
        *,
        kind: str,
        to: str,
        subject: str,
        text: str,
        html: str | None,
        actor_id: int | None,
        audit_detail: dict[str, Any],
        sender: Callable[[MailConfig, EmailMessage], None] | None = None,
    ) -> MailJob:
        job = MailJob(id=uuid.uuid4().hex, kind=kind, to=to)
        with self._lock:
            self._jobs[job.id] = job
            # Keep the state of the last 200 jobs only.
            for old in list(self._jobs)[:-200]:
                self._jobs.pop(old, None)
        settings = get_settings()
        future = self._pool.submit(
            self._run, job, settings, subject, text, html, actor_id, audit_detail, sender or deliver
        )
        with self._lock:
            self._futures = [f for f in self._futures if not f.done()] + [future]
        return job

    def wait(self, timeout: float = 60.0) -> None:
        with self._lock:
            futures = list(self._futures)
        for f in futures:
            f.result(timeout=timeout)

    def _run(self, job, settings, subject, text, html, actor_id, detail, sender) -> None:
        error: BaseException | None = None
        cfg: MailConfig | None = None
        try:
            cfg = config(settings)
            msg = build_message(cfg, job.to, subject, text, html)
        except Exception as exc:  # configuration problems are not retried
            error = exc
        else:
            delays = [0.0, *settings.mail_retry_delays][:ATTEMPTS]
            for i, delay in enumerate(delays, start=1):
                if delay:
                    time.sleep(delay)
                job.attempt = i
                try:
                    sender(cfg, msg)
                    error = None
                    break
                except Exception as exc:
                    error = exc
                    log.warning("Envío de correo, intento %d de %d: %s", i, ATTEMPTS, exc)
                    if isinstance(exc, smtplib.SMTPAuthenticationError):
                        break  # wrong credentials do not fix themselves
        job.finished_at = datetime.now(UTC)
        if error is None:
            job.state = "enviado"
        else:
            job.state = "fallido"
            job.error = explain(error, cfg)
            log.error("No se pudo enviar el correo (%s): %s", job.kind, job.error)
        self._audit(job, actor_id, detail, cfg)

    @staticmethod
    def _audit(job: MailJob, actor_id: int | None, detail: dict[str, Any], cfg) -> None:
        payload = {
            **detail,
            "tipo": job.kind,
            "destino": mask(job.to),
            "intentos": job.attempt,
            "servidor": cfg.description if cfg else None,
        }
        if job.error:
            payload["error"] = job.error
        try:
            with Session(get_engine()) as db:
                audit.record(
                    db,
                    EventType.MAIL_SENT if job.state == "enviado" else EventType.MAIL_FAILED,
                    user_id=actor_id,
                    detail=payload,
                )
                db.commit()
        except Exception:
            log.exception("No se pudo auditar el envío de correo.")


OUTBOX = Outbox()
