"""Initial migration: round trip, ORM/migration parity, naming convention and seeds (P29)."""

import re
import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError

from app.db.base import Base
from app.db.enums import PG_ENUM_NAMES, Permission, SettingKey
from tests.conftest import alembic_config, create_database, drop_database, make_user

TABLES = {
    "perfil",
    "permiso",
    "perfilPermiso",
    "usuario",
    "sesion",
    "modelo",
    "metricaModelo",
    "solicitud",
    "clasificacion",
    "registroEvento",
    "configuracion",
    "trabajador",  # increment 6B (the lab tables of 6B were dropped by 0015)
    # contract 5.0.0 (migration 0012): the IDS
    "alerta",
    "alertaSolicitud",
    "veredicto",
    "notificacion",
    "reentrenamiento",  # phase 2 (migration 0013)
}  # 0008 dropped the old alerta, comentarioAlerta and retroalimentacion


@pytest.fixture
def empty_db():
    name = f"risqit_m_{uuid.uuid4().hex[:10]}"
    url = create_database(name)
    yield url
    drop_database(name)


def test_upgrade_downgrade_round_trip(empty_db):
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    engine = create_engine(empty_db)
    with engine.connect() as conn:
        assert set(inspect(conn).get_table_names()) == {"alembic_version"}
        types = conn.execute(text("SELECT typname FROM pg_type WHERE typtype = 'e'")).scalars()
        assert list(types) == []
        funcs = conn.execute(
            text(
                "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'public'"
            )
        ).scalars()
        assert list(funcs) == []
    engine.dispose()
    command.upgrade(cfg, "head")  # and up again from scratch


