"""Contract 2.4.0: user email, password recovery by email (link + 6-digit code) and the
administrator's test email. Mail goes to the Mailpit test container (never a real server); the
tests read the delivered messages through Mailpit's API. Users and addresses are synthetic."""

import os
import re
import smtplib
import socket
import time
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db.enums import EventType
from app.db.models import AuditEvent, User
from app.services import mail, recovery
from app.services.auth import now
from tests.conftest import PASSWORD, logged_in, login, make_user, new_client

MAILPIT = os.environ.get("MAILPIT_API", "http://mailpit-test:8025")
NEW_PASSWORD = "otra-frase-sintetica-larga-77"


def synthetic_address() -> str:
    return f"sintetico-{uuid.uuid4().hex[:10]}@ejemplo.test"


def inbox(address: str, expected: int = 1, timeout: float = 15.0) -> list[dict]:
    """Messages delivered to `address` (waits until `expected` arrive)."""
    deadline = time.monotonic() + timeout
    while True:
        r = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": f"to:{address}"}, timeout=5)
        r.raise_for_status()
        found = r.json()["messages"]
        if len(found) >= expected or time.monotonic() > deadline:
            return [
                httpx.get(f"{MAILPIT}/api/v1/message/{m['ID']}", timeout=5).json() for m in found
            ]
        time.sleep(0.2)


def user_with_email(db, username: str, profile: str = "Investigador") -> tuple[User, str]:
    user = make_user(db, username, profile)
    address = synthetic_address()
    user.email = address
    db.commit()
    return user, address


def code_and_token(message: dict) -> tuple[str, str]:
    code = re.search(r"Tu código: (\d{3}) (\d{3})", message["Text"])
    token = re.search(r"/restablecer\?token=([A-Za-z0-9_\-]+)", message["Text"])
    assert code and token
    return code.group(1) + code.group(2), token.group(1)


def events(db, kind: EventType) -> list[AuditEvent]:
    db.expire_all()
    return list(
        db.execute(select(AuditEvent).where(AuditEvent.event_type == kind).order_by(AuditEvent.id))
        .scalars()
        .all()
    )


# --- email -------------------------------------------------------------------------------


def test_email_is_required_on_create_unique_case_insensitive_and_audited(db):
    admin = logged_in(db, "synthetic-admin")
    address = synthetic_address()
    r = admin.post(
        "/api/users",
        json={
            "given_names": "Prueba",
            "surnames": "Sintética",
            "username": "synthetic-ana",
            "password": PASSWORD,
            "profile_id": 2,
            "email": "  " + address.upper() + " ",
        },
    )
    assert r.status_code == 201 and r.json()["email"] == address
    clash = admin.post(
        "/api/users",
        json={
            "given_names": "Prueba",
            "surnames": "Sintética",
            "username": "synthetic-otra",
            "password": PASSWORD,
            "profile_id": 2,
            "email": address,
        },
    )
    assert clash.status_code == 409 and "correo" in clash.json()["detail"]
    for bad in ("sin-arroba", "a@b", "dos@@arrobas.com", "con espacio@x.com"):
        r = admin.post(
            "/api/users",
            json={
                "given_names": "Prueba",
                "surnames": "Sintética",
                "username": "synthetic-mal",
                "password": PASSWORD,
                "profile_id": 2,
                "email": bad,
            },
        )
        assert r.status_code == 422, bad
    uid = db.execute(select(User.id).where(User.username == "synthetic-ana")).scalar_one()
    other = synthetic_address()
    r = admin.patch(f"/api/users/{uid}", json={"email": other.upper()})
    assert r.status_code == 200 and r.json()["email"] == other
    changes = [
        e.detail["cambios"]["correo"]
        for e in events(db, EventType.USER_UPDATED)
        if "correo" in e.detail["cambios"]
    ]
    assert changes == [{"antes": address, "despues": other}]
    users = {u["username"]: u for u in admin.get("/api/users").json()}
    assert users["synthetic-admin"]["last_login_at"] is not None
    assert users["synthetic-ana"]["last_login_at"] is None


