"""Contract 5.0.0: RisQit as a machine-learning NIDS (09/12/2026).

RisQit works like an intrusion detection system following NIST SP 800-94: a sensor (simulated
stream), a detection engine (the three active multiclass models), a database (alerts, verdicts,
audit) and a console (SOC dashboard, triage, notifications). The experimentation features go.

Added:

- `enumOrigenFlujo` gains `sensor`: a flow of the simulated stream (never the common test set).
  `solicitud` gains the stream flow id, the synthetic source and destination IPs (documentation
  ranges) and, only when the source data has them, the destination port and protocol.
- Tables `alerta` (one per group: same simulated source + same majority family within the
  grouping window), `alertaSolicitud` (each flow of an alert with its own severity), `veredicto`
  (the analyst's real class: a labeled example for retraining) and `notificacion` (digest emails
  sent, for the hard rate limit).
- Types `enumSeveridad` (critica, alta, media, baja) and `enumEstadoAlerta` (nueva, en_revision,
  confirmada, falso_positivo, cerrada).
- Column `usuario.notificacionesUsuario` (per-user email notifications, off by default).
- Permissions `ver_alertas`, `gestionar_alertas` and `controlar_simulacion`.
- Settings: simulation rate cap, grouping window, minimum severity, digest window and the hourly
  email cap.

Removed (the experimentation platform of 0008-0011): permissions `ver_laboratorio`,
`gestionar_conjuntos_datos`, `entrenar_modelos`, `ver_todos_los_conjuntos` and
`ver_todos_los_experimentos`; the dataset, quota and registration-mode settings. The lab tables
(`conjuntoDatos`, `claseConjunto`, `entrenamiento`, `modeloEntrenado`, `clasificacionConjunto`)
and the registration and Google columns of `usuario` are kept, unused, so no stored row is lost
(the trainer worker stays for the retraining of phase 2).

Seeded profiles: Investigador -> Analista and Lector -> Auditor (by name, only when the target
name is free), with the permissions of docs/db-schema.md, section 26; audited like 0008 when the
deployment already has users.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-09
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

ORIGIN_CHECK_0011 = """("origenSolicitud" IN ('prueba', 'simulacion')
                 AND "codigoPruebaSolicitud" IS NOT NULL AND "etiquetaRealSolicitud" IS NOT NULL
                 AND "atributosSolicitud" IS NULL AND "loteSolicitud" IS NULL)
            OR ("origenSolicitud" = 'manual'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NULL)
            OR ("origenSolicitud" = 'lote'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NOT NULL)"""
ORIGIN_CHECK = """("origenSolicitud" IN ('prueba', 'simulacion')
                 AND "codigoPruebaSolicitud" IS NOT NULL AND "etiquetaRealSolicitud" IS NOT NULL
                 AND "atributosSolicitud" IS NULL AND "loteSolicitud" IS NULL
                 AND "codigoFlujoSolicitud" IS NULL)
            OR ("origenSolicitud" = 'manual'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NULL
                 AND "codigoFlujoSolicitud" IS NULL)
            OR ("origenSolicitud" = 'lote'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NOT NULL
                 AND "codigoFlujoSolicitud" IS NULL)
            OR ("origenSolicitud" = 'sensor'
                 AND "codigoPruebaSolicitud" IS NULL AND "codigoFlujoSolicitud" IS NOT NULL
                 AND "etiquetaRealSolicitud" IS NOT NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NULL)"""
NETWORK_CHECK = """("origenSolicitud" = 'sensor')
                 = ("ipOrigenSolicitud" IS NOT NULL AND "ipDestinoSolicitud" IS NOT NULL)
            AND ("origenSolicitud" = 'sensor'
                 OR ("puertoDestinoSolicitud" IS NULL AND "protocoloSolicitud" IS NULL))"""

REMOVED_PERMISSIONS = [
    (
        "ver_laboratorio",
        "Ver experimentos",
        "Ver los conjuntos de datos propios, los entrenamientos visibles y las comparaciones.",
    ),
    (
        "gestionar_conjuntos_datos",
        "Gestionar conjuntos de datos",
        "Subir, revisar y eliminar conjuntos de datos.",
    ),
    (
        "entrenar_modelos",
        "Entrenar modelos",
        "Lanzar entrenamientos (dentro del cupo por usuario) y clasificaciones de conjuntos de "
        "datos.",
    ),
    (
        "ver_todos_los_conjuntos",
        "Ver todos los conjuntos",
        "Ver los conjuntos de datos de todos los usuarios (por defecto cada usuario ve solo los "
        "propios).",
    ),
    (
        "ver_todos_los_experimentos",
        "Ver todos los experimentos",
        "Ver los resultados (métricas, tiempos e hiperparámetros) de los entrenamientos de todos "
        "los usuarios, con el nombre de su dueño. Nunca da acceso a los conjuntos de datos.",
    ),
]
NEW_PERMISSIONS = [
    (
        "ver_alertas",
        "Ver alertas",
        "Ver las alertas, su severidad, las respuestas de cada modelo y su historial.",
    ),
    (
        "gestionar_alertas",
        "Gestionar alertas",
        "Tomar, asignar y cambiar el estado de las alertas y registrar el veredicto. Quien lo "
        "tiene puede recibir notificaciones por correo.",
    ),
    (
        "controlar_simulacion",
        "Controlar la simulación",
        "Iniciar y detener el tráfico simulado (sensor) y elegir su tasa.",
    ),
]
# Permission names and descriptions reworded for the IDS: (0011 values, 0012 values).
RENAMED_PERMISSIONS = {
    "ver_panel": (
        (
            "Ver panel",
            "Ver el panel de resultados: el experimento de referencia y los entrenamientos "
            "visibles.",
        ),
        (
            "Ver panel",
            "Ver el panel de operaciones (alertas, tráfico y estado de la simulación) y la "
            "evaluación de los modelos.",
        ),
    ),
}

SETTING_KEYS_0011 = (
    "lote_tamano_maximo_mb",
    "lote_filas_maximas_qsvc",
    "conjunto_tamano_maximo_mb",
    "conjunto_atributos_minimos",
    "conjunto_clases_maximas",
    "conjunto_filas_minimas_clase",
    "conjunto_filas_maximas_entrenamiento",
    "conjunto_filas_maximas_clasificacion",
    "conjunto_retencion_dias",
    "entrenamiento_tiempo_maximo_min",
    "entrenamientos_maximos_usuario",
    "registro_usuarios",
)
REMOVED_SETTINGS = [
    ("conjunto_tamano_maximo_mb", 50, "Tamaño máximo de un conjunto subido, en MB."),
    ("conjunto_atributos_minimos", 2, "Atributos numéricos mínimos después de la limpieza."),
    ("conjunto_clases_maximas", 10, "Cantidad máxima de clases de un conjunto de entrenamiento."),
    ("conjunto_filas_minimas_clase", 10, "Filas mínimas por clase para entrenar."),
    (
        "conjunto_filas_maximas_entrenamiento",
        2000,
        "Filas máximas para entrenar; si hay más, se usa una submuestra estratificada.",
    ),
    ("conjunto_filas_maximas_clasificacion", 10000, "Filas máximas de un conjunto a clasificar."),
    ("conjunto_retencion_dias", 30, "Días que se conserva un conjunto antes de la purga."),
    (
        "entrenamientos_maximos_usuario",
        2,
        "Entrenamientos en cola o en curso permitidos por usuario; los que lo superan se rechazan.",
    ),
    (
        "registro_usuarios",
        "con_aprobacion",
        "Cómo se crean las cuentas: con_aprobacion (autorregistro que aprueba un administrador), "
        "abierto (autorregistro inmediato con el perfil por defecto) o cerrado (solo un "
        "administrador crea cuentas).",
    ),
]
NEW_SETTINGS = [
    (
        "simulacion_tasa_maxima",
        5,
        "Flujos por segundo máximos del tráfico simulado (el QSVC responde más despacio).",
    ),
    (
        "alerta_ventana_agrupacion_min",
        5,
        "Minutos en los que los flujos del mismo origen simulado y la misma familia mayoritaria "
        "se agrupan en una sola alerta.",
    ),
    (
        "notificacion_severidad_minima",
        "alta",
        "Severidad mínima que se notifica por correo: critica, alta, media o baja.",
    ),
    (
        "notificacion_ventana_min",
        5,
        "Minutos de cada resumen: las alertas de la ventana van en un solo correo.",
    ),
    (
        "notificacion_correos_maximos_hora",
        12,
        "Correos de resumen por hora como máximo (límite estricto).",
    ),
]
SETTING_KEYS_0012 = (
    "lote_tamano_maximo_mb",
    "lote_filas_maximas_qsvc",
    "entrenamiento_tiempo_maximo_min",
    *(k for k, _, _ in NEW_SETTINGS),
)

SEVERITIES = ("critica", "alta", "media", "baja")
ALERT_STATES = ("nueva", "en_revision", "confirmada", "falso_positivo", "cerrada")

# (old name, new name, new description, permissions)
PROFILES = [
    ("Administrador", "Administrador", "Acceso completo.", None),
    (
        "Investigador",
        "Analista",
        "Atiende las alertas: las toma, las revisa y registra el veredicto; clasifica flujos y "
        "consulta el historial.",
        [
            "ver_panel",
            "ver_alertas",
            "gestionar_alertas",
            "clasificar_flujos",
            "ver_historial",
            "ver_estado_sistema",
        ],
    ),
    (
        "Lector",
        "Auditor",
        "Solo lectura: alertas, historial, auditoría y estado del sistema.",
        ["ver_panel", "ver_alertas", "ver_historial", "ver_auditoria", "ver_estado_sistema"],
    ),
]
PROFILES_0011 = {
    "Administrador": (
        "Acceso completo, incluidos los límites de cómputo por usuario.",
        None,
    ),
    "Investigador": (
        "Sube conjuntos de datos, entrena, compara, clasifica y consulta su historial; ve sus "
        "experimentos y el experimento de referencia.",
        [
            "ver_panel",
            "clasificar_flujos",
            "ver_historial",
            "ver_laboratorio",
            "gestionar_conjuntos_datos",
            "entrenar_modelos",
        ],
    ),
    "Lector": (
        "Solo lectura: el experimento de referencia y los resultados de los experimentos de "
        "todos los usuarios (solo métricas, nunca los conjuntos de datos).",
        ["ver_panel", "ver_laboratorio", "ver_todos_los_experimentos"],
    ),
}
NEVER_REVOKED = ("gestionar_perfiles",)


def _audit(bind, event: str, detail: dict) -> None:
    bind.execute(
        sa.text(
            'INSERT INTO "registroEvento" ("tipoRegistroEvento", "detalleRegistroEvento") '
            'VALUES (CAST(:event AS "enumTipoEvento"), CAST(:detail AS jsonb))'
        ),
        {"event": event, "detail": json.dumps(detail, ensure_ascii=False)},
    )


def _codes(bind) -> list[str]:
    return list(
        bind.execute(
            sa.text('SELECT "codigoPermiso" FROM "permiso" ORDER BY "idPermiso"')
        ).scalars()
    )


def _profile(bind, name: str):
    return bind.execute(
        sa.text('SELECT "idPerfil", "descripcionPerfil" FROM "perfil" WHERE "nombrePerfil" = :n'),
        {"n": name},
    ).first()


def _grants(bind, profile_id: int) -> list[str]:
    return list(
        bind.execute(
            sa.text(
                'SELECT pm."codigoPermiso" FROM "perfilPermiso" pp '
                'JOIN "permiso" pm ON pm."idPermiso" = pp."idPermiso" '
                'WHERE pp."idPerfil" = :p ORDER BY pm."codigoPermiso"'
            ),
            {"p": profile_id},
        ).scalars()
    )


def _set_grants(bind, profile_id: int, codes: list[str]) -> tuple[list[str], list[str]]:
    before = set(_grants(bind, profile_id))
    target = set(codes) | (before & set(NEVER_REVOKED))
    removed, added = sorted(before - target), sorted(target - before)
    if removed:
        bind.execute(
            sa.text(
                'DELETE FROM "perfilPermiso" WHERE "idPerfil" = :p AND "idPermiso" IN '
                '(SELECT "idPermiso" FROM "permiso" WHERE "codigoPermiso" = ANY(:c))'
            ),
            {"p": profile_id, "c": removed},
        )
    if added:
        bind.execute(
            sa.text(
                'INSERT INTO "perfilPermiso" ("idPerfil", "idPermiso") '
                'SELECT :p, "idPermiso" FROM "permiso" WHERE "codigoPermiso" = ANY(:c) '
                "ON CONFLICT DO NOTHING"
            ),
            {"p": profile_id, "c": added},
        )
    return added, removed


def _apply_profiles(bind, profiles, origin: str) -> None:
    catalog = _codes(bind)
    audited = bind.execute(sa.text("SELECT count(*) FROM usuario")).scalar_one() > 0
    for old, new, description, codes in profiles:
        row = _profile(bind, old)
        if row is None:
            continue  # deleted or renamed by an administrator: left alone
        profile_id, old_description = row
        changes = {}
        if new != old and _profile(bind, new) is None:
            bind.execute(
                sa.text('UPDATE "perfil" SET "nombrePerfil" = :n WHERE "idPerfil" = :p'),
                {"n": new, "p": profile_id},
            )
            changes["nombre"] = {"antes": old, "despues": new}
        if description != old_description:
            bind.execute(
                sa.text('UPDATE "perfil" SET "descripcionPerfil" = :d WHERE "idPerfil" = :p'),
                {"d": description, "p": profile_id},
            )
            changes["descripcion"] = {"antes": old_description, "despues": description}
        name = changes.get("nombre", {}).get("despues", old)
        if changes and audited:
            _audit(
                bind,
                "modificacion_perfil",
                {
                    "idPerfil": profile_id,
                    "nombrePerfil": name,
                    "origen": origin,
                    "cambios": changes,
                },
            )
        added, removed = _set_grants(bind, profile_id, catalog if codes is None else codes)
        if (added or removed) and audited:
            _audit(
                bind,
                "cambio_permisos_perfil",
                {
                    "idPerfil": profile_id,
                    "nombrePerfil": name,
                    "origen": origin,
                    "agregados": added,
                    "quitados": removed,
                },
            )


def _rebuild_enum(type_name: str, values: tuple[str, ...], columns, suffix: str) -> None:
    bind = op.get_bind()
    op.execute(f'ALTER TYPE "{type_name}" RENAME TO "{type_name}_{suffix}"')
    postgresql.ENUM(*values, name=type_name).create(bind, checkfirst=False)
    for table, column in columns:
        op.execute(
            f'ALTER TABLE "{table}" ALTER COLUMN "{column}" TYPE "{type_name}" '
            f'USING "{column}"::text::"{type_name}"'
        )
    op.execute(f'DROP TYPE "{type_name}_{suffix}"')


def _insert_setting(key: str, value, description: str) -> None:
    op.get_bind().execute(
        sa.text(
            'INSERT INTO "configuracion" ("claveConfiguracion", "valorConfiguracion", '
            '"descripcionConfiguracion") VALUES (CAST(:k AS "enumClaveConfiguracion"), '
            "CAST(:v AS jsonb), :d)"
        ),
        {"k": key, "v": json.dumps(value), "d": description},
    )


def _permissions(bind, rows) -> None:
    for code, name, description in rows:
        bind.execute(
            sa.text(
                'INSERT INTO "permiso" ("codigoPermiso", "nombrePermiso", "descripcionPermiso") '
                "VALUES (:c, :n, :d)"
            ),
            {"c": code, "n": name, "d": description},
        )


def _drop_permissions(bind, codes: list[str]) -> None:
    bind.execute(
        sa.text(
            'DELETE FROM "perfilPermiso" WHERE "idPermiso" IN '
            '(SELECT "idPermiso" FROM "permiso" WHERE "codigoPermiso" = ANY(:c))'
        ),
        {"c": codes},
    )
    bind.execute(sa.text('DELETE FROM "permiso" WHERE "codigoPermiso" = ANY(:c)'), {"c": codes})


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(name=name, create_type=False)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE \"enumOrigenFlujo\" ADD VALUE IF NOT EXISTS 'sensor'")
    bind = op.get_bind()

    # 1. Settings: the lab and registration ones go, the IDS ones come.
    removed = [k for k, _, _ in REMOVED_SETTINGS]
    bind.execute(
        sa.text('DELETE FROM "configuracion" WHERE "claveConfiguracion"::text = ANY(:k)'),
        {"k": removed},
    )
    _rebuild_enum(
        "enumClaveConfiguracion",
        SETTING_KEYS_0012,
        [("configuracion", "claveConfiguracion")],
        "0011",
    )
    for row in NEW_SETTINGS:
        _insert_setting(*row)

    # 2. Permission catalog and seeded profiles.
    _drop_permissions(bind, [c for c, _, _ in REMOVED_PERMISSIONS])
    _permissions(bind, NEW_PERMISSIONS)
    for code, (_, (name, description)) in RENAMED_PERMISSIONS.items():
        bind.execute(
            sa.text(
                'UPDATE "permiso" SET "nombrePermiso" = :n, "descripcionPermiso" = :d '
                'WHERE "codigoPermiso" = :c'
            ),
            {"c": code, "n": name, "d": description},
        )
    _apply_profiles(bind, PROFILES, "migracion 0012")

    # 3. Flows of the simulated stream.
    op.add_column("solicitud", sa.Column("codigoFlujoSolicitud", sa.BigInteger(), nullable=True))
    op.add_column("solicitud", sa.Column("ipOrigenSolicitud", postgresql.INET(), nullable=True))
    op.add_column("solicitud", sa.Column("ipDestinoSolicitud", postgresql.INET(), nullable=True))
    op.add_column("solicitud", sa.Column("puertoDestinoSolicitud", sa.Integer(), nullable=True))
    op.add_column("solicitud", sa.Column("protocoloSolicitud", sa.Text(), nullable=True))
    op.drop_constraint(op.f("ck_solicitud_origen"), "solicitud", type_="check")
    op.create_check_constraint(op.f("ck_solicitud_origen"), "solicitud", ORIGIN_CHECK)
    op.create_check_constraint(op.f("ck_solicitud_red"), "solicitud", NETWORK_CHECK)
    op.create_check_constraint(
        op.f("ck_solicitud_puerto"),
        "solicitud",
        '"puertoDestinoSolicitud" IS NULL OR "puertoDestinoSolicitud" BETWEEN 0 AND 65535',
    )
    op.create_check_constraint(
        op.f("ck_solicitud_protocolo"),
        "solicitud",
        '"protocoloSolicitud" IS NULL OR char_length("protocoloSolicitud") BETWEEN 1 AND 20',
    )
    op.create_index(
        "ix_solicitud_codigoFlujoSolicitud",
        "solicitud",
        ["codigoFlujoSolicitud"],
        postgresql_where=sa.text('"codigoFlujoSolicitud" IS NOT NULL'),
    )

    # 4. Per-user email notifications.
    op.add_column(
        "usuario",
        sa.Column(
            "notificacionesUsuario", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )

    # 5. Alerts, their flows, verdicts and digests.
    postgresql.ENUM(*SEVERITIES, name="enumSeveridad").create(bind, checkfirst=False)
    postgresql.ENUM(*ALERT_STATES, name="enumEstadoAlerta").create(bind, checkfirst=False)
    op.create_table(
        "alerta",
        sa.Column("idAlerta", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idSolicitud", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=True),
        sa.Column("ipOrigenAlerta", postgresql.INET(), nullable=False),
        sa.Column("familiaAlerta", _enum("enumClase"), nullable=False),
        sa.Column("severidadAlerta", _enum("enumSeveridad"), nullable=False),
        sa.Column(
            "estadoAlerta",
            _enum("enumEstadoAlerta"),
            server_default=sa.text("'nueva'"),
            nullable=False,
        ),
        sa.Column("ocurrenciasAlerta", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "fechaCreacionAlerta",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "fechaUltimaAlerta",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaCierreAlerta", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fechaNotificacionAlerta", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            '("fechaCierreAlerta" IS NOT NULL) = ("estadoAlerta" = \'cerrada\')',
            name=op.f("ck_alerta_cierre"),
        ),
        sa.CheckConstraint('"ocurrenciasAlerta" >= 1', name=op.f("ck_alerta_ocurrencias")),
        sa.CheckConstraint(
            "\"familiaAlerta\" NOT IN ('Benigno', 'Ataque')", name=op.f("ck_alerta_familia")
        ),
        sa.CheckConstraint(
            '"fechaUltimaAlerta" >= "fechaCreacionAlerta"', name=op.f("ck_alerta_ultima")
        ),
        sa.ForeignKeyConstraint(
            ["idSolicitud"],
            ["solicitud.idSolicitud"],
            name=op.f("fk_alerta_idSolicitud"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_alerta_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idAlerta", name=op.f("pk_alerta")),
        sa.UniqueConstraint("idSolicitud", name=op.f("uq_alerta_idSolicitud")),
    )
    op.create_index(
        "ix_alerta_estado_fecha",
        "alerta",
        ["estadoAlerta", sa.literal_column('"fechaCreacionAlerta" DESC')],
    )
    op.create_index(
        "ix_alerta_agrupacion",
        "alerta",
        ["ipOrigenAlerta", "familiaAlerta", sa.literal_column('"fechaUltimaAlerta" DESC')],
        postgresql_where=sa.text("\"estadoAlerta\" IN ('nueva', 'en_revision')"),
    )
    op.create_index(
        "ix_alerta_idUsuario",
        "alerta",
        ["idUsuario"],
        postgresql_where=sa.text('"idUsuario" IS NOT NULL'),
    )
    op.create_index(
        "ix_alerta_notificacion",
        "alerta",
        ["fechaCreacionAlerta"],
        postgresql_where=sa.text('"fechaNotificacionAlerta" IS NULL'),
    )
    op.create_table(
        "alertaSolicitud",
        sa.Column("idAlertaSolicitud", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idAlerta", sa.BigInteger(), nullable=False),
        sa.Column("idSolicitud", sa.BigInteger(), nullable=False),
        sa.Column("severidadAlertaSolicitud", _enum("enumSeveridad"), nullable=False),
        sa.Column(
            "fechaAlertaSolicitud",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["idAlerta"],
            ["alerta.idAlerta"],
            name=op.f("fk_alertaSolicitud_idAlerta"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["idSolicitud"],
            ["solicitud.idSolicitud"],
            name=op.f("fk_alertaSolicitud_idSolicitud"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("idAlertaSolicitud", name=op.f("pk_alertaSolicitud")),
        sa.UniqueConstraint("idSolicitud", name=op.f("uq_alertaSolicitud_idSolicitud")),
    )
    op.create_index(op.f("ix_alertaSolicitud_idAlerta"), "alertaSolicitud", ["idAlerta"])
    op.create_table(
        "veredicto",
        sa.Column("idVeredicto", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idAlerta", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("claseVeredicto", _enum("enumClase"), nullable=False),
        sa.Column("comentarioVeredicto", sa.Text(), nullable=True),
        sa.Column(
            "fechaVeredicto",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("\"claseVeredicto\" <> 'Ataque'", name=op.f("ck_veredicto_clase")),
        sa.CheckConstraint(
            '"comentarioVeredicto" IS NULL'
            ' OR char_length("comentarioVeredicto") BETWEEN 1 AND 2000',
            name=op.f("ck_veredicto_comentario"),
        ),
        sa.ForeignKeyConstraint(
            ["idAlerta"],
            ["alerta.idAlerta"],
            name=op.f("fk_veredicto_idAlerta"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_veredicto_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idVeredicto", name=op.f("pk_veredicto")),
        sa.UniqueConstraint("idAlerta", name=op.f("uq_veredicto_idAlerta")),
    )
    op.create_table(
        "notificacion",
        sa.Column("idNotificacion", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column(
            "fechaNotificacion",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("alertasNotificacion", sa.Integer(), nullable=False),
        sa.Column("destinatariosNotificacion", sa.Integer(), nullable=False),
        sa.Column("enviadosNotificacion", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            '"alertasNotificacion" >= 1 AND "destinatariosNotificacion" >= 0 '
            'AND "enviadosNotificacion" BETWEEN 0 AND "destinatariosNotificacion"',
            name=op.f("ck_notificacion_cantidades"),
        ),
        sa.PrimaryKeyConstraint("idNotificacion", name=op.f("pk_notificacion")),
    )
    op.create_index(
        "ix_notificacion_fecha", "notificacion", [sa.literal_column('"fechaNotificacion" DESC')]
    )
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")


def downgrade() -> None:
    """Back to 0011. Alerts, verdicts and digests cannot be kept (their tables go); refused if
    the stream already created requests."""
    bind = op.get_bind()
    used = bind.execute(
        sa.text("SELECT count(*) FROM solicitud WHERE \"origenSolicitud\"::text = 'sensor'")
    ).scalar_one()
    if used:
        raise RuntimeError(
            "No se puede bajar de 0012: hay solicitudes del tráfico simulado (origen sensor)."
        )
    op.drop_index("ix_notificacion_fecha", table_name="notificacion")
    op.drop_table("notificacion")
    op.drop_table("veredicto")
    op.drop_index(op.f("ix_alertaSolicitud_idAlerta"), table_name="alertaSolicitud")
    op.drop_table("alertaSolicitud")
    for index in (
        "ix_alerta_notificacion",
        "ix_alerta_idUsuario",
        "ix_alerta_agrupacion",
        "ix_alerta_estado_fecha",
    ):
        op.drop_index(index, table_name="alerta")
    op.drop_table("alerta")
    op.execute('DROP TYPE "enumEstadoAlerta"')
    op.execute('DROP TYPE "enumSeveridad"')
    op.drop_column("usuario", "notificacionesUsuario")

    op.drop_index("ix_solicitud_codigoFlujoSolicitud", table_name="solicitud")
    for name in ("ck_solicitud_protocolo", "ck_solicitud_puerto", "ck_solicitud_red"):
        op.drop_constraint(op.f(name), "solicitud", type_="check")
    op.drop_constraint(op.f("ck_solicitud_origen"), "solicitud", type_="check")
    for column in (
        "protocoloSolicitud",
        "puertoDestinoSolicitud",
        "ipDestinoSolicitud",
        "ipOrigenSolicitud",
        "codigoFlujoSolicitud",
    ):
        op.drop_column("solicitud", column)
    _rebuild_enum(
        "enumOrigenFlujo",
        ("prueba", "manual", "lote", "simulacion"),
        [("solicitud", "origenSolicitud")],
        "0012",
    )
    op.create_check_constraint(op.f("ck_solicitud_origen"), "solicitud", ORIGIN_CHECK_0011)

    # Permissions and profiles as 0011 left them.
    _drop_permissions(bind, [c for c, _, _ in NEW_PERMISSIONS])
    _permissions(bind, REMOVED_PERMISSIONS)
    for code, ((name, description), _) in RENAMED_PERMISSIONS.items():
        bind.execute(
            sa.text(
                'UPDATE "permiso" SET "nombrePermiso" = :n, "descripcionPermiso" = :d '
                'WHERE "codigoPermiso" = :c'
            ),
            {"c": code, "n": name, "d": description},
        )
    back = [(new, old, *PROFILES_0011[old]) for old, new, _, _ in PROFILES]
    _apply_profiles(bind, back, "migracion 0012 (vuelta atrás)")

    # Settings.
    new = [k for k, _, _ in NEW_SETTINGS]
    bind.execute(
        sa.text('DELETE FROM "configuracion" WHERE "claveConfiguracion"::text = ANY(:k)'),
        {"k": new},
    )
    _rebuild_enum(
        "enumClaveConfiguracion",
        SETTING_KEYS_0011,
        [("configuracion", "claveConfiguracion")],
        "0012",
    )
    for row in REMOVED_SETTINGS:
        _insert_setting(*row)
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
