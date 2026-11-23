"""Login, sessions, lockout and password change (RF-AUT-01, RF-AUT-02). Synthetic users only."""

from datetime import timedelta

from sqlalchemy import select, text, update

from app.db.enums import EventType
from app.db.models import AuditEvent, User, UserSession
from app.security import tokens
from app.security.constants import GENERIC_LOGIN_ERROR
from app.services.auth import now
from tests.conftest import PASSWORD, login, make_user, new_client


def events(db, event_type: EventType) -> list[AuditEvent]:
    db.expire_all()
    return list(db.execute(select(AuditEvent).where(AuditEvent.event_type == event_type)).scalars())


def test_login_sets_hardened_cookie_and_stores_only_the_token_hash(client, db):
    make_user(db, "synthetic-ana", "Analista")
    response = login(client, "Synthetic-Ana ")  # usernames are case- and space-insensitive
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "synthetic-ana"
    assert body["profile"]["name"] == "Analista"
    assert body["permissions"] == [  # P29 + increment 6B (docs/db-schema.md, section 13)
        "clasificar_flujos",
        "ejecutar_simulacion",
        "entrenar_modelos",
        "gestionar_alertas",
        "gestionar_conjuntos_datos",
        "registrar_retroalimentacion",
        "ver_alertas",
        "ver_historial",
        "ver_laboratorio",
        "ver_panel",
    ]
    cookie = response.headers["set-cookie"]
    for attribute in ("HttpOnly", "Secure", "SameSite=strict", "Path=/api"):
        assert attribute.lower() in cookie.lower()
    assert "max-age" not in cookie.lower() and "expires" not in cookie.lower()
    token = tokens.unsign(
        "test-only-secret-not-used-anywhere-else", client.cookies[tokens.COOKIE_NAME]
    )
    stored = db.execute(select(UserSession.token_hash)).scalar_one()
    assert stored == tokens.token_hash(token) and token not in stored
    assert len(events(db, EventType.LOGIN)) == 1


def test_me_requires_a_session(client):
    assert client.get("/api/auth/me").status_code == 401


def test_tampered_cookie_is_rejected(client, db):
    make_user(db, "synthetic-bob")
    login(client, "synthetic-bob")
    token, signature = client.cookies[tokens.COOKIE_NAME].split(".")
    forged_token = tokens.new_token()  # a valid-looking token with the old signature
    for value in (f"{token}.{signature[::-1]}", f"{forged_token}.{signature}", token, ""):
        attacker = new_client()
        attacker.cookies.set(tokens.COOKIE_NAME, value, path="/api")
        assert attacker.get("/api/auth/me").status_code == 401, value


def test_idle_session_expires_after_30_minutes(client, db):
    make_user(db, "synthetic-carla")
    login(client, "synthetic-carla")
    assert client.get("/api/auth/me").status_code == 200
    past = now() - timedelta(minutes=31)
    db.execute(update(UserSession).values(started_at=past, last_activity_at=past))
    db.commit()
    assert client.get("/api/auth/me").status_code == 401
    db.expire_all()
    assert db.execute(select(UserSession.revoked_at)).scalar_one() is not None


def test_activity_keeps_the_session_alive(client, db):
    make_user(db, "synthetic-dario")
    login(client, "synthetic-dario")
    past = now() - timedelta(minutes=29)
    db.execute(update(UserSession).values(started_at=past, last_activity_at=past))
    db.commit()
    assert client.get("/api/auth/me").status_code == 200
    db.expire_all()
    assert now() - db.execute(select(UserSession.last_activity_at)).scalar_one() < timedelta(
        minutes=1
    )


def test_logout_revokes_the_session_in_the_database(client, db):
    make_user(db, "synthetic-eva")
    login(client, "synthetic-eva")
    stolen = client.cookies[tokens.COOKIE_NAME]
    assert client.post("/api/auth/logout").status_code == 204
    db.expire_all()
    assert db.execute(select(UserSession.revoked_at)).scalar_one() is not None
    replay = new_client()
    replay.cookies.set(tokens.COOKIE_NAME, stolen, path="/api")
    assert replay.get("/api/auth/me").status_code == 401
    assert len(events(db, EventType.LOGOUT)) == 1


def test_lockout_after_five_failures_blocks_even_the_right_password(client, db):
    make_user(db, "synthetic-fede")
    for _ in range(5):
        r = login(client, "synthetic-fede", "wrong-password-123")
        assert r.status_code == 401 and r.json()["detail"] == GENERIC_LOGIN_ERROR
    sixth = login(client, "synthetic-fede", PASSWORD)
    unknown = login(client, "synthetic-nobody", PASSWORD)
    assert sixth.status_code == unknown.status_code == 401
    assert sixth.json() == unknown.json() == {"detail": GENERIC_LOGIN_ERROR}
    assert len(events(db, EventType.USER_LOCKED)) == 1
    failed = events(db, EventType.LOGIN_FAILED)
    assert len(failed) == 7
    assert failed[-1].detail["nombreIntentado"] == "synthetic-nobody"


def test_lock_expires_after_15_minutes(client, db):
    user = make_user(db, "synthetic-gabi")
    for _ in range(5):
        login(client, "synthetic-gabi", "wrong-password-123")
    db.execute(
        update(User).where(User.id == user.id).values(locked_until=now() - timedelta(seconds=1))
    )
    db.commit()
    assert login(client, "synthetic-gabi").status_code == 200


def test_successful_login_resets_the_failure_counter(client, db):
    make_user(db, "synthetic-hugo")
    for _ in range(4):
        login(client, "synthetic-hugo", "wrong-password-123")
    assert login(client, "synthetic-hugo").status_code == 200
    for _ in range(4):
        login(client, "synthetic-hugo", "wrong-password-123")
    assert login(client, "synthetic-hugo").status_code == 200  # not locked: counter was reset


def test_inactive_user_cannot_log_in(client, db):
    make_user(db, "synthetic-ines", active=False)
    r = login(client, "synthetic-ines")
    assert r.status_code == 401 and r.json()["detail"] == GENERIC_LOGIN_ERROR


def test_deactivated_user_loses_open_sessions(client, db):
    user = make_user(db, "synthetic-juan", "Analista")
    login(client, "synthetic-juan")
    db.execute(update(User).where(User.id == user.id).values(active=False))
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_password_change_enforces_policy_and_revokes_other_sessions(client, db):
    make_user(db, "synthetic-kim")
    login(client, "synthetic-kim")
    other = new_client()
    login(other, "synthetic-kim")
    bad_current = client.post(
        "/api/auth/password", json={"current_password": "nope-nope-nope", "new_password": "x" * 20}
    )
    assert bad_current.status_code == 400
    weak = client.post(
        "/api/auth/password", json={"current_password": PASSWORD, "new_password": "qwerty123456"}
    )
    assert weak.status_code == 422
    ok = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "otra frase sintetica"},
    )
    assert ok.status_code == 204
    assert client.get("/api/auth/me").status_code == 200  # current session kept
    assert other.get("/api/auth/me").status_code == 401  # others revoked
    assert login(new_client(), "synthetic-kim", "otra frase sintetica").status_code == 200
    assert len(events(db, EventType.PASSWORD_CHANGED)) == 1


def test_failed_login_audit_never_stores_the_password(client, db):
    login(client, "synthetic-nobody", "secret-attempt-123")
    raw = db.execute(text('SELECT "detalleRegistroEvento"::text FROM "registroEvento"')).scalars()
    assert all("secret-attempt-123" not in row for row in raw)