def test_administrator_changes_the_email_but_cannot_clear_it(db):
    """Decided 25/11: the email can be changed but not cleared (recovery needs it); users that
    never had one keep working (badge «Sin correo») until someone adds it."""
    admin = logged_in(db, "synthetic-admin")
    user, address = user_with_email(db, "synthetic-con-correo")
    for cleared in (None, "", "   "):
        r = admin.patch(f"/api/users/{user.id}", json={"email": cleared})
        assert r.status_code == 422 and "no se puede borrar" in r.json()["detail"], cleared
    db.expire_all()
    assert db.get(User, user.id).email == address
    assert not [e for e in events(db, EventType.USER_UPDATED) if "correo" in e.detail["cambios"]]
    # Rejected as a whole: the other fields of the same request are not applied either.
    r = admin.patch(f"/api/users/{user.id}", json={"given_names": "Otro", "email": None})
    assert r.status_code == 422
    db.expire_all()
    assert db.get(User, user.id).given_names is None

    # A user without an email keeps working: other edits (sending the empty field again) succeed.
    legacy = make_user(db, "synthetic-sin-correo", "Investigador")
    assert legacy.email is None
    r = admin.patch(
        f"/api/users/{legacy.id}",
        json={"given_names": "Usuario", "surnames": "Viejo", "email": None},
    )
    assert r.status_code == 200 and r.json()["email"] is None
    assert r.json()["full_name"] == "Usuario Viejo"
    assert login(new_client(), "synthetic-sin-correo").status_code == 200
    listed = {u["username"]: u for u in admin.get("/api/users").json()}
    assert listed["synthetic-sin-correo"]["email"] is None
    # ...until someone adds one; from then on it cannot be cleared either.
    new_address = synthetic_address()
    r = admin.patch(f"/api/users/{legacy.id}", json={"email": new_address})
    assert r.status_code == 200 and r.json()["email"] == new_address
    assert admin.patch(f"/api/users/{legacy.id}", json={"email": None}).status_code == 422


def test_own_email_in_my_account(db):
    me = logged_in(db, "synthetic-me", "Investigador")
    taken, taken_address = user_with_email(db, "synthetic-taken")
    address = synthetic_address()
    r = me.patch("/api/auth/me", json={"email": address})
    assert r.status_code == 200 and r.json()["email"] == address
    assert me.get("/api/auth/me").json()["email"] == address
    # Omitting a field leaves it unchanged; the names and the email are independent.
    r = me.patch("/api/auth/me", json={"given_names": "Nombre", "surnames": "Sintético"})
    assert r.json()["email"] == address and r.json()["full_name"] == "Nombre Sintético"
    assert me.patch("/api/auth/me", json={"email": taken_address}).status_code == 409
    assert me.patch("/api/auth/me", json={"email": "no-es-correo"}).status_code == 422
    own = [e for e in events(db, EventType.USER_UPDATED) if e.detail.get("propio")]
    assert own[0].detail["cambios"]["correo"] == {"antes": None, "despues": address}


# --- recovery request ----------------------------------------------------------------------


def test_own_email_can_be_changed_but_not_cleared_in_my_account(db):
    """Decided 25/11: the same rule as for administrators, for the user's own email."""
    me = logged_in(db, "synthetic-me", "Investigador")
    address = synthetic_address()
    assert me.patch("/api/auth/me", json={"email": address}).status_code == 200
    for cleared in (None, "", "   "):
        r = me.patch("/api/auth/me", json={"email": cleared})
        assert r.status_code == 422, cleared
        assert r.json()["detail"].startswith("No podés borrar tu correo")
    r = me.patch("/api/auth/me", json={"given_names": "Otro", "email": None})
    assert r.status_code == 422  # rejected as a whole
    current = me.get("/api/auth/me").json()
    assert current["email"] == address and current["given_names"] is None
    other = synthetic_address()
    assert me.patch("/api/auth/me", json={"email": other}).json()["email"] == other
    # A user that never had an email can still edit the rest (sending the empty field again).
    legacy = logged_in(db, "synthetic-sin-correo", "Investigador")
    r = legacy.patch(
        "/api/auth/me", json={"given_names": "Usuario", "surnames": "Viejo", "email": None}
    )
    assert r.status_code == 200 and r.json()["email"] is None


