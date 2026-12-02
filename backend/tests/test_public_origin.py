"""PUBLIC_ORIGIN as an exact allowlist (e.g. https://localhost plus a tailnet name) and the
Docker healthcheck of the workers (`python -m app.cli heartbeat`)."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import update

from app.cli.__main__ import heartbeat_status
from app.config import Settings, get_settings, parse_origins
from app.db.enums import JobState, ModelType, WorkerType
from app.db.models import Classification, Worker
from app.services import queues, recovery
from tests.conftest import ORIGIN, PASSWORD, login, make_user, new_client
from tests.test_recovery_mail import code_and_token, inbox, user_with_email
from tests.test_worker import _manual, _results

TAILNET = "https://risqit.tail238367.ts.net"  # synthetic example of a tailnet name


@pytest.fixture
def two_origins(db_url, monkeypatch):
    monkeypatch.setenv("PUBLIC_ORIGIN", f"{ORIGIN}, {TAILNET}/")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def client_at(origin: str):
    c = new_client()
    c.headers["Origin"] = origin
    return c


# --- parsing ----------------------------------------------------------------------------------


def test_origins_are_normalized_as_browsers_send_them():
    assert parse_origins("https://localhost") == ("https://localhost",)
    assert parse_origins(" HTTPS://Risqit.Tail238367.TS.net/ , https://localhost:443,") == (
        "https://risqit.tail238367.ts.net",
        "https://localhost",
    )
    assert parse_origins("https://web:8443,https://web:8443") == ("https://web:8443",)


@pytest.mark.parametrize(
    "value",
    [
        "",
        " , ",
        "http://localhost",  # the session cookie is Secure: plain http is never an origin
        "localhost",
        "https://localhost/app",
        "https://localhost?x=1",
        "https://user@localhost",
        "https://localhost:notaport",
        "https://",
        "https://*.ts.net",
    ],
)
def test_invalid_origins_are_rejected_at_startup(value):
    with pytest.raises(ValidationError):
        Settings(public_origin=value)


# --- Origin check, cookie and recovery link ---------------------------------------------------


def test_every_configured_origin_works_and_nothing_else(two_origins, db):
    make_user(db, "synthetic-origins")
    for origin in (ORIGIN, TAILNET):
        c = client_at(origin)
        r = login(c, "synthetic-origins")
        assert r.status_code == 200, origin
        cookie = r.headers["set-cookie"].lower()
        # Host-only (no Domain), so it is valid on whichever name the app was opened.
        assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie
        assert "domain=" not in cookie
        assert c.post("/api/auth/logout").status_code == 204
    for origin in (
        "http://risqit.tail238367.ts.net",
        "https://risqit.tail238367.ts.net.evil.test",
        "https://evil.tail238367.ts.net",
        "https://risqit.tail238367.ts.net:8443",
        "null",
    ):
        r = login(client_at(origin), "synthetic-origins", PASSWORD)
        assert r.status_code == 403 and r.json()["detail"] == "Origen no permitido.", origin


def test_recovery_link_uses_the_origin_the_request_came_from(two_origins, db):
    _, address = user_with_email(db, "synthetic-tailnet-link")
    for origin in (TAILNET, ORIGIN):
        r = client_at(origin).post(
            "/api/auth/recovery", json={"identifier": "synthetic-tailnet-link"}
        )
        assert r.status_code == 202
    first, second = inbox(address, expected=2)
    links = {}
    for message in (first, second):
        _, token = code_and_token(message)
        links[token] = message["Text"]
    texts = list(links.values())
    assert any(f"{TAILNET}/restablecer?token=" in t for t in texts)
    assert any(f"{ORIGIN}/restablecer?token=" in t for t in texts)


def test_reset_link_falls_back_to_the_first_origin(two_origins):
    assert recovery.link_origin(None) == ORIGIN
    assert recovery.reset_link("abc") == f"{ORIGIN}/restablecer?token=abc"


# --- worker healthcheck -----------------------------------------------------------------------


def _age_beat(db, worker_type: WorkerType, seconds: int) -> None:
    db.execute(
        update(Worker)
        .where(Worker.worker_type == worker_type)
        .values(heartbeat_at=datetime.now(UTC) - timedelta(seconds=seconds))
    )
    db.commit()


def test_heartbeat_healthcheck(db):
    ok, detail = heartbeat_status(db, WorkerType.QUANTUM, 90)
    assert not ok and "sin latido" in detail
    queues.heartbeat(db, "cuantico", WorkerType.QUANTUM, datetime.now(UTC))
    assert heartbeat_status(db, WorkerType.QUANTUM, 90)[0]
    _age_beat(db, WorkerType.QUANTUM, 600)
    ok, detail = heartbeat_status(db, WorkerType.QUANTUM, 90)
    assert not ok and "último latido" in detail
    # The trainer's beat is independent of the quantum worker's.
    queues.heartbeat(db, "entrenamiento", WorkerType.TRAINING, datetime.now(UTC))
    assert heartbeat_status(db, WorkerType.TRAINING, 90)[0]
    assert not heartbeat_status(db, WorkerType.QUANTUM, 90)[0]


def test_a_stale_beat_with_a_job_in_progress_is_busy_not_dead(registry, db):
    queues.heartbeat(db, "cuantico", WorkerType.QUANTUM, datetime.now(UTC))
    _age_beat(db, WorkerType.QUANTUM, 600)
    analyst = new_client()
    make_user(db, "synthetic-busy", "Investigador")
    assert login(analyst, "synthetic-busy").status_code == 200
    body, _ = _manual(analyst)
    qsvc = _results(db, body["request_id"])[ModelType.QSVC]
    db.execute(
        update(Classification)
        .where(Classification.id == qsvc.id)
        .values(state=JobState.RUNNING, attempts=1, started_at=datetime.now(UTC))
    )
    db.commit()
    ok, detail = heartbeat_status(db, WorkerType.QUANTUM, 90)
    assert ok and "ocupado" in detail
    # A quantum job does not make the trainer look busy.
    queues.heartbeat(db, "entrenamiento", WorkerType.TRAINING, datetime.now(UTC))
    _age_beat(db, WorkerType.TRAINING, 600)
    assert not heartbeat_status(db, WorkerType.TRAINING, 90)[0]
