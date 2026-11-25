"""Testing round of 25/11 (contract 2.6.0): unlock from Usuarios, and the simulation rate limit
(label, input and backend all use the configurable maximum, 20 by default). Synthetic users."""

from sqlalchemy import select

from app.db.enums import EventType
from app.db.models import AuditEvent, User
from app.services.simulation import SIMULATOR
from tests.conftest import PASSWORD, logged_in, login, make_user, new_client


def events(db, kind: EventType) -> list[AuditEvent]:
    db.expire_all()
    return list(db.execute(select(AuditEvent).where(AuditEvent.event_type == kind)).scalars().all())


def lock(username: str) -> None:
    c = new_client()
    for _ in range(5):
        assert login(c, username, "contrasena-equivocada").status_code == 401


def test_administrator_unlocks_a_locked_account_and_it_is_audited(db):
    admin = logged_in(db, "synthetic-admin")
    target = make_user(db, "synthetic-locked", "Analista")
    assert admin.post(f"/api/users/{target.id}/unlock").status_code == 409  # not locked
    lock("synthetic-locked")
    assert login(new_client(), "synthetic-locked").status_code == 401  # even with the password
    listed = {u["username"]: u for u in admin.get("/api/users").json()}
    assert listed["synthetic-locked"]["locked_until"] is not None

    r = admin.post(f"/api/users/{target.id}/unlock")
    assert r.status_code == 200 and r.json()["locked_until"] is None
    db.expire_all()
    user = db.get(User, target.id)
    assert user.locked_until is None and user.failed_attempts == 0
    [event] = events(db, EventType.USER_UNLOCKED)
    assert (
        event.detail["idUsuario"] == target.id
        and event.detail["nombreUsuario"] == "synthetic-locked"
    )
    assert event.detail["bloqueadoHasta"]
    assert login(new_client(), "synthetic-locked", PASSWORD).status_code == 200
    assert admin.post(f"/api/users/{target.id}/unlock").status_code == 409
    assert admin.post("/api/users/999999/unlock").status_code == 404


def test_the_counter_restarts_after_an_unlock(db):
    admin = logged_in(db, "synthetic-admin")
    target = make_user(db, "synthetic-again", "Analista")
    lock("synthetic-again")
    admin.post(f"/api/users/{target.id}/unlock")
    c = new_client()
    for _ in range(4):  # four new failures do not lock it again
        login(c, "synthetic-again", "contrasena-equivocada")
    assert login(c, "synthetic-again").status_code == 200


def test_only_user_managers_can_unlock(db):
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    target = make_user(db, "synthetic-other", "Analista")
    lock("synthetic-other")
    assert analyst.post(f"/api/users/{target.id}/unlock").status_code == 403
    db.expire_all()
    assert db.get(User, target.id).locked_until is not None


def test_simulation_rate_follows_the_configured_maximum(registry, db):
    admin = logged_in(db, "synthetic-admin")
    analyst = logged_in(db, "synthetic-analyst", "Analista")
    status = analyst.get("/api/simulation").json()
    assert status["max_rate"] == 20  # the default the label shows ("1 a 20")
    assert (
        analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 21}).status_code
        == 422
    )
    assert (
        analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 0}).status_code
        == 422
    )
    # An administrator can raise it (1 to 50); the label and the backend follow.
    bad = admin.put("/api/config/settings", json={"key": "simulacion_tasa_maxima", "value": 51})
    assert bad.status_code == 422
    ok = admin.put("/api/config/settings", json={"key": "simulacion_tasa_maxima", "value": 30})
    assert ok.status_code == 200
    assert analyst.get("/api/simulation").json()["max_rate"] == 30
    r = analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 30})
    assert r.status_code == 200
    analyst.post("/api/simulation/stop")
    assert not SIMULATOR.state.running
    assert (
        analyst.post("/api/simulation/start", json={"task": "binaria", "rate": 31}).status_code
        == 422
    )