def test_orm_models_match_migration(db_url):
    engine = create_engine(db_url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == []


def test_tables_and_naming_convention(db_url):
    engine = create_engine(db_url)
    insp = inspect(engine)
    assert set(insp.get_table_names()) - {"alembic_version"} == TABLES
    for table in TABLES:
        assert re.fullmatch(r"[a-z][A-Za-z]*", table)
        suffix = table[0].upper() + table[1:]
        pk = insp.get_pk_constraint(table)["constrained_columns"]
        assert pk == [f"id{suffix}"], table
        fk_cols = set()
        for fk in insp.get_foreign_keys(table):
            (col,), (ref,) = fk["constrained_columns"], fk["referred_columns"]
            assert col == ref, f"{table}.{col} must be named like {ref}"
            fk_cols.add(col)
        for col in insp.get_columns(table):
            name = col["name"]
            if name in fk_cols:
                continue
            assert name.endswith(suffix), f"{table}.{name} must end with {suffix}"
            if "TIMESTAMP" in str(col["type"]).upper():
                assert name.startswith("fecha"), f"{table}.{name} must start with 'fecha'"
    engine.dispose()


def test_enum_types_match_python(db):
    for enum_cls, pg_name in PG_ENUM_NAMES.items():
        values = (
            db.execute(
                text(
                    "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
                    "WHERE t.typname = :n ORDER BY e.enumsortorder"
                ),
                {"n": pg_name},
            )
            .scalars()
            .all()
        )
        assert values == [m.value for m in enum_cls], pg_name


def test_seeds_match_p29(db):
    codes = db.execute(text('SELECT "codigoPermiso" FROM permiso')).scalars().all()
    assert sorted(codes) == sorted(p.value for p in Permission)
    rows = db.execute(
        text(
            'SELECT pe."nombrePerfil", pm."codigoPermiso" FROM perfil pe '
            'JOIN "perfilPermiso" pp USING ("idPerfil") JOIN permiso pm USING ("idPermiso")'
        )
    ).all()
    by_profile: dict[str, set[str]] = {}
    for profile, code in rows:
        by_profile.setdefault(profile, set()).add(code)
    assert by_profile == {
        "Administrador": {p.value for p in Permission},
        # Contract 5.0.0 (migration 0012, docs/db-schema.md, section 26)
        "Analista": {
            "ver_panel",
            "ver_alertas",
            "gestionar_alertas",
            "clasificar_flujos",
            "ver_historial",
            "ver_estado_sistema",
        },
        "Auditor": {
            "ver_panel",
            "ver_alertas",
            "ver_historial",
            "ver_auditoria",
            "ver_estado_sistema",
        },
    }
    assert len(by_profile["Administrador"]) == 11
    settings = dict(
        db.execute(
            text('SELECT "claveConfiguracion"::text, "valorConfiguracion" FROM configuracion')
        ).all()
    )
    assert settings == {
        SettingKey.BATCH_MAX_MB.value: 5,
        SettingKey.BATCH_MAX_QSVC_ROWS.value: 100,
        SettingKey.TRAINING_MAX_MINUTES.value: 120,
        SettingKey.SIMULATION_MAX_RATE.value: 5,  # migration 0012
        SettingKey.ALERT_GROUPING_MINUTES.value: 5,
        SettingKey.NOTIFY_MIN_SEVERITY.value: "alta",
        SettingKey.NOTIFY_WINDOW_MINUTES.value: 5,
        SettingKey.NOTIFY_MAX_PER_HOUR.value: 12,
        SettingKey.ALERT_RETENTION_DAYS.value: 365,  # migration 0014
        SettingKey.ALERT_RETENTION_ACTION.value: "anonimizar",
    }


def test_queue_index_is_partial(db):
    indexdef = db.execute(
        text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_clasificacion_cola'")
    ).scalar_one()
    assert "WHERE" in indexdef and "pendiente" in indexdef and "en_proceso" in indexdef


def test_audit_log_is_append_only(db):
    db.execute(
        text('INSERT INTO "registroEvento" ("tipoRegistroEvento") VALUES (\'cierre_sesion\')')
    )
    db.commit()
    for stmt in (
        'UPDATE "registroEvento" SET "ipRegistroEvento" = \'10.0.0.1\'',
        'DELETE FROM "registroEvento"',
        'TRUNCATE "registroEvento"',
    ):
        with pytest.raises(DBAPIError) as exc:
            db.execute(text(stmt))
        assert exc.value.orig.sqlstate == "RQ002"
        db.rollback()


def test_only_one_active_model_per_type_and_task(db):
    manifest = "'{\"synthetic\": true}'"
    for i in (1, 2):
        db.execute(
            text(
                'INSERT INTO modelo ("versionModelo", "tipoModelo", "tareaModelo", "tamanoModelo", '
                '"proporcionAtaqueModelo", "rutaModelo", "hashModelo", "hashPrediccionesModelo", '
                f"\"manifiestoModelo\") VALUES ('synthetic-{i}', 'rf', 'binaria', 250, 0.5, "
                f"'synthetic-{i}', repeat('a', 64), repeat('b', 64), {manifest})"
            )
        )
    db.execute(
        text(
            'UPDATE modelo SET "activoModelo" = true, "fechaActivacionModelo" = now() '
            "WHERE \"versionModelo\" = 'synthetic-1'"
        )
    )
    db.commit()
    with pytest.raises(DBAPIError):
        db.execute(
            text(
                'UPDATE modelo SET "activoModelo" = true, "fechaActivacionModelo" = now() '
                "WHERE \"versionModelo\" = 'synthetic-2'"
            )
        )
        db.flush()
    db.rollback()


def test_request_origin_checks(db):
    user = make_user(db, "synthetic-origin")
    cols = '"idUsuario", "origenSolicitud", "tareaSolicitud"'
    db.execute(
        text(
            f'INSERT INTO solicitud ({cols}, "codigoPruebaSolicitud", "etiquetaRealSolicitud") '
            f"VALUES ({user.id}, 'prueba', 'binaria', 1, 'Ataque')"
        )
    )
    db.commit()
    bad = [
        # a test request must not carry attributes
        f'INSERT INTO solicitud ({cols}, "codigoPruebaSolicitud", "etiquetaRealSolicitud", '
        f"\"atributosSolicitud\") VALUES ({user.id}, 'prueba', 'binaria', 1, 'Ataque', '{{}}')",
        # a family label is not a binary class
        f'INSERT INTO solicitud ({cols}, "codigoPruebaSolicitud", "etiquetaRealSolicitud") '
        f"VALUES ({user.id}, 'prueba', 'binaria', 1, 'DoS')",
        # a manual request needs its attributes
        f"INSERT INTO solicitud ({cols}) VALUES ({user.id}, 'manual', 'binaria')",
    ]
    for stmt in bad:
        with pytest.raises(DBAPIError) as exc:
            db.execute(text(stmt))
        assert exc.value.orig.sqlstate == "23514"  # check_violation
        db.rollback()


def test_0002_downgrade_keeps_0001_data(empty_db):
    """Upgrading to 0002 and back to 0001 keeps the data written under 0001."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0001")
    engine = create_engine(empty_db)
    with engine.begin() as conn:
        conn.execute(
            text(
                'INSERT INTO "registroEvento" ("tipoRegistroEvento", "detalleRegistroEvento") '
                "VALUES ('cierre_sesion', '{\"synthetic\": true}')"
            )
        )
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0001")
    with engine.connect() as conn:
        assert conn.execute(text('SELECT count(*) FROM "registroEvento"')).scalar_one() == 1
        assert (
            conn.execute(
                text("SELECT count(*) FROM pg_type WHERE typname = 'enumEstadoClasificacion'")
            ).scalar_one()
            == 1
        )
    engine.dispose()


def test_0003_round_trip_keeps_edited_grants(empty_db):
    """0003 adds `ver_todos_los_conjuntos` to Administrador and Auditor only; its downgrade
    removes exactly that permission."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0002")
    engine = create_engine(empty_db)
    q = text(
        'SELECT pe."nombrePerfil" FROM perfil pe JOIN "perfilPermiso" pp USING ("idPerfil") '
        'JOIN permiso pm USING ("idPermiso") WHERE pm."codigoPermiso" = :c ORDER BY 1'
    )
    command.upgrade(cfg, "0003")
    with engine.connect() as conn:
        assert conn.execute(q, {"c": "ver_todos_los_conjuntos"}).scalars().all() == [
            "Administrador",
            "Auditor",
        ]
    command.downgrade(cfg, "0002")
    with engine.connect() as conn:
        assert conn.execute(q, {"c": "ver_todos_los_conjuntos"}).scalars().all() == []
        assert conn.execute(text("SELECT count(*) FROM permiso")).scalar_one() == 15
    engine.dispose()


