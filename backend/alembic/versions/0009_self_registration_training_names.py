"""Contract 3.1.0: self-registration with approval, and editable training names (02/12/2026).

Self-registration (RF-AUT-04):

- enumEstadoUsuario (pendiente, activo, rechazado) and three `usuario` columns:
  `estadoUsuario` (default 'activo', so every existing and admin-created account stays as it
  was), `motivoRegistroUsuario` (the answer to "¿Para qué vas a usar la plataforma?", only for
  self-registered accounts) and `motivoRechazoUsuario` (the administrator's optional note).
  `activoUsuario` keeps its meaning (the administrator's on/off switch); a CHECK constraint
  allows it to be true only for an `activo` account, so a pending or rejected account can never
  log in, recover its password or count for the profile-manager guard rail.
- Setting `registro_usuarios` (con_aprobacion | abierto | cerrado; default con_aprobacion), the
  first setting whose value is a string.
- enumTipoEvento: solicitud_registro, aprobacion_registro, rechazo_registro and
  modificacion_entrenamiento.

Training names and filters (RF-LAB-04): `entrenamiento.nombreEntrenamiento` (1 to 120 characters, trimmed),
filled for the existing trainings with the dataset name and the creation date in Argentina time,
the same default the application uses for new ones.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-02
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

NEW_EVENTS = (
    "solicitud_registro",
    "aprobacion_registro",
    "rechazo_registro",
    "modificacion_entrenamiento",
)
STATES = ("pendiente", "activo", "rechazado")
SETTING = (
    "registro_usuarios",
    "con_aprobacion",
    "Registro de usuarios: con_aprobacion (cada cuenta nueva espera la aprobación de un "
    "administrador), abierto (la cuenta queda activa con el perfil Investigador) o cerrado (solo "
    "los administradores crean cuentas).",
)
SETTING_KEYS_0008 = (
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
)
CHECKS = {
    "ck_usuario_estado": '"estadoUsuario" = \'activo\' OR NOT "activoUsuario"',
    "ck_usuario_motivo_registro": (
        '"motivoRegistroUsuario" IS NULL OR (char_length("motivoRegistroUsuario") '
        'BETWEEN 1 AND 500 AND "motivoRegistroUsuario" = btrim("motivoRegistroUsuario"))'
    ),
    "ck_usuario_pendiente_motivo": (
        '"estadoUsuario" <> \'pendiente\' OR "motivoRegistroUsuario" IS NOT NULL'
    ),
    "ck_usuario_motivo_rechazo": (
        '"motivoRechazoUsuario" IS NULL OR ("estadoUsuario" = \'rechazado\' '
        'AND char_length("motivoRechazoUsuario") BETWEEN 1 AND 500 '
        'AND "motivoRechazoUsuario" = btrim("motivoRechazoUsuario"))'
    ),
}
TRAINING_NAME_CHECK = (
    'char_length("nombreEntrenamiento") BETWEEN 1 AND 120'
    ' AND "nombreEntrenamiento" = btrim("nombreEntrenamiento")'
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in NEW_EVENTS:
            op.execute(f"ALTER TYPE \"enumTipoEvento\" ADD VALUE IF NOT EXISTS '{value}'")
        op.execute(f"ALTER TYPE \"enumClaveConfiguracion\" ADD VALUE IF NOT EXISTS '{SETTING[0]}'")
    bind = op.get_bind()

    # 1. Account state and the registration texts.
    postgresql.ENUM(*STATES, name="enumEstadoUsuario").create(bind, checkfirst=False)
    op.add_column(
        "usuario",
        sa.Column(
            "estadoUsuario",
            postgresql.ENUM(name="enumEstadoUsuario", create_type=False),
            server_default=sa.text("'activo'"),
            nullable=False,
        ),
    )
    op.add_column("usuario", sa.Column("motivoRegistroUsuario", sa.Text(), nullable=True))
    op.add_column("usuario", sa.Column("motivoRechazoUsuario", sa.Text(), nullable=True))
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(name), "usuario", condition)

    # 2. The registration mode.
    bind.execute(
        sa.text(
            'INSERT INTO "configuracion" ("claveConfiguracion", "valorConfiguracion", '
            '"descripcionConfiguracion") VALUES (CAST(:k AS "enumClaveConfiguracion"), '
            "CAST(:v AS jsonb), :d)"
        ),
        {"k": SETTING[0], "v": json.dumps(SETTING[1]), "d": SETTING[2]},
    )

    # 3. Training names: dataset name (at most 98 characters) + " · " + local creation date.
    op.add_column("entrenamiento", sa.Column("nombreEntrenamiento", sa.Text(), nullable=True))
    op.execute(
        'UPDATE "entrenamiento" e SET "nombreEntrenamiento" = '
        "btrim(left(c.\"nombreConjuntoDatos\", 98)) || ' · ' || "
        "to_char(e.\"fechaCreacionEntrenamiento\" AT TIME ZONE 'America/Argentina/Buenos_Aires', "
        "'DD/MM/YYYY HH24:MI') "
        'FROM "conjuntoDatos" c WHERE c."idConjuntoDatos" = e."idConjuntoDatos"'
    )
    op.alter_column("entrenamiento", "nombreEntrenamiento", nullable=False)
    op.create_check_constraint(
        op.f("ck_entrenamiento_nombre"), "entrenamiento", TRAINING_NAME_CHECK
    )
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(
        sa.text(
            'SELECT count(*) FROM "registroEvento" WHERE "tipoRegistroEvento"::text = ANY(:v)'
        ).bindparams(v=list(NEW_EVENTS))
    ).scalar_one()
    if used:
        raise RuntimeError(
            "No se puede bajar de 0009: el registro de eventos ya usa los tipos de evento del "
            "registro de usuarios o del cambio de nombre de un entrenamiento."
        )
    not_active = bind.execute(
        sa.text('SELECT count(*) FROM "usuario" WHERE "estadoUsuario" <> \'activo\'')
    ).scalar_one()
    if not_active:
        raise RuntimeError(
            "No se puede bajar de 0009: hay cuentas pendientes de aprobación o rechazadas."
        )

    op.drop_constraint(op.f("ck_entrenamiento_nombre"), "entrenamiento", type_="check")
    op.drop_column("entrenamiento", "nombreEntrenamiento")

    bind.execute(
        sa.text('DELETE FROM "configuracion" WHERE "claveConfiguracion"::text = :k'),
        {"k": SETTING[0]},
    )
    op.execute('ALTER TYPE "enumClaveConfiguracion" RENAME TO "enumClaveConfiguracion_0009"')
    postgresql.ENUM(*SETTING_KEYS_0008, name="enumClaveConfiguracion").create(
        bind, checkfirst=False
    )
    op.execute(
        'ALTER TABLE "configuracion" ALTER COLUMN "claveConfiguracion" '
        'TYPE "enumClaveConfiguracion" USING "claveConfiguracion"::text::"enumClaveConfiguracion"'
    )
    op.execute('DROP TYPE "enumClaveConfiguracion_0009"')

    for name in CHECKS:
        op.drop_constraint(op.f(name), "usuario", type_="check")
    op.drop_column("usuario", "motivoRechazoUsuario")
    op.drop_column("usuario", "motivoRegistroUsuario")
    op.drop_column("usuario", "estadoUsuario")
    op.execute('DROP TYPE "enumEstadoUsuario"')

    # PostgreSQL cannot remove enum values: rebuild enumTipoEvento without the new ones.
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
    op.execute('ALTER TYPE "enumTipoEvento" RENAME TO "enumTipoEvento_0009"')
    postgresql.ENUM(*kept, name="enumTipoEvento").create(bind, checkfirst=False)
    op.execute(
        'ALTER TABLE "registroEvento" ALTER COLUMN "tipoRegistroEvento" TYPE "enumTipoEvento" '
        'USING "tipoRegistroEvento"::text::"enumTipoEvento"'
    )
    op.execute('DROP TYPE "enumTipoEvento_0009"')
    op.execute('ALTER TABLE "registroEvento" ENABLE TRIGGER "trg_registroEvento_soloInsercion"')
