"""Contract 3.1.0 (RF-AUT-04): self-registration in its three modes, the pending login, approval
and rejection, permissions, the per-IP limit, audit and mail. Mail goes to the Mailpit test
container; users, passwords and addresses are synthetic."""

import pytest
from sqlalchemy import select, update

from app.db.enums import EventType, Permission, SettingKey, UserState
from app.db.models import Profile, Setting, User
from app.security.constants import GENERIC_LOGIN_ERROR
from app.services import registration
from app.services.mail import OUTBOX
from tests.conftest import PASSWORD, logged_in, login, make_user, new_client
from tests.test_recovery_mail import events, inbox, synthetic_address

REASON = "Comparar clasificadores para un trabajo práctico (texto sintético)."


def set_mode(db, mode: str) -> None:
    db.execute(
        update(Setting).where(Setting.key == SettingKey.REGISTRATION_MODE).values(value=mode)
    )
    db.commit()


def register(client, username: str, email: str | None = None, **extra):
    body = {
        "username": username,
        "email": email or synthetic_address(),
        "password": PASSWORD,
        "reason": REASON,
        **extra,
    }
    return client.post("/api/auth/register", json=body)


def user(db, username: str) -> User:
    db.expire_all()
    return db.execute(select(User).where(User.username == username)).scalar_one()


def admin_with_email(db, username: str = "synthetic-admin"):
    client = logged_in(db, username)
    address = synthetic_address()
    db.execute(update(User).where(User.username == username).values(email=address))
    db.commit()
    return client, address


# --- modes ------------------------------------------------------------------------------------


def test_default_mode_is_with_approval_and_public(client, db):
    r = client.get("/api/auth/registration")
    assert r.status_code == 200 and r.json() == {"mode": "con_aprobacion", "google": False}
    assert registration.current_mode(db).value == "con_aprobacion"


def test_with_approval_creates_a_pending_account_that_cannot_log_in(client, db):
    address = synthetic_address()
    r = register(client, "Synthetic-Ana", address, full_name="  Ana   Sintética ")
    assert r.status_code == 201
    assert r.json()["state"] == "pendiente"
    assert "administrador" in r.json()["message"]
    ana = user(db, "synthetic-ana")  # normalized like an admin-created username
    assert ana.state == UserState.PENDING and ana.active is False
    assert ana.must_change_password is False  # they chose their own password
    assert ana.registration_reason == REASON and ana.full_name == "Ana Sintética"
    assert ana.email == address

    # Correct credentials: told where the request stands (403 + code), no session.
    c = new_client()
    r = login(c, "synthetic-ana")
    assert r.status_code == 403
    assert r.json() == {
        "detail": "Tu cuenta está pendiente de aprobación.",
        "code": "cuenta_pendiente",
    }
    assert c.get("/api/auth/me").status_code == 401
    # Wrong credentials: the generic message, so the account's state never shows.
    r = login(c, "synthetic-ana", "wrong-password-but-long-enough")
    assert r.status_code == 401 and r.json()["detail"] == GENERIC_LOGIN_ERROR
    motives = [e.detail["motivo"] for e in events(db, EventType.LOGIN_FAILED)]
    assert motives == ["pendiente_aprobacion", "contrasena_incorrecta"]
    # A pending account cannot recover its password either.
    client.post("/api/auth/recovery", json={"identifier": "synthetic-ana"})
    assert events(db, EventType.RECOVERY_REQUESTED)[-1].detail["motivo"] == "usuario_inactivo"


def test_open_mode_activates_with_investigador(client, db):
    set_mode(db, "abierto")
    assert client.get("/api/auth/registration").json()["mode"] == "abierto"
    r = register(client, "synthetic-beto")
    assert r.status_code == 201 and r.json()["state"] == "activo"
    beto = user(db, "synthetic-beto")
    assert beto.active and beto.state == UserState.ACTIVE
    assert beto.profile.name == "Investigador" and beto.must_change_password is False
    c = new_client()
    me = login(c, "synthetic-beto")
    assert me.status_code == 200 and me.json()["must_change_password"] is False
    assert c.get("/api/datasets").status_code == 200  # an Investigador can work right away
    assert c.get("/api/users").status_code == 403
    [event] = events(db, EventType.REGISTRATION_REQUESTED)
    assert event.detail["estado"] == "activo" and event.detail["nombrePerfil"] == "Investigador"