def test_0002_downgrade_refuses_when_new_values_are_used(empty_db):
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "head")
    engine = create_engine(empty_db)
    with engine.begin() as conn:
        conn.execute(
            text('INSERT INTO "registroEvento" ("tipoRegistroEvento") VALUES (\'exportacion\')')
        )
    with pytest.raises(Exception, match="ya usa valores nuevos"):
        command.downgrade(cfg, "0001")
    engine.dispose()


def test_0007_flags_admin_created_users_that_never_logged_in(empty_db):
    """Testing round of 25/11: users an administrator created before 0006 and that never logged
    in keep the administrator's password, so 0007 asks them to change it. Synthetic users."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0006")
    engine = create_engine(empty_db)

    def user(conn, name: str) -> int:
        return conn.execute(
            text(
                'INSERT INTO usuario ("idPerfil", "nombreUsuario", "hashContrasenaUsuario") '
                'VALUES ((SELECT "idPerfil" FROM perfil WHERE "nombrePerfil" = \'Analista\'), '
                ":n, 'synthetic-hash') RETURNING \"idUsuario\""
            ),
            {"n": name},
        ).scalar_one()

    def event(conn, kind: str, actor: int | None, detail: str) -> None:
        conn.execute(
            text(
                'INSERT INTO "registroEvento" ("idUsuario", "tipoRegistroEvento", '
                '"detalleRegistroEvento") VALUES (:a, CAST(:k AS "enumTipoEvento"), '
                "CAST(:d AS jsonb))"
            ),
            {"a": actor, "k": kind, "d": detail},
        )

    with engine.begin() as conn:
        cli_admin = user(conn, "synthetic-cli-admin")
        event(conn, "alta_usuario", None, f'{{"idUsuario": {cli_admin}, "origen": "cli"}}')
        never = user(conn, "synthetic-never")
        event(conn, "alta_usuario", cli_admin, f'{{"idUsuario": {never}}}')
        logged = user(conn, "synthetic-logged")
        event(conn, "alta_usuario", cli_admin, f'{{"idUsuario": {logged}}}')
        event(conn, "inicio_sesion", logged, "{}")
        no_event = user(conn, "synthetic-no-event")  # created outside Usuarios: left alone
    command.upgrade(cfg, "0007")
    with engine.connect() as conn:
        flags = dict(
            conn.execute(
                text('SELECT "idUsuario", "debeCambiarContrasenaUsuario" FROM usuario')
            ).all()
        )
        assert flags == {cli_admin: False, never: True, logged: False, no_event: False}
        audited = (
            conn.execute(
                text(
                    'SELECT "detalleRegistroEvento" FROM "registroEvento" '
                    "WHERE \"tipoRegistroEvento\" = 'modificacion_usuario'"
                )
            )
            .scalars()
            .all()
        )
        assert audited == [
            {
                "idUsuario": never,
                "nombreUsuario": "synthetic-never",
                "origen": "migracion 0007",
                "cambios": {"debeCambiarContrasena": {"antes": False, "despues": True}},
            }
        ]
    command.downgrade(cfg, "0006")  # the enum value goes; the flags stay (see 0007)
    with engine.connect() as conn:
        assert conn.execute(
            text('SELECT "debeCambiarContrasenaUsuario" FROM usuario WHERE "idUsuario" = :i'),
            {"i": never},
        ).scalar_one()
    engine.dispose()


def test_0008_renames_profiles_drops_alerts_and_audits_an_existing_deployment(empty_db):
    """Replanteo 01/12: 0008 drops the alert and verdict tables, renames Analista/Auditor, sets
    their new grants and, with users present, audits each profile change. Its downgrade restores
    the 0007 names, grants and (empty) tables. Synthetic users and rows."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0007")
    engine = create_engine(empty_db)
    with engine.begin() as conn:
        conn.execute(
            text(
                'INSERT INTO usuario ("idPerfil", "nombreUsuario", "hashContrasenaUsuario") '
                'VALUES ((SELECT "idPerfil" FROM perfil WHERE "nombrePerfil" = \'Analista\'), '
                "'synthetic-analyst', 'synthetic-hash')"
            )
        )
    command.upgrade(cfg, "0008")
    grants = text(
        'SELECT pm."codigoPermiso" FROM perfil pe JOIN "perfilPermiso" pp USING ("idPerfil") '
        'JOIN permiso pm USING ("idPermiso") WHERE pe."nombrePerfil" = :n ORDER BY 1'
    )
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert not {"alerta", "comentarioAlerta", "retroalimentacion"} & tables
        names = conn.execute(text('SELECT "nombrePerfil" FROM perfil ORDER BY 1')).scalars()
        assert list(names) == ["Administrador", "Investigador", "Lector"]
        # the existing user keeps their (renamed) profile
        assert (
            conn.execute(
                text(
                    'SELECT pe."nombrePerfil" FROM usuario u JOIN perfil pe USING ("idPerfil") '
                    "WHERE u.\"nombreUsuario\" = 'synthetic-analyst'"
                )
            ).scalar_one()
            == "Investigador"
        )
        assert conn.execute(grants, {"n": "Lector"}).scalars().all() == [
            "ver_laboratorio",
            "ver_panel",
            "ver_todos_los_experimentos",
        ]
        audited = conn.execute(
            text(
                'SELECT "tipoRegistroEvento"::text, "detalleRegistroEvento" FROM "registroEvento" '
                "WHERE \"detalleRegistroEvento\"->>'origen' = 'migracion 0008'"
            )
        ).all()
        kinds = {k for k, _ in audited}
        assert kinds == {"modificacion_perfil", "cambio_permisos_perfil"}
        renamed = [d for k, d in audited if k == "modificacion_perfil" and "nombre" in d["cambios"]]
        assert {d["cambios"]["nombre"]["despues"] for d in renamed} == {"Investigador", "Lector"}
        types = set(conn.execute(text("SELECT typname FROM pg_type WHERE typtype = 'e'")).scalars())
        assert not {"enumEstadoAlerta", "enumOrigenRetroalimentacion"} & types
    command.downgrade(cfg, "0007")
    with engine.connect() as conn:
        assert {"alerta", "comentarioAlerta", "retroalimentacion"} <= set(
            inspect(conn).get_table_names()
        )
        names = conn.execute(text('SELECT "nombrePerfil" FROM perfil ORDER BY 1')).scalars()
        assert list(names) == ["Administrador", "Analista", "Auditor"]
        assert "ejecutar_simulacion" in conn.execute(grants, {"n": "Analista"}).scalars().all()
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM permiso "
                    "WHERE \"codigoPermiso\" = 'ver_todos_los_experimentos'"
                )
            ).scalar_one()
            == 0
        )
    engine.dispose()


