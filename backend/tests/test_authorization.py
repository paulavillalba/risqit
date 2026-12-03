"""Per-route authorization by permission code, Origin check and the route guard walk (RNF-01)."""

from fastapi.routing import APIRoute
from sqlalchemy import select, update

from app.api.deps import GUARD_MARK, PUBLIC_ROUTES
from app.db.enums import EventType
from app.db.models import AuditEvent, Profile
from app.main import API_PREFIX, ROUTERS, app
from tests.conftest import ORIGIN, logged_in, login, make_user, new_client


def _guards(dependant) -> list:
    found = [dependant.call] if getattr(dependant.call, GUARD_MARK, False) else []
    for sub in dependant.dependencies:
        found += _guards(sub)
    return found


def _api_routes():
    """(method, full path, route) for every route of every router in app.main.ROUTERS."""
    for router in ROUTERS:
        for route in router.routes:
            if isinstance(route, APIRoute):
                for method in route.methods:
                    yield method, API_PREFIX + route.path, route


def test_walked_routers_cover_the_whole_api():
    documented = {(m.upper(), path) for path, ops in app.openapi()["paths"].items() for m in ops}
    walked = {(method, path) for method, path, _ in _api_routes()}
    assert walked == documented


def test_every_route_declares_a_guard_unless_public():
    seen = set()
    for method, path, route in _api_routes():
        seen.add((method, path))
        guards = _guards(route.dependant)
        if (method, path) in PUBLIC_ROUTES:
            assert not guards, f"{method} {path} is public but has a guard"
        else:
            assert guards, f"{method} {path} has no require_session/require_permission"
    assert PUBLIC_ROUTES <= seen  # the public list does not name routes that do not exist


