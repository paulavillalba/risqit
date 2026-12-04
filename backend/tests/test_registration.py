"""Contract 3.1.0 (RF-AUT-04): self-registration in its three modes, the pending login, approval
and rejection, permissions, the per-IP limit, audit and mail. Contract 4.0.0: given names and
surnames instead of a username, which RisQit assigns (surname + initial) and the approver can
edit. Mail goes to the Mailpit test container; names, passwords and addresses are synthetic."""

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


GIVEN = "Prueba"  # synthetic given name: the assigned username is <surname>p


def register(client, surname: str, email: str | None = None, **extra):
    body = {
        "given_names": GIVEN,
        "surnames": surname,
        "email": email or synthetic_address(),
        "password": PASSWORD,
        "reason": REASON,
        **extra,
    }
    return client.post("/api/auth/register", json=body)


def user(db, username: str) -> User:
    db.expire_all()
    return db.execute(select(User).where(User.username == username)).scalar_one()


def assigned(surname: str) -> str:
    """The username the rule gives a synthetic person registered with `register`."""
    return surname.lower() + "p"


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
    r = register(
        client, "  Sintética   Ana ", address, given_names=" Ana  María ", surnames="Sintética Ana"
    )
    assert r.status_code == 201
    assert r.json()["state"] == "pendiente" and r.json()["username"] is None
    assert "administrador" in r.json()["message"]
    ana = user(db, "sinteticaa")  # proposed by the rule and reserved until approval
    assert ana.state == UserState.PENDING and ana.active is False
    assert ana.must_change_password is False  # they chose their own password
    assert (ana.given_names, ana.surnames) == ("Ana María", "Sintética Ana")
    assert ana.registration_reason == REASON and ana.full_name == "Ana María Sintética Ana"
    assert ana.email == address

    # Correct credentials (with the email, the only identifier they know): told where the
    # request stands (403 + code), no session.
    c = new_client()
    r = login(c, address)
    assert r.status_code == 403
    assert r.json() == {
        "detail": "Tu cuenta está pendiente de aprobación.",
        "code": "cuenta_pendiente",
    }
    assert c.get("/api/auth/me").status_code == 401
    # Wrong credentials: the generic message, so the account's state never shows.
    r = login(c, address, "wrong-password-but-long-enough")
    assert r.status_code == 401 and r.json()["detail"] == GENERIC_LOGIN_ERROR
    motives = [e.detail["motivo"] for e in events(db, EventType.LOGIN_FAILED)]
    assert motives == ["pendiente_aprobacion", "contrasena_incorrecta"]
    # A pending account cannot recover its password either.
    client.post("/api/auth/recovery", json={"identifier": address})
    assert events(db, EventType.RECOVERY_REQUESTED)[-1].detail["motivo"] == "usuario_inactivo"


def test_open_mode_activates_with_investigador(client, db):
    set_mode(db, "abierto")
    assert client.get("/api/auth/registration").json()["mode"] == "abierto"
    address = synthetic_address()
    r = register(client, "Betosint", address)
    assert r.status_code == 201 and r.json()["state"] == "activo"
    assert r.json()["username"] == "betosintp"
    assert "betosintp" in r.json()["message"] and "correo" in r.json()["message"]
    beto = user(db, "betosintp")
    assert beto.active and beto.state == UserState.ACTIVE
    assert beto.profile.name == "Investigador" and beto.must_change_password is False
    c = new_client()
    me = login(c, "betosintp")
    assert me.status_code == 200 and me.json()["must_change_password"] is False
    assert c.get("/api/datasets").status_code == 200  # an Investigador can work right away
    assert c.get("/api/users").status_code == 403
    [event] = events(db, EventType.REGISTRATION_REQUESTED)
    assert event.detail["estado"] == "activo" and event.detail["nombrePerfil"] == "Investigador"
    # The welcome email states the username and that the email works too.
    OUTBOX.wait()
    [message] = inbox(address)
    assert "lista" in message["Subject"]
    assert "Tu usuario es: betosintp" in message["Text"]
    assert "con tu usuario (betosintp) o con tu correo" in message["Text"]


