"""Contract 3.0.0: RisQit as an experimentation platform (replanteo of 01/12/2026).

The application is no longer presented as an operational IDS, so the operational features go:

- Tables `comentarioAlerta`, `alerta` and `retroalimentacion` are dropped, with the enum types
  only they used (`enumEstadoAlerta`, `enumOrigenRetroalimentacion`).
- Permissions `ver_alertas`, `gestionar_alertas`, `registrar_retroalimentacion` and
  `ejecutar_simulacion` are removed (with their profile grants).
- Setting `simulacion_tasa_maxima` is removed and `enumClaveConfiguracion` rebuilt without it.

Kept on purpose (documented in docs/decisiones-replanteo.md): the `simulacion` value of
`enumOrigenFlujo` (requests created by past simulations stay in the history) and the alert,
verdict and simulation values of `enumTipoEvento` (the audit log is append-only).

Added:

- Permission `ver_todos_los_experimentos`: the results (metrics only, never the datasets) of
  every user's lab trainings.
- Setting `entrenamientos_maximos_usuario` (default 2): queued + running trainings per user;
  a training beyond it is rejected and audited with the new event `rechazo_entrenamiento`.
- Column `modelo.artefactoVerificadoModelo`: false for a reference-experiment model registered
  only from the committed results (results/referencia/), without its artifact.

Seeded profiles: Analista -> Investigador and Auditor -> Lector (renamed by name, only when the
target name is free); their permissions are set to the new definition (docs/db-schema.md,
section 22). In a deployment that already has users, every change to a profile is recorded in
the audit log (`modificacion_perfil`, `cambio_permisos_perfil`, "origen": "migracion 0008"),
like 0007.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-01
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

NEW_EVENTS = ("rechazo_entrenamiento",)
REMOVED_PERMISSIONS = [
    ("ver_alertas", "Ver alertas", "Ver alertas, sus comentarios y su severidad; exportarlas."),
    (
        "gestionar_alertas",
        "Gestionar alertas",
        "Asignar, cambiar el estado, comentar y cerrar alertas con un veredicto.",
    ),
    (
        "registrar_retroalimentacion",
        "Registrar retroalimentación",
        "Marcar clasificaciones como correctas o incorrectas y exportar la retroalimentación.",
    ),
    (
        "ejecutar_simulacion",
        "Ejecutar simulación",
        "Iniciar y detener la simulación en vivo y ver su feed.",
    ),
]
NEW_PERMISSION = (
    "ver_todos_los_experimentos",
    "Ver todos los experimentos",
    "Ver los resultados (métricas, tiempos e hiperparámetros) de los entrenamientos de todos los "
    "usuarios, con el nombre de su dueño. Nunca da acceso a los conjuntos de datos.",
)
# New names and descriptions of permissions whose meaning is now worded as experiments.
RENAMED_PERMISSIONS = {
    "ver_panel": (
        ("Ver panel", "Ver el tablero de métricas y los modelos registrados."),
        (
            "Ver panel",
            "Ver el panel de resultados: el experimento de referencia y los entrenamientos "
            "visibles.",
        ),
    ),
    "ver_laboratorio": (
        ("Ver laboratorio", "Ver fichas de conjuntos de datos, entrenamientos y comparaciones."),
        (
            "Ver experimentos",
            "Ver los conjuntos de datos propios, los entrenamientos visibles y las comparaciones.",
        ),
    ),
    "entrenar_modelos": (
        ("Entrenar modelos", "Lanzar entrenamientos y clasificaciones de conjuntos de datos."),
        (
            "Entrenar modelos",
            "Lanzar entrenamientos (dentro del cupo por usuario) y clasificaciones de conjuntos "
            "de datos.",
        ),
    ),
}

OLD_SETTING = ("simulacion_tasa_maxima", 20, "Flujos por segundo máximos de la simulación en vivo.")
NEW_SETTING = (
    "entrenamientos_maximos_usuario",
    2,
    "Entrenamientos en cola o en curso permitidos por usuario; los que lo superan se rechazan.",
)
SETTING_KEYS_0007 = (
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
    "simulacion_tasa_maxima",
)
SETTING_KEYS_0008 = (
    *(k for k in SETTING_KEYS_0007 if k != OLD_SETTING[0]),
    NEW_SETTING[0],
)

# (old name, new name, new description, permissions)
PROFILES = [
    (
        "Administrador",
        "Administrador",
        "Acceso completo, incluidos los límites de cómputo por usuario.",
        None,  # None = every permission of the catalog
    ),
    (
        "Analista",
        "Investigador",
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
    (
        "Auditor",
        "Lector",
        "Solo lectura: el experimento de referencia y los resultados de los experimentos de "
        "todos los usuarios (solo métricas, nunca los conjuntos de datos).",
        ["ver_panel", "ver_laboratorio", "ver_todos_los_experimentos"],
    ),
]
# Permissions of the seeded profiles as 0007 left them (for the downgrade).
PROFILES_0007 = {
    "Administrador": None,
    "Analista": [
        "ver_panel",
        "clasificar_flujos",
        "ver_historial",
        "ver_alertas",
        "gestionar_alertas",
        "registrar_retroalimentacion",
        "ejecutar_simulacion",
        "ver_laboratorio",
        "gestionar_conjuntos_datos",
        "entrenar_modelos",
    ],
    "Auditor": [
        "ver_panel",
        "ver_historial",
        "ver_auditoria",
        "ver_alertas",
        "ver_laboratorio",
        "ver_estado_sistema",
        "ver_todos_los_conjuntos",
    ],
}
DESCRIPTIONS_0007 = {
    "Administrador": "Acceso completo.",
    "Analista": "Panel, clasificación e historial.",
    "Auditor": "Panel, historial y auditoría; solo lectura.",
}
# Never taken away by this migration: the guard trigger requires an active user who can manage
# profiles, and an edited profile might be the only one granting it.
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
    # Audited only in a deployment that already has users (like 0007): on a fresh install the
    # seeds are simply the new ones, as with every earlier migration's seeds.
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


def _rebuild_setting_enum(values: tuple[str, ...], suffix: str) -> None:
    bind = op.get_bind()
    op.execute(f'ALTER TYPE "enumClaveConfiguracion" RENAME TO "enumClaveConfiguracion_{suffix}"')
    postgresql.ENUM(*values, name="enumClaveConfiguracion").create(bind, checkfirst=False)
    op.execute(
        'ALTER TABLE "configuracion" ALTER COLUMN "claveConfiguracion" '
        'TYPE "enumClaveConfiguracion" USING "claveConfiguracion"::text::"enumClaveConfiguracion"'
    )
    op.execute(f'DROP TYPE "enumClaveConfiguracion_{suffix}"')


def _insert_setting(key: str, value: int, description: str) -> None:
    op.get_bind().execute(
        sa.text(
            'INSERT INTO "configuracion" ("claveConfiguracion", "valorConfiguracion", '
            '"descripcionConfiguracion") VALUES (CAST(:k AS "enumClaveConfiguracion"), '
            "CAST(:v AS jsonb), :d)"
        ),
        {"k": key, "v": json.dumps(value), "d": description},
    )


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in NEW_EVENTS:
            op.execute(f"ALTER TYPE \"enumTipoEvento\" ADD VALUE IF NOT EXISTS '{value}'")
    bind = op.get_bind()

    # 1. Alerts and verdicts.
    op.drop_index("ix_comentarioAlerta_idAlerta_fecha", table_name="comentarioAlerta")
    op.drop_table("comentarioAlerta")
    op.drop_index("ix_alerta_estado_fecha", table_name="alerta")
    op.drop_index("ix_alerta_idUsuario", table_name="alerta")
    op.drop_table("alerta")
    op.drop_table("retroalimentacion")
    op.execute('DROP TYPE "enumEstadoAlerta"')
    op.execute('DROP TYPE "enumOrigenRetroalimentacion"')

    # 2. Settings: the simulation rate goes, the per-user training quota comes.
    bind.execute(
        sa.text('DELETE FROM "configuracion" WHERE "claveConfiguracion"::text = :k'),
        {"k": OLD_SETTING[0]},
    )
    _rebuild_setting_enum(SETTING_KEYS_0008, "0007")
    _insert_setting(*NEW_SETTING)

    # 3. Permission catalog.
    removed = [c for c, _, _ in REMOVED_PERMISSIONS]
    bind.execute(
        sa.text(
            'DELETE FROM "perfilPermiso" WHERE "idPermiso" IN '
            '(SELECT "idPermiso" FROM "permiso" WHERE "codigoPermiso" = ANY(:c))'
        ),
        {"c": removed},
    )
    bind.execute(sa.text('DELETE FROM "permiso" WHERE "codigoPermiso" = ANY(:c)'), {"c": removed})
    bind.execute(
        sa.text(
            'INSERT INTO "permiso" ("codigoPermiso", "nombrePermiso", "descripcionPermiso") '
            "VALUES (:c, :n, :d)"
        ),
        dict(zip(("c", "n", "d"), NEW_PERMISSION, strict=True)),
    )
    for code, (_, (name, description)) in RENAMED_PERMISSIONS.items():
        bind.execute(
            sa.text(
                'UPDATE "permiso" SET "nombrePermiso" = :n, "descripcionPermiso" = :d '
                'WHERE "codigoPermiso" = :c'
            ),
            {"c": code, "n": name, "d": description},
        )

    # 4. Seeded profiles.
    _apply_profiles(bind, PROFILES, "migracion 0008")

    # 5. Reference-experiment models registered without their artifact.
    op.add_column(
        "modelo",
        sa.Column(
            "artefactoVerificadoModelo",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")


def downgrade() -> None:
    """Restores the 0007 structure. The dropped alerts, comments and verdicts cannot come back:
    their tables are recreated empty."""
    bind = op.get_bind()
    used = bind.execute(
        sa.text(
            'SELECT count(*) FROM "registroEvento" WHERE "tipoRegistroEvento"::text = ANY(:v)'
        ).bindparams(v=list(NEW_EVENTS))
    ).scalar_one()
    if used:
        raise RuntimeError(
            "No se puede bajar de 0008: el registro de eventos ya usa el tipo "
            "rechazo_entrenamiento."
        )
    results_only = bind.execute(
        sa.text('SELECT count(*) FROM "modelo" WHERE NOT "artefactoVerificadoModelo"')
    ).scalar_one()
    if results_only:
        raise RuntimeError(
            "No se puede bajar de 0008: hay modelos registrados sin artefacto (solo resultados)."
        )
    op.drop_column("modelo", "artefactoVerificadoModelo")

    # enumTipoEvento without rechazo_entrenamiento (rebuilt like 0007's downgrade).
    kept = [
        r[0]
        for r in bind.execute(
            sa.text(
                "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
                "WHERE t.typname = 'enumTipoEvento' ORDER BY e.enumsortorder"
            )
        )
        if r[0] not in NEW_EVENTS
    ]
    op.execute('ALTER TABLE "registroEvento" DISABLE TRIGGER "trg_registroEvento_soloInsercion"')
    op.execute('ALTER TYPE "enumTipoEvento" RENAME TO "enumTipoEvento_0008"')
    postgresql.ENUM(*kept, name="enumTipoEvento").create(bind, checkfirst=False)
    op.execute(
        'ALTER TABLE "registroEvento" ALTER COLUMN "tipoRegistroEvento" TYPE "enumTipoEvento" '
        'USING "tipoRegistroEvento"::text::"enumTipoEvento"'
    )
    op.execute('DROP TYPE "enumTipoEvento_0008"')
    op.execute('ALTER TABLE "registroEvento" ENABLE TRIGGER "trg_registroEvento_soloInsercion"')

    # Profiles back to their 0007 names and grants (after restoring the old permissions).
    for code, name, description in REMOVED_PERMISSIONS:
        bind.execute(
            sa.text(
                'INSERT INTO "permiso" ("codigoPermiso", "nombrePermiso", "descripcionPermiso") '
                "VALUES (:c, :n, :d)"
            ),
            {"c": code, "n": name, "d": description},
        )
    for code, ((name, description), _) in RENAMED_PERMISSIONS.items():
        bind.execute(
            sa.text(
                'UPDATE "permiso" SET "nombrePermiso" = :n, "descripcionPermiso" = :d '
                'WHERE "codigoPermiso" = :c'
            ),
            {"c": code, "n": name, "d": description},
        )
    bind.execute(
        sa.text(
            'DELETE FROM "perfilPermiso" WHERE "idPermiso" IN '
            '(SELECT "idPermiso" FROM "permiso" WHERE "codigoPermiso" = :c)'
        ),
        {"c": NEW_PERMISSION[0]},
    )
    bind.execute(
        sa.text('DELETE FROM "permiso" WHERE "codigoPermiso" = :c'), {"c": NEW_PERMISSION[0]}
    )
    back = [(new, old, DESCRIPTIONS_0007[old], PROFILES_0007[old]) for old, new, _, _ in PROFILES]
    _apply_profiles(bind, back, "migracion 0008 (vuelta atrás)")

    # Settings.
    bind.execute(
        sa.text('DELETE FROM "configuracion" WHERE "claveConfiguracion"::text = :k'),
        {"k": NEW_SETTING[0]},
    )
    _rebuild_setting_enum(SETTING_KEYS_0007, "0008")
    _insert_setting(*OLD_SETTING)

    # Alert and verdict tables, empty.
    postgresql.ENUM(
        "nueva", "en_revision", "confirmada", "falso_positivo", name="enumEstadoAlerta"
    ).create(bind, checkfirst=False)
    postgresql.ENUM("alerta", "historial", name="enumOrigenRetroalimentacion").create(
        bind, checkfirst=False
    )

    def enum(name: str) -> postgresql.ENUM:
        return postgresql.ENUM(name=name, create_type=False)

    op.create_table(
        "alerta",
        sa.Column("idAlerta", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idSolicitud", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=True),
        sa.Column(
            "estadoAlerta",
            enum("enumEstadoAlerta"),
            server_default=sa.text("'nueva'"),
            nullable=False,
        ),
        sa.Column(
            "fechaCreacionAlerta",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaCierreAlerta", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(\"fechaCierreAlerta\" IS NOT NULL)\n            = (\"estadoAlerta\" IN ('confirmada', 'falso_positivo'))",
            name=op.f("ck_alerta_cierre"),
        ),
        sa.ForeignKeyConstraint(
            ["idSolicitud"],
            ["solicitud.idSolicitud"],
            name=op.f("fk_alerta_idSolicitud"),
            ondelete="RESTRICT",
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
        unique=False,
    )
    op.create_index(
        "ix_alerta_idUsuario",
        "alerta",
        ["idUsuario"],
        unique=False,
        postgresql_where=sa.text('"idUsuario" IS NOT NULL'),
    )
    op.create_table(
        "comentarioAlerta",
        sa.Column("idComentarioAlerta", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idAlerta", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("textoComentarioAlerta", sa.Text(), nullable=False),
        sa.Column(
            "fechaComentarioAlerta",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            'char_length("textoComentarioAlerta") BETWEEN 1 AND 2000',
            name=op.f("ck_comentarioAlerta_texto"),
        ),
        sa.ForeignKeyConstraint(
            ["idAlerta"],
            ["alerta.idAlerta"],
            name=op.f("fk_comentarioAlerta_idAlerta"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_comentarioAlerta_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idComentarioAlerta", name=op.f("pk_comentarioAlerta")),
    )
    op.create_index(
        "ix_comentarioAlerta_idAlerta_fecha",
        "comentarioAlerta",
        ["idAlerta", "fechaComentarioAlerta"],
        unique=False,
    )
    op.create_table(
        "retroalimentacion",
        sa.Column("idRetroalimentacion", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idSolicitud", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("claseRetroalimentacion", enum("enumClase"), nullable=False),
        sa.Column("origenRetroalimentacion", enum("enumOrigenRetroalimentacion"), nullable=False),
        sa.Column(
            "fechaRetroalimentacion",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["idSolicitud"],
            ["solicitud.idSolicitud"],
            name=op.f("fk_retroalimentacion_idSolicitud"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_retroalimentacion_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idRetroalimentacion", name=op.f("pk_retroalimentacion")),
        sa.UniqueConstraint("idSolicitud", name=op.f("uq_retroalimentacion_idSolicitud")),
    )
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
