"""Contract 2.5.0: forced password change after an administrator sets the password."""

from sqlalchemy import select

from app.api.deps import PASSWORD_CHANGE_REQUIRED
from app.cli.__main__ import create_admin
from app.db.enums import EventType
from app.db.models import AuditEvent, Profile, User
from tests.conftest import PASSWORD, logged_in, login, make_user, new_client
from tests.test_recovery_mail import code_and_token, inbox, synthetic_address

INITIAL = "frase inicial sintetica 01"
CHOSEN = "frase elegida sintetica 02"


def _events(db, kind: EventType) -> list[AuditEvent]:
    db.expire_all()
    return list(db.execute(select(AuditEvent).where(AuditEvent.event_type == kind)).scalars().all())


def _created_by_admin(db, admin, username: str, profile: str = "Investigador") -> int:
    pid = db.execute(select(Profile.id).where(Profile.name == profile)).scalar_one()
    r = admin.post(
        "/api/users",
        json={
            "given_names": "Prueba",
            "surnames": "Sintética",
            "username": username,
            "password": INITIAL,
            "profile_id": pid,
            "email": synthetic_address(),
        },
    )
    assert r.status_code == 201 and r.json()["must_change_password"] is True
    return r.json()["id"]


def _flag(db, uid: int) -> bool:
    db.expire_all()
    return db.get(User, uid).must_change_password


def test_created_user_must_change_and_the_change_clears_the_flag(db):
    admin = logged_in(db, "synthetic-admin")
    uid = _created_by_admin(db, admin, "synthetic-nueva")
    other = new_client()
    assert login(other, "synthetic-nueva", INITIAL).json()["must_change_password"] is True
    user = new_client()
    me = login(user, "synthetic-nueva", INITIAL).json()
    assert me["must_change_password"] is True

    # Blocked with the specific code, and audited.
    r = user.get("/api/history")
    assert r.status_code == 403
    assert r.json() == {
        "detail": "Tenés que elegir tu contraseña antes de seguir.",
        "code": PASSWORD_CHANGE_REQUIRED,
    }
    assert any(
        e.detail.get("motivo") == PASSWORD_CHANGE_REQUIRED
        for e in _events(db, EventType.ACCESS_DENIED)
    )
    assert user.patch("/api/auth/me", json={"given_names": "X"}).status_code == 403

    # Same password, a common one or the username: rejected; the flag stays.
    for bad in (INITIAL, "qwerty123456", "synthetic-nueva"):
        r = user.post("/api/auth/password", json={"current_password": INITIAL, "new_password": bad})
        assert r.status_code == 422, bad
    assert _flag(db, uid)

    r = user.post("/api/auth/password", json={"current_password": INITIAL, "new_password": CHOSEN})
    assert r.status_code == 204
    assert not _flag(db, uid)
    assert user.get("/api/auth/me").json()["must_change_password"] is False
    assert user.get("/api/history").status_code == 200
    assert other.get("/api/auth/me").status_code == 401  # other sessions revoked
    forced = _events(db, EventType.FORCED_PASSWORD_CHANGE)
    assert [e.user_id for e in forced] == [uid]
    assert not [e for e in _events(db, EventType.PASSWORD_CHANGED) if e.user_id == uid]


def test_admin_reset_sets_the_flag_again_and_my_account_change_does_not(db):
    admin = logged_in(db, "synthetic-admin")
    user = make_user(db, "synthetic-analista", "Investigador")
    c = new_client()
    login(c, "synthetic-analista")
    # Change from "Mi cuenta": no flag, ordinary audit event.
    r = c.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": CHOSEN})
    assert r.status_code == 204 and not _flag(db, user.id)
    assert [e.user_id for e in _events(db, EventType.PASSWORD_CHANGED)] == [user.id]
    # Reset by an administrator: flag set, sessions revoked.
    assert admin.patch(f"/api/users/{user.id}", json={"password": INITIAL}).status_code == 200
    assert _flag(db, user.id)
    assert c.get("/api/auth/me").status_code == 401
    c2 = new_client()
    assert login(c2, "synthetic-analista", INITIAL).json()["must_change_password"] is True
    assert c2.get("/api/history").json()["code"] == PASSWORD_CHANGE_REQUIRED
    # Other admin edits (name, email, profile) do not touch the flag.
    admin.patch(f"/api/users/{user.id}", json={"password": INITIAL})
    admin.patch(f"/api/users/{user.id}", json={"given_names": "Otra"})
    assert _flag(db, user.id)


def test_email_recovery_never_sets_the_flag_and_clears_a_pending_one(client, db):
    admin = logged_in(db, "synthetic-admin")
    uid = _created_by_admin(db, admin, "synthetic-olvido")
    address = db.get(User, uid).email
    assert client.post("/api/auth/recovery", json={"identifier": address}).status_code == 202
    code, _ = code_and_token(inbox(address)[0])
    r = client.post(
        "/api/auth/reset",
        json={"identifier": "synthetic-olvido", "code": code, "new_password": CHOSEN},
    )
    assert r.status_code == 204
    assert not _flag(db, uid)  # the user chose it: nothing left to force
    c = new_client()
    assert login(c, "synthetic-olvido", CHOSEN).json()["must_change_password"] is False
    assert c.get("/api/history").status_code == 200


def test_cli_first_admin_chooses_their_own_password(db):
    user = create_admin(db, "synthetic-root", "frase raiz sintetica 03")
    assert user.must_change_password is False


def test_logout_is_allowed_while_the_change_is_pending(db):
    admin = logged_in(db, "synthetic-admin")
    _created_by_admin(db, admin, "synthetic-sale")
    c = new_client()
    login(c, "synthetic-sale", INITIAL)
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_users_list_shows_the_pending_change(db):
    admin = logged_in(db, "synthetic-admin")
    uid = _created_by_admin(db, admin, "synthetic-lista")
    row = next(u for u in admin.get("/api/users").json() if u["id"] == uid)
    assert row["must_change_password"] is True and row["email"]