def test_0009_registration_state_and_training_names(empty_db):
    """0009 keeps every existing account active, names existing trainings after their dataset
    and date, enforces the state rules, and goes back down when nothing uses it."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0008")
    engine = create_engine(empty_db)
    with engine.begin() as conn:
        conn.execute(
            text(
                'INSERT INTO usuario ("idPerfil", "nombreUsuario", "hashContrasenaUsuario") '
                "SELECT \"idPerfil\", 'synthetic-old', 'x' FROM perfil "
                "WHERE \"nombrePerfil\" = 'Investigador'"
            )
        )
        uid = conn.execute(text('SELECT "idUsuario" FROM usuario')).scalar_one()
        conn.execute(
            text(
                'INSERT INTO "conjuntoDatos" ("idUsuario", "nombreConjuntoDatos", '
                '"propositoConjuntoDatos", "hashOrigenConjuntoDatos", "hashConjuntoDatos", '
                '"filasOrigenConjuntoDatos", "columnasOrigenConjuntoDatos", '
                '"filasConjuntoDatos", "columnasConjuntoDatos", "informeConjuntoDatos", '
                '"fechaVencimientoConjuntoDatos", "rutaConjuntoDatos", '
                '"columnaEtiquetaConjuntoDatos") '
                "VALUES (:u, 'Sintético', 'entrenamiento', :h, :h, 10, 3, 10, 3, '{}', "
                "now() + interval '1 day', 'sintetico.parquet', 'clase')"
            ),
            {"u": uid, "h": "0" * 64},
        )
        conn.execute(
            text(
                'INSERT INTO entrenamiento ("idConjuntoDatos", "idUsuario", '
                '"fechaCreacionEntrenamiento") SELECT "idConjuntoDatos", :u, '
                "'2026-12-01 15:30:00+00' FROM \"conjuntoDatos\""
            ),
            {"u": uid},
        )
    command.upgrade(cfg, "0009")
    with engine.begin() as conn:
        assert conn.execute(
            text('SELECT "estadoUsuario"::text, "activoUsuario" FROM usuario')
        ).one() == ("activo", True)
        name = conn.execute(text('SELECT "nombreEntrenamiento" FROM entrenamiento')).scalar_one()
        assert name == "Sintético · 01/12/2026 12:30"  # Argentina time
    for statement in (
        # a pending account can never be switched on
        "UPDATE usuario SET \"estadoUsuario\" = 'pendiente', \"motivoRegistroUsuario\" = 'x'",
        # pending needs the reason
        'UPDATE usuario SET "estadoUsuario" = \'pendiente\', "activoUsuario" = false',
        # a rejection note only on a rejected account
        "UPDATE usuario SET \"motivoRechazoUsuario\" = 'x'",
        "UPDATE entrenamiento SET \"nombreEntrenamiento\" = ' x'",
    ):
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text(statement))
    command.downgrade(cfg, "0008")
    with engine.connect() as conn:
        columns = {c["name"] for c in inspect(conn).get_columns("usuario")}
        assert "estadoUsuario" not in columns
    engine.dispose()


def test_0010_google_subject_optional_password_and_tour(empty_db):
    """0010 keeps every existing password, lets an account have only a Google subject (never
    neither), offers the tour to everybody once, and goes back down only without Google-only
    accounts. Synthetic data."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0009")
    engine = create_engine(empty_db)
    insert = (
        'INSERT INTO usuario ("idPerfil", "nombreUsuario", "hashContrasenaUsuario", '
        '"sujetoGoogleUsuario") SELECT "idPerfil", :n, :h, :s FROM perfil '
        "WHERE \"nombrePerfil\" = 'Investigador'"
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                'INSERT INTO usuario ("idPerfil", "nombreUsuario", "hashContrasenaUsuario") '
                "SELECT \"idPerfil\", 'synthetic-old', 'x' FROM perfil "
                "WHERE \"nombrePerfil\" = 'Investigador'"
            )
        )
    command.upgrade(cfg, "0010")
    with engine.begin() as conn:
        assert conn.execute(
            text(
                'SELECT "hashContrasenaUsuario", "sujetoGoogleUsuario", "fechaRecorridoUsuario" '
                "FROM usuario"
            )
        ).one() == ("x", None, None)
        conn.execute(text(insert), {"n": "synthetic-google", "h": None, "s": "sub-sintetico"})
    for params in (
        {"n": "synthetic-none", "h": None, "s": None},  # no credential at all
        {"n": "synthetic-dup", "h": None, "s": "sub-sintetico"},  # same Google account
        {"n": "synthetic-empty", "h": None, "s": ""},
    ):
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(text(insert), params)
    with pytest.raises(RuntimeError, match="creadas con Google"):
        command.downgrade(cfg, "0009")
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM usuario WHERE \"nombreUsuario\" = 'synthetic-google'"))
    command.downgrade(cfg, "0009")
    with engine.begin() as conn:
        columns = {c["name"] for c in inspect(conn).get_columns("usuario")}
        assert "sujetoGoogleUsuario" not in columns and "fechaRecorridoUsuario" not in columns
    engine.dispose()