def test_recovery_answer_is_generic_and_the_email_has_a_link_and_a_code(client, db):
    user, address = user_with_email(db, "synthetic-olvido")
    answers = [
        client.post("/api/auth/recovery", json={"identifier": ident})
        for ident in ("synthetic-olvido", "nadie-existe", "nadie@ejemplo.test", address.upper())
    ]
    assert {a.status_code for a in answers} == {202}
    assert len({a.text for a in answers}) == 1  # same answer whether the account exists or not
    messages = inbox(address, expected=2)
    assert len(messages) == 2
    message = messages[0]
    assert "restablecer" in message["Subject"]
    code, token = code_and_token(message)
    assert len(code) == 6 and code in message["HTML"].replace(" ", "")
    assert f"/restablecer?token={token}" in message["HTML"]
    assert "30 minutos" in message["Text"] and "30 minutos" in message["HTML"]
    assert any(i["ContentType"] == "image/png" for i in message["Inline"])  # the logo
    # Only hashes are stored; a new request replaces the previous recovery.
    db.expire_all()
    stored = db.get(User, user.id)
    tokens = {code_and_token(m)[1] for m in messages}
    assert len(tokens) == 2  # each request issues a new token...
    assert stored.recovery_token_hash in {
        recovery.token_hash(t) for t in tokens
    }  # ...only one valid
    assert code not in (stored.recovery_code_hash or "") and token not in str(stored.__dict__)
    reasons = [e.detail.get("motivo") for e in events(db, EventType.RECOVERY_REQUESTED)]
    assert reasons == [None, "inexistente", "inexistente", None]
    sent = events(db, EventType.MAIL_SENT)
    assert len(sent) == 2 and sent[0].detail["destino"].startswith("s***@")


def test_no_email_for_inactive_users_or_users_without_email(client, db):
    inactive, address = user_with_email(db, "synthetic-inactivo")
    inactive.active = False
    db.commit()
    make_user(db, "synthetic-sin-correo")
    for ident in ("synthetic-inactivo", "synthetic-sin-correo"):
        assert client.post("/api/auth/recovery", json={"identifier": ident}).status_code == 202
    mail.OUTBOX.wait()
    assert inbox(address, expected=1, timeout=1.0) == []
    reasons = [e.detail["motivo"] for e in events(db, EventType.RECOVERY_REQUESTED)]
    assert reasons == ["usuario_inactivo", "sin_correo"]


def test_rate_limits_per_account_and_per_ip(client, db):
    _, address = user_with_email(db, "synthetic-limite")
    for i in range(4):
        client.post(
            "/api/auth/recovery",
            json={"identifier": "synthetic-limite"},
            headers={"X-Real-IP": f"198.51.100.{i + 1}"},
        )
    assert len(inbox(address, expected=3)) == 3
    reasons = [e.detail.get("motivo") for e in events(db, EventType.RECOVERY_REQUESTED)]
    assert reasons == [None, None, None, "limite_cuenta"]
    # Per IP: the 11th request from the same address in 15 minutes is not processed.
    for i in range(11):
        client.post(
            "/api/auth/recovery",
            json={"identifier": f"nadie-{i}"},
            headers={"X-Real-IP": "203.0.113.9"},
        )
    reasons = [
        e.detail["motivo"]
        for e in events(db, EventType.RECOVERY_REQUESTED)
        if str(e.ip) == "203.0.113.9"
    ]
    assert reasons == ["inexistente"] * 10 + ["limite_ip"]


# --- reset ---------------------------------------------------------------------------------


def _issue(client, db, username: str) -> tuple[User, str, str, str]:
    user, address = user_with_email(db, username)
    client.post("/api/auth/recovery", json={"identifier": username})
    code, token = code_and_token(inbox(address)[0])
    return user, address, code, token