def test_permission_routes_map_to_the_approved_codes():
    panel, classify, hist = {"ver_panel"}, {"clasificar_flujos"}, {"ver_historial"}
    configure = {"modificar_configuracion"}
    datasets, train = {"gestionar_conjuntos_datos"}, {"entrenar_modelos"}
    lab_view = {"ver_laboratorio", "gestionar_conjuntos_datos", "entrenar_modelos"}
    results_view = lab_view | panel  # the dashboard's experiment selector (3.0.0)
    expected = {
        ("GET", "/api/users"): {"gestionar_usuarios"},
        ("POST", "/api/users"): {"gestionar_usuarios"},
        ("PATCH", "/api/users/{user_id}"): {"gestionar_usuarios"},
        ("POST", "/api/users/{user_id}/recovery"): {"gestionar_usuarios"},
        ("POST", "/api/users/{user_id}/unlock"): {"gestionar_usuarios"},
        # Contract 3.1.0: approval of self-registered accounts.
        ("POST", "/api/users/{user_id}/approve"): {"gestionar_usuarios"},
        ("GET", "/api/users/username-suggestion"): {"gestionar_usuarios"},
        ("GET", "/api/users/username-check"): {"gestionar_usuarios"},
        ("POST", "/api/users/{user_id}/reject"): {"gestionar_usuarios"},
        ("GET", "/api/permissions"): {"gestionar_perfiles"},
        ("GET", "/api/profiles"): {"gestionar_perfiles", "gestionar_usuarios"},
        ("POST", "/api/profiles"): {"gestionar_perfiles"},
        ("PATCH", "/api/profiles/{profile_id}"): {"gestionar_perfiles"},
        ("GET", "/api/audit"): {"ver_auditoria"},
        ("GET", "/api/models"): panel,
        ("GET", "/api/models/{version}"): panel,
        ("POST", "/api/models/scan"): configure,
        ("GET", "/api/config/active"): panel,
        ("PUT", "/api/config/active"): configure,
        ("GET", "/api/config/settings"): panel | classify | configure,
        ("PUT", "/api/config/settings"): configure,
        ("GET", "/api/config/mail"): configure,
        ("POST", "/api/config/mail/test"): configure,
        ("GET", "/api/config/mail/test/{job_id}"): configure,
        ("GET", "/api/metrics/conditions"): panel,
        ("GET", "/api/metrics/summary"): panel,
        ("GET", "/api/metrics/summary/export.csv"): panel,
        ("GET", "/api/metrics/summary/export.pdf"): panel,
        ("GET", "/api/metrics/grid"): panel,
        ("GET", "/api/metrics/curves"): panel,
        ("GET", "/api/metrics/{version}"): panel,
        ("GET", "/api/metrics/{version}/importance"): panel,
        ("GET", "/api/test-flows"): classify,
        ("GET", "/api/test-flows/{flow_id}"): classify,
        ("GET", "/api/classify/attributes"): classify,
        ("POST", "/api/classify/test-flow"): classify,
        ("POST", "/api/classify/manual"): classify,
        ("POST", "/api/classify/batch"): classify,
        ("GET", "/api/classifications/{request_id}"): classify,
        ("GET", "/api/history"): hist,
        ("GET", "/api/history/summary"): hist,
        ("GET", "/api/history/export.csv"): hist,
        ("GET", "/api/history/export.pdf"): hist,
        ("GET", "/api/system/status"): {"ver_estado_sistema"},
        ("GET", "/api/datasets/limits"): lab_view,
        ("POST", "/api/datasets/analyze"): datasets,
        ("POST", "/api/datasets"): datasets,
        ("GET", "/api/datasets"): lab_view,
        ("GET", "/api/datasets/{dataset_id}"): lab_view,
        ("DELETE", "/api/datasets/{dataset_id}"): datasets,
        ("POST", "/api/trainings"): train,
        ("GET", "/api/trainings"): results_view,
        ("PATCH", "/api/trainings/{training_id}"): lab_view,  # and only the owner (3.1.0)
        ("GET", "/api/trainings/{training_id}"): results_view,
        ("GET", "/api/trainings/{training_id}/results"): results_view,
        ("GET", "/api/trainings/{training_id}/export.csv"): lab_view,
        ("GET", "/api/trainings/{training_id}/export.pdf"): lab_view,
        ("POST", "/api/dataset-classifications"): train,
        ("GET", "/api/dataset-classifications"): lab_view,
        ("GET", "/api/dataset-classifications/{job_id}"): results_view,
        ("GET", "/api/dataset-classifications/{job_id}/disagreements"): lab_view,
        ("GET", "/api/dataset-classifications/{job_id}/export.csv"): lab_view,
        ("GET", "/api/dataset-classifications/{job_id}/export.pdf"): results_view,
    }
    found = {}
    for method, path, route in _api_routes():
        codes = set().union(
            *(getattr(g, "required_permissions", set()) for g in _guards(route.dependant))
        )
        if codes:
            found[(method, path)] = codes
    assert found == expected


def test_foreign_or_missing_origin_is_rejected_and_audited(client, db):
    make_user(db, "synthetic-admin")
    body = {"username": "synthetic-admin", "password": "irrelevant-password"}
    for headers in ({"Origin": "https://evil.example"}, {"Origin": ""}):
        r = client.post("/api/auth/login", json=body, headers=headers)
        assert r.status_code == 403 and r.json()["detail"] == "Origen no permitido."
    no_origin = new_client()
    no_origin.headers.pop("Origin")
    assert no_origin.post("/api/auth/login", json=body).status_code == 403
    db.expire_all()
    denied = (
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.ACCESS_DENIED))
        .scalars()
        .all()
    )
    assert len(denied) == 3 and all(e.detail["motivo"] == "origen" for e in denied)


def test_safe_methods_do_not_need_origin(db_url, db):
    c = logged_in(db, "synthetic-reader", "Lector")
    c.headers.pop("Origin")
    assert c.get("/api/auth/me").status_code == 200