def test_open_mode_falls_back_to_pending_without_investigador(client, db):
    set_mode(db, "abierto")
    db.execute(update(Profile).where(Profile.name == "Investigador").values(active=False))
    db.commit()
    r = register(client, "synthetic-carla")
    assert r.status_code == 201 and r.json()["state"] == "pendiente"
    [event] = events(db, EventType.REGISTRATION_REQUESTED)
    assert event.detail["motivoModo"] == "perfil_investigador_no_disponible"


def test_closed_mode_refuses_with_403_and_audits(client, db):
    set_mode(db, "cerrado")
    assert client.get("/api/auth/registration").json()["mode"] == "cerrado"
    r = register(client, "synthetic-dora")
    assert r.status_code == 403 and "cerrado" in r.json()["detail"]
    assert db.execute(select(User).where(User.username == "synthetic-dora")).first() is None
    [event] = events(db, EventType.REGISTRATION_REQUESTED)
    assert event.detail["exito"] is False and event.detail["motivo"] == "registro_cerrado"


def test_the_mode_is_a_validated_setting(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    key = SettingKey.REGISTRATION_MODE.value
    assert admin.put("/api/config/settings", json={"key": key, "value": "libre"}).status_code == 422
    assert admin.put("/api/config/settings", json={"key": key, "value": 1}).status_code == 422
    r = admin.put("/api/config/settings", json={"key": key, "value": "cerrado"})
    assert r.status_code == 200 and r.json()["value"] == "cerrado"
    # Numeric settings still refuse strings.
    numeric = {"key": "entrenamientos_maximos_usuario", "value": "3"}
    assert admin.put("/api/config/settings", json=numeric).status_code == 422
    [change] = events(db, EventType.SETTING_CHANGED)
    assert change.detail == {"clave": key, "antes": "con_aprobacion", "despues": "cerrado"}
    listed = {s["key"]: s["value"] for s in admin.get("/api/config/settings").json()}
    assert listed[key] == "cerrado"


# --- validation -------------------------------------------------------------------------------


def test_same_password_policy_and_required_fields(client, db):
    weak = register(client, "synthetic-eva", password="corta")
    assert weak.status_code == 422 and "12" in weak.json()["detail"]
    same = register(client, "synthetic-eva-long-name", password="synthetic-eva-long-name")
    assert same.status_code == 422
    assert register(client, "synthetic-eva", reason="   ").status_code == 422
    assert register(client, "synthetic-eva", reason="x" * 501).status_code == 422
    assert register(client, "synthetic-eva", email="no-es-un-correo").status_code == 422
    assert register(client, "a").status_code == 422
    assert db.execute(select(User).where(User.username == "synthetic-eva")).first() is None
    reasons = {e.detail["motivo"] for e in events(db, EventType.REGISTRATION_REQUESTED)}
    assert reasons == {"datos_invalidos"}


def test_taken_username_or_email_is_409(client, db):
    address = synthetic_address()
    assert register(client, "synthetic-fede", address).status_code == 201
    assert register(client, "synthetic-fede").status_code == 409
    assert register(client, "synthetic-gabi", address.upper()).status_code == 409


def test_per_ip_rate_limit(client, db):
    ip = {"X-Real-IP": "192.0.2.10"}  # documentation range: synthetic
    for i in range(registration.MAX_PER_IP):
        body = {"username": f"synthetic-ip{i}", "email": synthetic_address(), "password": PASSWORD}
        r = client.post("/api/auth/register", json={**body, "reason": REASON}, headers=ip)
        assert r.status_code == 201
    r = client.post(
        "/api/auth/register",
        json={
            "username": "synthetic-ip-x",
            "email": synthetic_address(),
            "password": PASSWORD,
            "reason": REASON,
        },
        headers=ip,
    )
    assert r.status_code == 429
    # another address is not affected
    other = client.post(
        "/api/auth/register",
        json={
            "username": "synthetic-ip-y",
            "email": synthetic_address(),
            "password": PASSWORD,
            "reason": REASON,
        },
        headers={"X-Real-IP": "192.0.2.11"},
    )
    assert other.status_code == 201
    assert events(db, EventType.REGISTRATION_REQUESTED)[-2].detail["motivo"] == "limite_ip"


# --- approval ---------------------------------------------------------------------------------


def test_admins_are_emailed_when_a_request_arrives(client, db):
    _, admin_address = admin_with_email(db)
    make_user(db, "synthetic-reader", "Lector")  # cannot manage users: not emailed
    no_mail_admin = make_user(db, "synthetic-admin-sin-correo")
    assert no_mail_admin.email is None
    assert register(client, "synthetic-hugo", full_name="Hugo Sintético").status_code == 201
    OUTBOX.wait()
    [message] = inbox(admin_address)
    assert "synthetic-hugo pidió una cuenta" in message["Subject"]
    assert REASON in message["Text"]
    assert "/admin/usuarios?pestana=solicitudes" in message["Text"]
    sent = events(db, EventType.MAIL_SENT)
    assert [e.detail["tipo"] for e in sent] == ["solicitud_registro"]


def test_approve_with_default_profile_emails_and_audits(client, db):
    admin, _ = admin_with_email(db)
    address = synthetic_address()
    register(client, "synthetic-ines", address)
    ines = user(db, "synthetic-ines")
    listed = {u["username"]: u for u in admin.get("/api/users").json()}["synthetic-ines"]
    assert listed["state"] == "pendiente" and listed["registration_reason"] == REASON

    r = admin.post(f"/api/users/{ines.id}/approve", json={})
    assert r.status_code == 200
    assert r.json()["state"] == "activo" and r.json()["active"] is True
    assert r.json()["profile"]["name"] == "Investigador"
    assert login(new_client(), "synthetic-ines").status_code == 200
    OUTBOX.wait()
    [message] = inbox(address)
    assert "aprobada" in message["Subject"] and "Investigador" in message["Text"]
    [event] = events(db, EventType.REGISTRATION_APPROVED)
    assert event.detail["idUsuario"] == ines.id and event.detail["nombrePerfil"] == "Investigador"
    assert event.detail["estadoAnterior"] == "pendiente"
    # already approved
    assert admin.post(f"/api/users/{ines.id}/approve", json={}).status_code == 409
    assert admin.post(f"/api/users/{ines.id}/reject", json={}).status_code == 409


def test_approve_with_a_chosen_profile(client, db):
    admin = logged_in(db, "synthetic-admin")
    register(client, "synthetic-juan")
    juan = user(db, "synthetic-juan")
    lector = db.execute(select(Profile.id).where(Profile.name == "Lector")).scalar_one()
    r = admin.post(f"/api/users/{juan.id}/approve", json={"profile_id": lector})
    assert r.status_code == 200 and r.json()["profile"]["name"] == "Lector"
    assert admin.post("/api/users/999999/approve", json={}).status_code == 404


def test_reject_with_reason_emails_and_keeps_the_account(client, db):
    admin = logged_in(db, "synthetic-admin")
    address = synthetic_address()
    register(client, "synthetic-kati", address)
    kati = user(db, "synthetic-kati")
    too_long = admin.post(f"/api/users/{kati.id}/reject", json={"reason": "x" * 501})
    assert too_long.status_code == 422
    r = admin.post(f"/api/users/{kati.id}/reject", json={"reason": " Sin  datos suficientes. "})
    assert r.status_code == 200
    assert r.json()["state"] == "rechazado"
    assert r.json()["rejection_reason"] == "Sin datos suficientes."
    OUTBOX.wait()
    [message] = inbox(address)
    assert "no fue aprobada" in message["Subject"]
    assert "Sin datos suficientes." in message["Text"]
    [event] = events(db, EventType.REGISTRATION_REJECTED)
    assert event.detail == {
        "idUsuario": kati.id,
        "nombreUsuario": "synthetic-kati",
        "motivo": "Sin datos suficientes.",
    }
    r = login(new_client(), "synthetic-kati")
    assert r.status_code == 403 and r.json()["code"] == "cuenta_rechazada"
    # the name stays reserved, it cannot be switched on by hand, it can still be approved
    assert register(client, "synthetic-kati").status_code == 409
    assert admin.patch(f"/api/users/{kati.id}", json={"active": True}).status_code == 409
    assert admin.post(f"/api/users/{kati.id}/reject", json={}).status_code == 409
    again = admin.post(f"/api/users/{kati.id}/approve", json={})
    assert again.status_code == 200 and again.json()["rejection_reason"] is None
    assert login(new_client(), "synthetic-kati").status_code == 200


def test_reject_without_reason(client, db):
    admin = logged_in(db, "synthetic-admin")
    register(client, "synthetic-lalo")
    lalo = user(db, "synthetic-lalo")
    r = admin.post(f"/api/users/{lalo.id}/reject", json={})
    assert r.status_code == 200 and r.json()["rejection_reason"] is None


@pytest.mark.parametrize("profile", ["Investigador", "Lector"])
def test_approval_needs_gestionar_usuarios(client, db, profile):
    register(client, "synthetic-mora")
    mora = user(db, "synthetic-mora")
    other = logged_in(db, "synthetic-other", profile)
    assert Permission.MANAGE_USERS.value not in other.get("/api/auth/me").json()["permissions"]
    assert other.post(f"/api/users/{mora.id}/approve", json={}).status_code == 403
    assert other.post(f"/api/users/{mora.id}/reject", json={}).status_code == 403
    assert user(db, "synthetic-mora").state == UserState.PENDING
    denied = events(db, EventType.ACCESS_DENIED)
    assert {e.detail["ruta"] for e in denied} == {
        f"/api/users/{mora.id}/approve",
        f"/api/users/{mora.id}/reject",
    }


def test_no_privilege_escalation_on_approval(client, db):
    """A user manager without every permission cannot approve someone as Administrador."""
    admin = logged_in(db, "synthetic-admin")
    r = admin.post(
        "/api/profiles",
        json={"name": "Gestor sintético", "permissions": ["gestionar_usuarios"]},
    )
    assert r.status_code == 201, r.text
    gestor = logged_in(db, "synthetic-gestor", "Gestor sintético")
    register(client, "synthetic-nico")
    nico = user(db, "synthetic-nico")
    admin_profile = db.execute(
        select(Profile.id).where(Profile.name == "Administrador")
    ).scalar_one()
    r = gestor.post(f"/api/users/{nico.id}/approve", json={"profile_id": admin_profile})
    assert r.status_code == 403
    assert user(db, "synthetic-nico").state == UserState.PENDING


def test_admin_created_users_keep_working_as_before(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    r = admin.post(
        "/api/users",
        json={
            "username": "synthetic-olga",
            "password": PASSWORD,
            "profile_id": db.execute(
                select(Profile.id).where(Profile.name == "Investigador")
            ).scalar_one(),
            "email": synthetic_address(),
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["state"] == "activo" and body["must_change_password"] is True
    assert body["registration_reason"] is None
    assert events(db, EventType.REGISTRATION_REQUESTED) == []


def test_pending_accounts_cannot_be_switched_on_by_hand(client, db):
    admin = logged_in(db, "synthetic-admin")
    register(client, "synthetic-pia")
    pia = user(db, "synthetic-pia")
    r = admin.patch(f"/api/users/{pia.id}", json={"active": True})
    assert r.status_code == 409 and "Solicitudes" in r.json()["detail"]