def test_reset_with_the_code_revokes_sessions_and_is_single_use(client, db):
    user, address, code, _ = _issue(client, db, "synthetic-codigo")
    session = new_client()
    assert login(session, "synthetic-codigo").status_code == 200
    wrong = "000000" if code != "000000" else "111111"
    bad = client.post(
        "/api/auth/reset",
        json={"identifier": address, "code": wrong, "new_password": NEW_PASSWORD},
    )
    assert bad.status_code == 400 and bad.json()["detail"] == recovery.INVALID
    weak = client.post(
        "/api/auth/reset",
        json={"identifier": "synthetic-codigo", "code": code, "new_password": "corta"},
    )
    assert weak.status_code == 422  # policy error: the recovery is still valid
    ok = client.post(
        "/api/auth/reset",
        json={
            "identifier": "synthetic-codigo",
            "code": code[:3] + " " + code[3:],
            "new_password": NEW_PASSWORD,
        },
    )
    assert ok.status_code == 204
    assert session.get("/api/auth/me").status_code == 401  # every session revoked
    assert login(new_client(), "synthetic-codigo", NEW_PASSWORD).status_code == 200
    again = client.post(
        "/api/auth/reset",
        json={"identifier": "synthetic-codigo", "code": code, "new_password": PASSWORD + "x"},
    )
    assert again.status_code == 400  # single use
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.recovery_token_hash is None and stored.recovery_attempts == 0
    resets = events(db, EventType.PASSWORD_RESET)
    assert [e.detail["exito"] for e in resets] == [False, True, False]
    assert resets[1].detail["metodo"] == "codigo"


def test_reset_with_the_link_clears_the_lockout(client, db):
    user, _, _, token = _issue(client, db, "synthetic-enlace")
    user.locked_until = now() + timedelta(minutes=10)
    db.commit()
    r = client.post("/api/auth/reset", json={"token": token, "new_password": NEW_PASSWORD})
    assert r.status_code == 204
    assert login(new_client(), "synthetic-enlace", NEW_PASSWORD).status_code == 200
    reuse = client.post("/api/auth/reset", json={"token": token, "new_password": NEW_PASSWORD})
    assert reuse.status_code == 400


def test_five_wrong_codes_invalidate_the_recovery(client, db):
    user, _, code, token = _issue(client, db, "synthetic-intentos")
    wrong = [c for c in ("123456", "654321", "111111", "222222", "333333", "444444") if c != code]
    for c in wrong[:5]:
        r = client.post(
            "/api/auth/reset",
            json={"identifier": "synthetic-intentos", "code": c, "new_password": NEW_PASSWORD},
        )
        assert r.status_code == 400
    db.expire_all()
    assert db.get(User, user.id).recovery_code_hash is None
    for body in (
        {"identifier": "synthetic-intentos", "code": code, "new_password": NEW_PASSWORD},
        {"token": token, "new_password": NEW_PASSWORD},
    ):
        assert client.post("/api/auth/reset", json=body).status_code == 400
    reasons = [e.detail["motivo"] for e in events(db, EventType.PASSWORD_RESET)]
    assert reasons[4] == "codigo_incorrecto_invalidada"


