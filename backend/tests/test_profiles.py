"""Profile management, user management and the "last profile manager" guard rail (P29)."""

import threading

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

from app.db.enums import EventType, Permission
from app.db.models import AuditEvent, Profile, User
from app.services.guard import LAST_MANAGER_MESSAGE
from tests.conftest import PASSWORD, logged_in, login, make_user, new_client


def profile_id(db, name: str) -> int:
    return db.execute(select(Profile.id).where(Profile.name == name)).scalar_one()


def event_types(db) -> list[str]:
    db.expire_all()
    return [
        e.event_type.value for e in db.execute(select(AuditEvent).order_by(AuditEvent.id)).scalars()
    ]


# --- profiles -------------------------------------------------------------------------------


def test_create_edit_and_deactivate_a_profile_with_audit(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    r = admin.post(
        "/api/profiles",
        json={
            "name": "  Operador   nocturno ",
            "description": "Sintético",
            "permissions": ["ver_panel"],
        },
    )
    assert r.status_code == 201
    created = r.json()
    assert created["name"] == "Operador nocturno" and created["permissions"] == ["ver_panel"]
    pid = created["id"]

    r = admin.patch(
        f"/api/profiles/{pid}",
        json={"name": "Operador", "permissions": ["ver_panel", "ver_historial"]},
    )
    assert r.status_code == 200
    assert r.json()["permissions"] == ["ver_historial", "ver_panel"]
    assert admin.patch(f"/api/profiles/{pid}", json={"active": False}).json()["active"] is False

    types = event_types(db)
    for expected in (
        "alta_perfil",
        "modificacion_perfil",
        "cambio_permisos_perfil",
        "desactivacion_perfil",
    ):
        assert expected in types
    change = db.execute(
        select(AuditEvent).where(AuditEvent.event_type == EventType.PROFILE_PERMISSIONS_CHANGED)
    ).scalar_one()
    assert change.detail["agregados"] == ["ver_historial"] and change.detail["quitados"] == []


def test_profile_names_are_unique_case_insensitively(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    assert admin.post("/api/profiles", json={"name": "investigador"}).status_code == 409
    assert (
        admin.patch(
            f"/api/profiles/{profile_id(db, 'Lector')}", json={"name": "INVESTIGADOR"}
        ).status_code
        == 409
    )


def test_unknown_permission_code_is_rejected(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    r = admin.post("/api/profiles", json={"name": "X", "permissions": ["borrar_todo"]})
    assert r.status_code == 422


def test_permission_catalog_is_listed(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    codes = [p["code"] for p in admin.get("/api/permissions").json()]
    assert len(codes) == len(Permission) == 13 and "gestionar_perfiles" in codes


# --- users ----------------------------------------------------------------------------------


def test_names_are_required_editable_and_audited(db_url, db):
    """Contract 4.0.0 (before: 2.3.0 optional full name): given names and surnames, set by an
    admin or by the user, never cleared; changes audited; full_name is derived."""
    admin = logged_in(db, "synthetic-admin")
    analyst_profile = profile_id(db, "Investigador")
    created = admin.post(
        "/api/users",
        json={
            "username": "synthetic.named",
            "password": PASSWORD,
            "profile_id": analyst_profile,
            "given_names": "  Ana  ",
            "surnames": " Sintética   Prueba ",
            "email": "synthetic.named@example.test",
        },
    ).json()
    # trimmed, inner spaces collapsed
    assert (created["given_names"], created["surnames"]) == ("Ana", "Sintética Prueba")
    assert created["full_name"] == "Ana Sintética Prueba"
    uid = created["id"]
    # omitted → unchanged; another field changes without touching it
    r = admin.patch(f"/api/users/{uid}", json={"active": True}).json()
    assert r["full_name"] == "Ana Sintética Prueba"
    r = admin.patch(f"/api/users/{uid}", json={"given_names": "Ana María"}).json()
    assert r["full_name"] == "Ana María Sintética Prueba"
    assert admin.patch(f"/api/users/{uid}", json={"given_names": "x" * 101}).status_code == 422
    assert admin.patch(f"/api/users/{uid}", json={"surnames": "a\tb\x07"}).status_code == 422
    assert admin.patch(f"/api/users/{uid}", json={"surnames": "  "}).status_code == 422

    # the user edits their own name in "Mi cuenta"; the menu reads it from /api/auth/me
    # (after choosing their own password: an admin-created account must change it first)
    me = new_client()
    assert login(me, "synthetic.named").status_code == 200
    assert me.patch("/api/auth/me", json={"surnames": "S."}).status_code == 403
    changed = {"current_password": PASSWORD, "new_password": "frase propia sintetica 9"}
    assert me.post("/api/auth/password", json=changed).status_code == 204
    assert me.get("/api/auth/me").json()["full_name"] == "Ana María Sintética Prueba"
    assert me.patch("/api/auth/me", json={"surnames": "S."}).json()["full_name"] == "Ana María S."
    assert me.patch("/api/auth/me", json={"given_names": ""}).status_code == 422  # never cleared
    current = me.get("/api/auth/me").json()
    assert current["full_name"] == "Ana María S." and current["name_missing"] is False
    events = (
        db.execute(
            select(AuditEvent)
            .where(AuditEvent.event_type == EventType.USER_UPDATED)
            .order_by(AuditEvent.id)
        )
        .scalars()
        .all()
    )
    changes = [c for e in events for k, c in e.detail["cambios"].items() if k != "activo"]
    assert changes == [
        {"antes": "Ana", "despues": "Ana María"},
        {"antes": "Sintética Prueba", "despues": "S."},
    ]
    assert events[-1].user_id == uid and events[-1].detail["propio"] is True
    # the database also refuses untrimmed or too long names
    for column in ("nombresUsuario", "apellidosUsuario"):
        for bad in (" Ana", "x" * 101, ""):
            with pytest.raises(DBAPIError):
                db.execute(
                    text(f'UPDATE usuario SET "{column}" = :v WHERE "idUsuario" = :i'),
                    {"v": bad, "i": uid},
                )
            db.rollback()


def test_accounts_without_names_are_asked_for_them(db):
    """Accounts created before 0011 without a name (here: the synthetic helper) report
    name_missing until both parts are set."""
    me = logged_in(db, "synthetic-legacy", "Investigador")
    current = me.get("/api/auth/me").json()
    assert current["name_missing"] is True and current["full_name"] is None
    assert me.patch("/api/auth/me", json={"given_names": "Leo"}).json()["name_missing"] is True
    done = me.patch("/api/auth/me", json={"surnames": "Sintético"}).json()
    assert done["name_missing"] is False and done["full_name"] == "Leo Sintético"


def test_create_user_validates_and_audits(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    analyst = profile_id(db, "Investigador")
    ok = admin.post(
        "/api/users",
        json={
            "given_names": "Prueba",
            "surnames": "Sintética",
            "username": "Synthetic.New",
            "password": PASSWORD,
            "profile_id": analyst,
            "email": "synthetic.new@example.test",
        },
    )
    assert ok.status_code == 201 and ok.json()["username"] == "synthetic.new"
    assert (
        admin.post(
            "/api/users",
            json={
                "given_names": "Prueba",
                "surnames": "Sintética",
                "username": "synthetic.new",
                "password": PASSWORD,
                "profile_id": analyst,
                "email": "synthetic.other@example.test",
            },
        ).status_code
        == 409
    )
    assert (
        admin.post(
            "/api/users",
            json={
                "given_names": "Prueba",
                "surnames": "Sintética",
                "username": "ab",
                "password": PASSWORD,
                "profile_id": analyst,
                "email": "synthetic.ab@example.test",
            },
        ).status_code
        == 422
    )
    assert (
        admin.post(
            "/api/users",
            json={
                "given_names": "Prueba",
                "surnames": "Sintética",
                "username": "synthetic-weak",
                "password": "qwerty123456",
                "profile_id": analyst,
                "email": "synthetic.weak@example.test",
            },
        ).status_code
        == 422
    )
    # Contract 2.5.0: the email is required when creating a user (recovery needs it).
    for missing in ({}, {"email": ""}, {"email": "   "}):
        r = admin.post(
            "/api/users",
            json={
                "given_names": "Prueba",
                "surnames": "Sintética",
                "username": "synthetic-nomail",
                "password": PASSWORD,
                "profile_id": analyst,
            }
            | missing,
        )
        assert r.status_code == 422, missing
    assert "alta_usuario" in event_types(db)
    assert login(new_client(), "synthetic.new").status_code == 200


def test_admin_password_reset_unlocks_and_revokes(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    target = make_user(db, "synthetic-target", "Investigador")
    victim = new_client()
    login(victim, "synthetic-target")
    r = admin.patch(f"/api/users/{target.id}", json={"password": "frase nueva sintetica"})
    assert r.status_code == 200
    assert victim.get("/api/auth/me").status_code == 401
    assert login(new_client(), "synthetic-target", "frase nueva sintetica").status_code == 200


def test_user_manager_cannot_escalate_privileges(db_url, db):
    make_user(db, "synthetic-root")
    admin = logged_in(db, "synthetic-admin2")
    pid = admin.post(
        "/api/profiles", json={"name": "Mesa de ayuda", "permissions": ["gestionar_usuarios"]}
    ).json()["id"]
    helpdesk = new_client()
    make_user(db, "synthetic-helpdesk", "Mesa de ayuda")
    login(helpdesk, "synthetic-helpdesk")
    me_id = helpdesk.get("/api/auth/me").json()["id"]
    analyst = make_user(db, "synthetic-analyst", "Investigador")
    root_id = db.execute(select(User.id).where(User.username == "synthetic-root")).scalar_one()

    # Cannot hand out (or take) profiles with permissions they do not hold.
    assert (
        helpdesk.patch(
            f"/api/users/{me_id}", json={"profile_id": profile_id(db, "Administrador")}
        ).status_code
        == 403
    )
    assert (
        helpdesk.patch(f"/api/users/{analyst.id}", json={"profile_id": pid}).status_code == 403
    )  # Analista has permissions helpdesk lacks
    assert helpdesk.patch(f"/api/users/{root_id}", json={"profile_id": pid}).status_code == 403
    assert (
        helpdesk.post(
            "/api/users",
            json={
                "given_names": "Prueba",
                "surnames": "Sintética",
                "username": "synthetic-evil",
                "password": PASSWORD,
                "profile_id": profile_id(db, "Administrador"),
                "email": "synthetic.evil@example.test",
            },
        ).status_code
        == 403
    )


# --- guard rail -----------------------------------------------------------------------------


def _assert_blocked(response, db, check_state):
    assert response.status_code == 409
    assert response.json()["detail"] == LAST_MANAGER_MESSAGE
    db.expire_all()
    check_state()
    last = db.execute(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1)).scalar_one()
    assert last.event_type == EventType.ACCESS_DENIED
    assert last.detail["motivo"] == "ultimo_gestor_perfiles"


def test_guard_blocks_deactivating_the_last_manager(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    me = admin.get("/api/auth/me").json()["id"]
    r = admin.patch(f"/api/users/{me}", json={"active": False})
    _assert_blocked(r, db, lambda: db.get(User, me).active or pytest.fail("deactivated"))


def test_guard_blocks_moving_the_last_manager_to_another_profile(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    me = admin.get("/api/auth/me").json()["id"]
    r = admin.patch(f"/api/users/{me}", json={"profile_id": profile_id(db, "Investigador")})
    _assert_blocked(
        r, db, lambda: db.get(User, me).profile.name == "Administrador" or pytest.fail("moved")
    )


def test_guard_blocks_deactivating_the_last_managers_profile(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    pid = profile_id(db, "Administrador")
    r = admin.patch(f"/api/profiles/{pid}", json={"active": False})
    _assert_blocked(r, db, lambda: db.get(Profile, pid).active or pytest.fail("deactivated"))


def test_guard_blocks_removing_the_permission(db_url, db):
    admin = logged_in(db, "synthetic-admin")
    pid = profile_id(db, "Administrador")
    r = admin.patch(f"/api/profiles/{pid}", json={"permissions": ["ver_panel"]})
    _assert_blocked(
        r,
        db,
        lambda: (
            len(db.get(Profile, pid).permission_links) == len(Permission) or pytest.fail("removed")
        ),
    )


def test_guard_allows_it_when_another_manager_remains(db_url, db):
    make_user(db, "synthetic-backup")
    admin = logged_in(db, "synthetic-admin")
    me = admin.get("/api/auth/me").json()["id"]
    assert admin.patch(f"/api/users/{me}", json={"active": False}).status_code == 200


def test_guard_under_concurrency_via_the_api(db_url, db):
    """Two managers deactivate each other at the same time: exactly one succeeds."""
    a, b = logged_in(db, "synthetic-a"), logged_in(db, "synthetic-b")
    ids = {c: c.get("/api/auth/me").json()["id"] for c in (a, b)}
    barrier, results = threading.Barrier(2), {}

    def run(actor, target):
        barrier.wait()
        results[actor] = actor.patch(f"/api/users/{ids[target]}", json={"active": False})

    threads = [threading.Thread(target=run, args=(a, b)), threading.Thread(target=run, args=(b, a))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # Exactly one succeeds. The other is refused: 409 by the guard, or 401 if the winner's
    # deactivation (which revokes the loser's sessions) committed before the loser's request
    # was authenticated. Both are correct; the invariant below is what matters.
    codes = sorted(r.status_code for r in results.values())
    assert codes[0] == 200 and codes[1] in (401, 409), codes
    db.expire_all()
    assert db.execute(select(User).where(User.active)).scalars().all().__len__() == 1


def test_database_backstop_under_concurrency(db_url, db):
    """Bypassing the service: the deferred trigger still rejects the second commit."""
    make_user(db, "synthetic-x")
    make_user(db, "synthetic-y")
    engine = create_engine(db_url)
    c1, c2 = engine.connect(), engine.connect()
    stmt = 'UPDATE usuario SET "activoUsuario" = false WHERE "nombreUsuario" = :n'
    c1.execute(text(stmt), {"n": "synthetic-x"})
    c2.execute(text(stmt), {"n": "synthetic-y"})
    c1.commit()
    with pytest.raises(DBAPIError) as exc:
        c2.commit()
    assert exc.value.orig.sqlstate == "RQ001"
    c1.close()
    c2.close()
    engine.dispose()


def test_empty_system_is_not_blocked(db):
    """Before create-admin there are no managers; unrelated changes must still work."""
    user = make_user(db, "synthetic-plain", "Investigador")
    user.active = False
    db.commit()