def test_0011_splits_full_names_into_given_names_and_surnames(empty_db):
    """0011 splits each existing full name at the first space (one word: given name only; no
    name: both empty, asked at the next login), refuses blank or untrimmed parts, and goes back
    down joining them again. Synthetic data."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0010")
    engine = create_engine(empty_db)
    insert = (
        'INSERT INTO usuario ("idPerfil", "nombreUsuario", "hashContrasenaUsuario", '
        '"nombreCompletoUsuario") SELECT "idPerfil", :n, \'x\', :f FROM perfil '
        "WHERE \"nombrePerfil\" = 'Investigador'"
    )
    with engine.begin() as conn:
        for name, full in (
            ("sint-dos", "Paula Villalba"),
            ("sint-tres", "Ana María Sintética"),
            ("sint-uno", "Madonna"),
            ("sint-nada", None),
        ):
            conn.execute(text(insert), {"n": name, "f": full})
    command.upgrade(cfg, "0011")
    select_names = (
        'SELECT "nombreUsuario", "nombresUsuario", "apellidosUsuario" FROM usuario '
        'ORDER BY "nombreUsuario"'
    )
    with engine.begin() as conn:
        assert conn.execute(text(select_names)).all() == [
            ("sint-dos", "Paula", "Villalba"),
            ("sint-nada", None, None),
            ("sint-tres", "Ana", "María Sintética"),
            ("sint-uno", "Madonna", None),
        ]
        columns = {c["name"] for c in inspect(conn).get_columns("usuario")}
        assert "nombreCompletoUsuario" not in columns
    for bad in ("", " Ana", "x" * 101):
        with pytest.raises(DBAPIError), engine.begin() as conn:
            conn.execute(
                text(
                    'UPDATE usuario SET "apellidosUsuario" = :v '
                    "WHERE \"nombreUsuario\" = 'sint-uno'"
                ),
                {"v": bad},
            )
    command.downgrade(cfg, "0010")
    with engine.begin() as conn:
        rows = conn.execute(
            text('SELECT "nombreUsuario", "nombreCompletoUsuario" FROM usuario ORDER BY 1')
        ).all()
        assert rows == [
            ("sint-dos", "Paula Villalba"),
            ("sint-nada", None),
            ("sint-tres", "Ana María Sintética"),
            ("sint-uno", "Madonna"),
        ]
    engine.dispose()


def test_0012_ids_renames_profiles_sets_grants_and_goes_back(empty_db):
    """Contract 5.0.0: 0012 renames Investigador/Lector to Analista/Auditor with the IDS grants,
    audits it in a deployment with users, swaps the settings and adds the alert tables; its
    downgrade restores 0011 (names, grants, settings). Synthetic user."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0011")
    engine = create_engine(empty_db)
    with engine.begin() as conn:
        conn.execute(
            text(
                'INSERT INTO usuario ("idPerfil", "nombreUsuario", "hashContrasenaUsuario") '
                "SELECT \"idPerfil\", 'sint-ana', 'x' FROM perfil "
                "WHERE \"nombrePerfil\" = 'Investigador'"
            )
        )
    command.upgrade(cfg, "0012")
    grants = text(
        'SELECT pm."codigoPermiso" FROM perfil pe JOIN "perfilPermiso" pp USING ("idPerfil") '
        'JOIN permiso pm USING ("idPermiso") WHERE pe."nombrePerfil" = :n ORDER BY 1'
    )
    with engine.begin() as conn:
        names = conn.execute(text('SELECT "nombrePerfil" FROM perfil ORDER BY 1')).scalars()
        assert list(names) == ["Administrador", "Analista", "Auditor"]
        assert "gestionar_alertas" in conn.execute(grants, {"n": "Analista"}).scalars().all()
        assert "ver_auditoria" in conn.execute(grants, {"n": "Auditor"}).scalars().all()
        assert (
            conn.execute(
                text(
                    'SELECT p."nombrePerfil" FROM usuario u JOIN perfil p USING ("idPerfil") '
                    "WHERE u.\"nombreUsuario\" = 'sint-ana'"
                )
            ).scalar_one()
            == "Analista"
        )
        audited = (
            conn.execute(
                text(
                    'SELECT "detalleRegistroEvento" FROM "registroEvento" '
                    "WHERE \"detalleRegistroEvento\"->>'origen' = 'migracion 0012'"
                )
            )
            .scalars()
            .all()
        )
        assert {d["nombrePerfil"] for d in audited} >= {"Analista", "Auditor"}
        tables = set(inspect(conn).get_table_names())
        assert {"alerta", "alertaSolicitud", "veredicto", "notificacion"} <= tables
    command.downgrade(cfg, "0011")
    with engine.begin() as conn:
        names = conn.execute(text('SELECT "nombrePerfil" FROM perfil ORDER BY 1')).scalars()
        assert list(names) == ["Administrador", "Investigador", "Lector"]
        assert "entrenar_modelos" in conn.execute(grants, {"n": "Investigador"}).scalars().all()
        keys = (
            conn.execute(text('SELECT "claveConfiguracion"::text FROM configuracion'))
            .scalars()
            .all()
        )
        assert "registro_usuarios" in keys and "notificacion_ventana_min" not in keys
        assert "alerta" not in set(inspect(conn).get_table_names())
    engine.dispose()