def test_an_expired_recovery_is_rejected(client, db):
    user, _, code, _ = _issue(client, db, "synthetic-vencida")
    user.recovery_expires_at = now() - timedelta(seconds=1)
    db.commit()
    r = client.post(
        "/api/auth/reset",
        json={"identifier": "synthetic-vencida", "code": code, "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 400
    assert events(db, EventType.PASSWORD_RESET)[0].detail["motivo"] == "vencida"


def test_administrator_sends_the_recovery_email(db):
    admin = logged_in(db, "synthetic-admin")
    user, address = user_with_email(db, "synthetic-destino")
    r = admin.post(f"/api/users/{user.id}/recovery")
    assert r.status_code == 202 and address in r.json()["message"]
    assert len(inbox(address)) == 1
    nomail = make_user(db, "synthetic-sin-correo")
    assert admin.post(f"/api/users/{nomail.id}/recovery").status_code == 422
    assert admin.post("/api/users/999999/recovery").status_code == 404
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    assert analyst.post(f"/api/users/{user.id}/recovery").status_code == 403
    issued = [e for e in events(db, EventType.RECOVERY_REQUESTED) if e.detail.get("emitida")]
    assert issued[0].detail["enviadoPor"] is not None


# --- outgoing mail -------------------------------------------------------------------------


def _wait_job(client, job_id: str) -> dict:
    for _ in range(100):
        job = client.get(f"/api/config/mail/test/{job_id}").json()
        if job["state"] != "enviando":
            return job
        time.sleep(0.1)
    raise AssertionError("the test email never finished")


def test_test_email_button(db):
    admin = logged_in(db, "synthetic-admin")
    assert admin.post("/api/config/mail/test").status_code == 422  # no email yet
    address = synthetic_address()
    admin.patch("/api/auth/me", json={"email": address})
    status = admin.get("/api/config/mail").json()
    assert status["mode"] == "mailpit" and status["configured"] and status["mailpit_ui"]
    job = admin.post("/api/config/mail/test").json()
    assert _wait_job(admin, job["id"])["state"] == "enviado"
    assert inbox(address)[0]["Subject"] == "RisQit: correo de prueba"
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    assert analyst.post("/api/config/mail/test").status_code == 403


def test_a_failing_server_is_retried_and_explained_in_spanish(db, monkeypatch):
    admin = logged_in(db, "synthetic-admin")
    admin.patch("/api/auth/me", json={"email": synthetic_address()})
    monkeypatch.setenv("MAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "9")  # nothing listens there
    monkeypatch.setenv("SMTP_USER", "cuenta@ejemplo.test")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("MAIL_FROM", "cuenta@ejemplo.test")
    get_settings.cache_clear()
    job = _wait_job(admin, admin.post("/api/config/mail/test").json()["id"])
    assert job["state"] == "fallido" and job["attempt"] == 3
    assert "rechazó la conexión" in job["error"] or "No se pudo conectar" in job["error"]
    failed = events(db, EventType.MAIL_FAILED)
    assert failed[0].detail["error"] == job["error"] and failed[0].detail["intentos"] == 3


def test_smtp_mode_without_credentials_is_reported(monkeypatch):
    monkeypatch.setenv("MAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_USER", "")
    get_settings.cache_clear()
    with pytest.raises(mail.MailConfigError, match="SMTP_USER"):
        mail.config()
    get_settings.cache_clear()


@pytest.mark.parametrize(
    "exc,fragment",
    [
        (
            smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"),
            "contraseña de aplicación",
        ),
        (smtplib.SMTPSenderRefused(553, b"not owned", "x@y.z"), "remitente"),
        (smtplib.SMTPRecipientsRefused({}), "destino"),
        (smtplib.SMTPNotSupportedError("STARTTLS"), "STARTTLS"),
        (socket.gaierror(-2, "Name or service not known"), "No se encontró el servidor"),
        (TimeoutError(), "no respondió a tiempo"),
        (ConnectionRefusedError(111, "refused"), "rechazó la conexión"),
    ],
)
def test_smtp_errors_are_explained_in_spanish(exc, fragment):
    cfg = mail.MailConfig("smtp", "smtp.gmail.com", 587, True, "u", "p", "u@x.y", "RisQit", 5)
    assert fragment in mail.explain(exc, cfg)


def test_message_has_text_html_and_the_inline_logo():
    cfg = mail.MailConfig("mailpit", "h", 1025, False, "", "", "risqit@localhost", "RisQit", 5)
    msg = mail.build_message(cfg, "a@b.cd", "Asunto", "texto", '<img src="cid:logo">')
    parts = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in parts and "text/html" in parts and "image/png" in parts
    assert "cid:logo" not in msg.get_body(("html",)).get_content()  # replaced by the real cid


def test_gmail_app_password_spaces_are_ignored(monkeypatch):
    for key, value in {
        "MAIL_MODE": "smtp",
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_USER": "cuenta@gmail.com",
        "SMTP_PASSWORD": "abcd efgh ijkl mnop",
        "MAIL_FROM": "cuenta@gmail.com",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    assert mail.config().password == "abcdefghijklmnop"
    get_settings.cache_clear()