def test_open_mode_falls_back_to_pending_without_investigador(client, db):
    set_mode(db, "abierto")
    db.execute(update(Profile).where(Profile.name == "Investigador").values(active=False))
    db.commit()
    r = register(client, "Carlasint")
    assert r.status_code == 201 and r.json()["state"] == "pendiente"
    [event] = events(db, EventType.REGISTRATION_REQUESTED)
    assert event.detail["motivoModo"] == "perfil_investigador_no_disponible"


def test_closed_mode_refuses_with_403_and_audits(client, db):
    set_mode(db, "cerrado")
    assert client.get("/api/auth/registration").json()["mode"] == "cerrado"
    r = register(client, "Dorasint")
    assert r.status_code == 403 and "cerrado" in r.json()["detail"]
    assert db.execute(select(User).where(User.username == "dorasintp")).first() is None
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
    weak = register(client, "Evasint", password="corta")
    assert weak.status_code == 422 and "12" in weak.json()["detail"]
    # the policy compares with the username RisQit assigns
    same = register(client, "Evasintlarga", password="evasintlargap")
    assert same.status_code == 422
    assert same.json()["detail"] == "La contraseña no puede ser igual a tu nombre de usuario."
    assert register(client, "Evasint", reason="   ").status_code == 422
    assert register(client, "Evasint", reason="x" * 501).status_code == 422
    assert register(client, "Evasint", email="no-es-un-correo").status_code == 422
    blank = register(client, "Evasint", given_names="   ")
    assert blank.status_code == 422 and "nombre" in blank.json()["detail"]
    assert register(client, "   ").status_code == 422
    assert register(client, "Evasint", given_names="x" * 101).status_code == 422
    # the old body (a chosen username, no names) is refused: contract 4.0.0
    old = client.post(
        "/api/auth/register",
        json={
            "username": "x-sint",
            "email": synthetic_address(),
            "password": PASSWORD,
            "reason": REASON,
        },
    )
    assert old.status_code == 422
    assert db.execute(select(User).where(User.username == "evasintp")).first() is None
    reasons = {e.detail["motivo"] for e in events(db, EventType.REGISTRATION_REQUESTED)}
    assert reasons == {"datos_invalidos"}


def test_taken_email_is_409_and_namesakes_get_the_next_username(client, db):
    address = synthetic_address()
    assert register(client, "Fedesint", address).status_code == 201
    assert register(client, "Gabisint", address.upper()).status_code == 409
    # A namesake is not a conflict: the rule gives the next free username.
    assert register(client, "Fedesint").status_code == 201
    assert register(client, "Fedesint", given_names="Prueba Daniela").status_code == 201
    taken = set(db.execute(select(User.username).where(User.username.like("fedesint%"))).scalars())
    assert taken == {"fedesintp", "fedesintp2", "fedesintpd"}