def test_missing_permission_is_403_and_audited(db_url, db):
    analyst = logged_in(db, "synthetic-analyst", "Investigador")
    for method, path in (
        ("GET", "/api/users"),
        ("GET", "/api/audit"),
        ("GET", "/api/profiles"),
        ("POST", "/api/profiles"),
    ):
        r = analyst.request(method, path, json={"name": "x"} if method == "POST" else None)
        assert r.status_code == 403, path
        assert r.json()["detail"] == "No tenés permiso para esta acción."
    db.expire_all()
    denied = (
        db.execute(select(AuditEvent).where(AuditEvent.event_type == EventType.ACCESS_DENIED))
        .scalars()
        .all()
    )
    assert {e.detail["ruta"] for e in denied} == {"/api/users", "/api/audit", "/api/profiles"}


def test_reader_is_read_only(db_url, db):
    """Lector (replanteo 01/12): panel and every user's experiment results, nothing else."""
    auditor = logged_in(db, "synthetic-auditor", "Lector")
    assert auditor.get("/api/trainings").status_code == 200
    assert auditor.get("/api/metrics/conditions").status_code == 200
    for method, path in (
        ("GET", "/api/audit"),
        ("GET", "/api/history"),
        ("POST", "/api/classify/manual"),
        ("POST", "/api/trainings"),
        ("POST", "/api/datasets/analyze?purpose=entrenamiento"),
        ("GET", "/api/system/status"),
    ):
        assert auditor.request(method, path, json={}).status_code == 403, path
    assert (
        auditor.post(
            "/api/users",
            json={
                "given_names": "Prueba",
                "surnames": "Sintética",
                "username": "x-user",
                "password": "a long synthetic phrase",
                "profile_id": 1,
                "email": "x-user@example.test",
            },
        ).status_code
        == 403
    )
    assert auditor.patch("/api/profiles/1", json={"active": False}).status_code == 403


def test_deactivated_profile_grants_nothing_but_session_works(db_url, db):
    make_user(db, "synthetic-root")  # keeps a profile manager around
    auditor = logged_in(db, "synthetic-aud2", "Lector")
    db.execute(update(Profile).where(Profile.name == "Lector").values(active=False))
    db.commit()
    me = auditor.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["permissions"] == []
    assert me.json()["profile"]["active"] is False
    assert auditor.get("/api/trainings").status_code == 403


def test_unauthenticated_requests_get_401_not_403(client):
    for method, path in (("GET", "/api/users"), ("GET", "/api/audit"), ("POST", "/api/profiles")):
        assert client.request(method, path, headers={"Origin": ORIGIN}, json={}).status_code == 401


def test_every_setting_has_bounds():
    from app.api.config import SETTING_BOUNDS
    from app.db.enums import SettingKey

    # registro_usuarios (0009) is a string, validated against RegistrationMode instead.
    assert set(SETTING_BOUNDS) | {SettingKey.REGISTRATION_MODE} == set(SettingKey)


def test_pending_password_change_blocks_every_route_but_three(db_url, db):
    """Contract 2.5.0: while debeCambiarContrasenaUsuario is set, every guarded route answers
    403 cambio_contrasena_requerido except GET /me, POST /password and POST /logout."""
    from app.api.deps import ALLOWED_WHILE_FORCED, PASSWORD_CHANGE_REQUIRED

    user = make_user(db, "synthetic-forced")  # Administrador: every permission
    user.must_change_password = True
    db.commit()
    c = new_client()
    assert login(c, "synthetic-forced").status_code == 200
    walked = {(m, p) for m, p, _ in _api_routes()}
    assert ALLOWED_WHILE_FORCED <= walked
    checked = 0
    for method, path, _ in sorted(_api_routes(), key=lambda r: (r[1], r[0])):
        if (method, path) in PUBLIC_ROUTES or (method, path) in ALLOWED_WHILE_FORCED:
            continue
        concrete = path
        while "{" in concrete:
            start = concrete.index("{")
            concrete = concrete[:start] + "1" + concrete[concrete.index("}") + 1 :]
        r = c.request(method, concrete, json={})
        assert r.status_code == 403, (method, path, r.status_code)
        assert r.json()["code"] == PASSWORD_CHANGE_REQUIRED, (method, path)
        checked += 1
    assert checked > 50  # 76 operations in contract 3.2.0
    assert c.get("/api/auth/me").status_code == 200
    assert c.post("/api/auth/logout").status_code == 204