LAB_TABLES = (
    "conjuntoDatos",
    "claseConjunto",
    "entrenamiento",
    "modeloEntrenado",
    "clasificacionConjunto",
)


def _lab_shape(conn) -> dict:
    """Columns (name, type, nullability, default), constraints and indexes of the lab tables."""
    columns = conn.execute(
        text(
            "SELECT table_name, column_name, udt_name, is_nullable, column_default, "
            "is_identity, identity_generation FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = ANY(:t) ORDER BY 1, 2"
        ),
        {"t": list(LAB_TABLES)},
    ).all()
    constraints = conn.execute(
        text(
            "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
            "FROM pg_constraint WHERE conrelid::regclass::text = ANY(:t) ORDER BY 1, 2"
        ),
        {"t": [f'"{t}"' if t != "entrenamiento" else t for t in LAB_TABLES]},
    ).all()
    indexes = conn.execute(
        text(
            "SELECT tablename, indexname, indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = ANY(:t) ORDER BY 1, 2"
        ),
        {"t": list(LAB_TABLES)},
    ).all()
    return {"columns": columns, "constraints": constraints, "indexes": indexes}


def test_0015_drops_the_lab_tables_and_goes_back_to_the_same_schema(empty_db):
    """0015 drops the 5 unused lab tables and their 2 enum types (rows included); the downgrade
    recreates them empty with exactly the columns, constraints and indexes 0014 had."""
    cfg = alembic_config(empty_db)
    command.upgrade(cfg, "0014")
    engine = create_engine(empty_db)
    with engine.connect() as conn:
        before = _lab_shape(conn)
    assert len(before["columns"]) == 51 and before["constraints"] and before["indexes"]
    command.upgrade(cfg, "0015")
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert tables.isdisjoint(LAB_TABLES) and len(tables - {"alembic_version"}) == 17
        types = conn.execute(text("SELECT typname FROM pg_type WHERE typtype = 'e'")).scalars()
        assert {"enumPropositoConjunto", "enumMotivoEliminacion"}.isdisjoint(set(types))
        assert "enumEstadoTrabajo" in set(
            conn.execute(text("SELECT typname FROM pg_type WHERE typtype = 'e'")).scalars()
        )  # still used by clasificacion and reentrenamiento
    command.downgrade(cfg, "0014")
    with engine.connect() as conn:
        assert _lab_shape(conn) == before
    engine.dispose()