def test_per_ip_rate_limit(client, db):
    ip = {"X-Real-IP": "192.0.2.10"}  # documentation range: synthetic
    for i in range(registration.MAX_PER_IP):
        body = {
            "given_names": GIVEN,
            "surnames": f"Ipsint {i}",
            "email": synthetic_address(),
            "password": PASSWORD,
        }
        r = client.post("/api/auth/register", json={**body, "reason": REASON}, headers=ip)
        assert r.status_code == 201
    r = client.post(
        "/api/auth/register",
        json={
            "given_names": GIVEN,
            "surnames": "Ipsintx",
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
            "given_names": GIVEN,
            "surnames": "Ipsinty",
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
    r = register(client, "Sintético", given_names="Hugo")
    assert r.status_code == 201
    OUTBOX.wait()
    [message] = inbox(admin_address)
    assert "Hugo Sintético pidió una cuenta" in message["Subject"]
    assert "Usuario propuesto: sinteticoh" in message["Text"]
    assert REASON in message["Text"]
    assert "/admin/usuarios?pestana=solicitudes" in message["Text"]
    sent = events(db, EventType.MAIL_SENT)
    assert [e.detail["tipo"] for e in sent] == ["solicitud_registro"]


def test_approve_with_default_profile_emails_and_audits(client, db):
    admin, _ = admin_with_email(db)
    address = synthetic_address()
    register(client, "Inesint", address)
    ines = user(db, "inesintp")
    listed = {u["username"]: u for u in admin.get("/api/users").json()}["inesintp"]
    assert listed["state"] == "pendiente" and listed["registration_reason"] == REASON
    assert (listed["given_names"], listed["surnames"]) == (GIVEN, "Inesint")

    r = admin.post(f"/api/users/{ines.id}/approve", json={})
    assert r.status_code == 200
    assert r.json()["state"] == "activo" and r.json()["active"] is True
    assert r.json()["profile"]["name"] == "Investigador"
    assert login(new_client(), "inesintp").status_code == 200
    assert login(new_client(), address).status_code == 200  # the email works too
    OUTBOX.wait()
    [message] = inbox(address)
    assert "aprobada" in message["Subject"] and "Investigador" in message["Text"]
    assert "Tu usuario es: inesintp" in message["Text"]
    assert f"con tu usuario (inesintp) o con tu correo ({address})" in message["Text"]
    [event] = events(db, EventType.REGISTRATION_APPROVED)
    assert event.detail["idUsuario"] == ines.id and event.detail["nombrePerfil"] == "Investigador"
    assert event.detail["estadoAnterior"] == "pendiente"
    # already approved
    assert admin.post(f"/api/users/{ines.id}/approve", json={}).status_code == 409
    assert admin.post(f"/api/users/{ines.id}/reject", json={}).status_code == 409


def test_approve_with_a_chosen_profile(client, db):
    admin = logged_in(db, "synthetic-admin")
    register(client, "Juansint")
    juan = user(db, "juansintp")
    lector = db.execute(select(Profile.id).where(Profile.name == "Lector")).scalar_one()
    r = admin.post(f"/api/users/{juan.id}/approve", json={"profile_id": lector})
    assert r.status_code == 200 and r.json()["profile"]["name"] == "Lector"
    assert admin.post("/api/users/999999/approve", json={}).status_code == 404


def test_reject_with_reason_emails_and_keeps_the_account(client, db):
    admin = logged_in(db, "synthetic-admin")
    address = synthetic_address()
    register(client, "Katisint", address)
    kati = user(db, "katisintp")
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
        "nombreUsuario": "katisintp",
        "motivo": "Sin datos suficientes.",
    }
    r = login(new_client(), address)
    assert r.status_code == 403 and r.json()["code"] == "cuenta_rechazada"
    # the email stays reserved, it cannot be switched on by hand, it can still be approved
    assert register(client, "Otrasint", address).status_code == 409
    assert admin.patch(f"/api/users/{kati.id}", json={"active": True}).status_code == 409
    assert admin.post(f"/api/users/{kati.id}/reject", json={}).status_code == 409
    again = admin.post(f"/api/users/{kati.id}/approve", json={})
    assert again.status_code == 200 and again.json()["rejection_reason"] is None
    assert login(new_client(), "katisintp").status_code == 200


def test_reject_without_reason(client, db):
    admin = logged_in(db, "synthetic-admin")
    register(client, "Lalosint")
    lalo = user(db, "lalosintp")
    r = admin.post(f"/api/users/{lalo.id}/reject", json={})
    assert r.status_code == 200 and r.json()["rejection_reason"] is None


@pytest.mark.parametrize("profile", ["Investigador", "Lector"])
def test_approval_needs_gestionar_usuarios(client, db, profile):
    register(client, "Morasint")
    mora = user(db, "morasintp")
    other = logged_in(db, "synthetic-other", profile)
    assert Permission.MANAGE_USERS.value not in other.get("/api/auth/me").json()["permissions"]
    assert other.post(f"/api/users/{mora.id}/approve", json={}).status_code == 403
    assert other.post(f"/api/users/{mora.id}/reject", json={}).status_code == 403
    assert user(db, "morasintp").state == UserState.PENDING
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
    register(client, "Nicosint")
    nico = user(db, "nicosintp")
    admin_profile = db.execute(
        select(Profile.id).where(Profile.name == "Administrador")
    ).scalar_one()
    r = gestor.post(f"/api/users/{nico.id}/approve", json={"profile_id": admin_profile})
    assert r.status_code == 403
    assert user(db, "nicosintp").state == UserState.PENDING


def test_admin_created_users_keep_working_as_before(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    r = admin.post(
        "/api/users",
        json={
            "username": "synthetic-olga",
            "given_names": "Olga",
            "surnames": "Sintética",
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
    register(client, "Piasint")
    pia = user(db, "piasintp")
    r = admin.patch(f"/api/users/{pia.id}", json={"active": True})
    assert r.status_code == 409 and "Solicitudes" in r.json()["detail"]


# --- contract 4.0.0: the assigned username -------------------------------------------------


def test_approver_sees_and_can_edit_the_proposed_username(client, db):
    admin, _ = admin_with_email(db)
    address = synthetic_address()
    register(client, "Villalba García", address, given_names="Paula Daniela")
    request = user(db, "villalbap")
    # A namesake already approved: the proposal skips the taken name, but never counts the
    # request's own reserved one.
    suggestion = admin.get(
        "/api/users/username-suggestion",
        params={
            "given_names": "Paula Daniela",
            "surnames": "Villalba García",
            "exclude_id": request.id,
        },
    )
    assert suggestion.status_code == 200 and suggestion.json() == {"username": "villalbap"}
    other = admin.get(
        "/api/users/username-suggestion",
        params={"given_names": "Paula Daniela", "surnames": "Villalba García"},
    )
    assert other.json() == {"username": "villalbapd"}
    # Live checks: format and uniqueness (its own name is fine).
    check = lambda name, **kw: admin.get(  # noqa: E731
        "/api/users/username-check", params={"username": name, **kw}
    ).json()
    assert check("villalbap", exclude_id=request.id)["ok"] is True
    taken = check("villalbap")
    assert taken["ok"] is False and "en uso" in taken["message"]
    bad = check("Con Espacios")
    assert bad["ok"] is False and "3 y 50" in bad["message"]
    assert check(" Pvillalba ")["username"] == "pvillalba"
    # Approve with an edited name: format and uniqueness are checked again.
    assert admin.post(f"/api/users/{request.id}/approve", json={"username": "x"}).status_code == 422
    make_user(db, "ocupado-sint")
    r = admin.post(f"/api/users/{request.id}/approve", json={"username": "ocupado-sint"})
    assert r.status_code == 409
    r = admin.post(f"/api/users/{request.id}/approve", json={"username": " PVillalba "})
    assert r.status_code == 200 and r.json()["username"] == "pvillalba"
    [event] = events(db, EventType.REGISTRATION_APPROVED)
    assert event.detail["nombreUsuario"] == "pvillalba"
    assert event.detail["nombreUsuarioAnterior"] == "villalbap"
    OUTBOX.wait()
    [message] = inbox(address)
    assert "Tu usuario es: pvillalba" in message["Text"]
    assert "pvillalba" in message["HTML"]
    assert login(new_client(), "pvillalba").status_code == 200
    assert login(new_client(), "villalbap").status_code == 401


def test_suggestion_and_check_need_gestionar_usuarios(client, db):
    reader = logged_in(db, "synthetic-reader", "Lector")
    params = {"given_names": "Ana", "surnames": "Sintética"}
    assert reader.get("/api/users/username-suggestion", params=params).status_code == 403
    assert reader.get("/api/users/username-check", params={"username": "x"}).status_code == 403
    admin = logged_in(db, "synthetic-admin")
    bad = admin.get("/api/users/username-suggestion", params={"given_names": " ", "surnames": "X"})
    assert bad.status_code == 422


def test_admin_created_users_need_given_names_and_surnames(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    profile = db.execute(select(Profile.id).where(Profile.name == "Lector")).scalar_one()
    body = {
        "username": "sint-sin-nombre",
        "password": PASSWORD,
        "profile_id": profile,
        "email": synthetic_address(),
    }
    assert admin.post("/api/users", json=body).status_code == 422
    blank = admin.post("/api/users", json={**body, "given_names": "Ana", "surnames": "  "})
    assert blank.status_code == 422 and "apellido" in blank.json()["detail"]
    ok = admin.post("/api/users", json={**body, "given_names": "Ana", "surnames": "Sint"})
    assert ok.status_code == 201
    assert ok.json()["full_name"] == "Ana Sint" and ok.json()["surnames"] == "Sint"
    # names can be changed, never cleared
    uid = ok.json()["id"]
    assert admin.patch(f"/api/users/{uid}", json={"surnames": ""}).status_code == 422
    r = admin.patch(f"/api/users/{uid}", json={"given_names": "Ana María"})
    assert r.status_code == 200 and r.json()["full_name"] == "Ana María Sint"
