"""Contract 2.4.0: user email and password recovery (usuario columns, 4 event types).

- `correoUsuario`: optional, stored trimmed and lower-cased (so the unique constraint is
  case-insensitive), 3–254 characters, one "@" with a dot in the domain.
- One recovery at most per user, as columns of `usuario` (no new table): the SHA-256 of the
  one-time link token, the HMAC-SHA256 of the 6-digit code (keyed with SESSION_SECRET), its
  expiry and the failed code attempts. All three recovery values are present or all absent.
  The history of requests and resets lives in `registroEvento`; the rate limits are computed
  from it (per account and per IP), so no counters are stored.
- enumTipoEvento: solicitud_recuperacion, restablecimiento_contrasena, envio_correo,
  fallo_envio_correo (added in an autocommit block, like 0002).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

NEW_EVENTS = (
    "solicitud_recuperacion",
    "restablecimiento_contrasena",
    "envio_correo",
    "fallo_envio_correo",
)
SHA256 = "~ '^[0-9a-f]{64}$'"
EMAIL_CHECK = (
    '"correoUsuario" IS NULL OR (char_length("correoUsuario") BETWEEN 3 AND 254 '
    'AND "correoUsuario" = lower(btrim("correoUsuario")) '
    "AND \"correoUsuario\" ~ '^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$')"
)
RECOVERY_CHECK = (
    '("hashTokenRecuperacionUsuario" IS NULL) = ("hashCodigoRecuperacionUsuario" IS NULL) '
    'AND ("hashTokenRecuperacionUsuario" IS NULL) = '
    '("fechaVencimientoRecuperacionUsuario" IS NULL)'
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in NEW_EVENTS:
            op.execute(f"ALTER TYPE \"enumTipoEvento\" ADD VALUE IF NOT EXISTS '{value}'")
    op.add_column("usuario", sa.Column("correoUsuario", sa.Text(), nullable=True))
    op.add_column("usuario", sa.Column("hashTokenRecuperacionUsuario", sa.CHAR(64), nullable=True))
    op.add_column("usuario", sa.Column("hashCodigoRecuperacionUsuario", sa.CHAR(64), nullable=True))
    op.add_column(
        "usuario",
        sa.Column("fechaVencimientoRecuperacionUsuario", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "usuario",
        sa.Column(
            "intentosRecuperacionUsuario",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.create_check_constraint(op.f("ck_usuario_correo"), "usuario", EMAIL_CHECK)
    op.create_check_constraint(
        op.f("ck_usuario_hash_token_recuperacion"),
        "usuario",
        f'"hashTokenRecuperacionUsuario" IS NULL OR "hashTokenRecuperacionUsuario" {SHA256}',
    )
    op.create_check_constraint(
        op.f("ck_usuario_hash_codigo_recuperacion"),
        "usuario",
        f'"hashCodigoRecuperacionUsuario" IS NULL OR "hashCodigoRecuperacionUsuario" {SHA256}',
    )
    op.create_check_constraint(op.f("ck_usuario_recuperacion"), "usuario", RECOVERY_CHECK)
    op.create_check_constraint(
        op.f("ck_usuario_intentos_recuperacion"),
        "usuario",
        '"intentosRecuperacionUsuario" BETWEEN 0 AND 5',
    )
    op.create_unique_constraint(op.f("uq_usuario_correoUsuario"), "usuario", ["correoUsuario"])
    op.create_unique_constraint(
        op.f("uq_usuario_hashTokenRecuperacionUsuario"),
        "usuario",
        ["hashTokenRecuperacionUsuario"],
    )


def downgrade() -> None:
    op.drop_constraint(op.f("uq_usuario_hashTokenRecuperacionUsuario"), "usuario", type_="unique")
    op.drop_constraint(op.f("uq_usuario_correoUsuario"), "usuario", type_="unique")
    for name in (
        "ck_usuario_intentos_recuperacion",
        "ck_usuario_recuperacion",
        "ck_usuario_hash_codigo_recuperacion",
        "ck_usuario_hash_token_recuperacion",
        "ck_usuario_correo",
    ):
        op.drop_constraint(op.f(name), "usuario", type_="check")
    for column in (
        "intentosRecuperacionUsuario",
        "fechaVencimientoRecuperacionUsuario",
        "hashCodigoRecuperacionUsuario",
        "hashTokenRecuperacionUsuario",
        "correoUsuario",
    ):
        op.drop_column("usuario", column)
    # PostgreSQL cannot remove enum values: rebuild enumTipoEvento without the 4 new ones.
    bind = op.get_bind()
    used = bind.execute(
        sa.text(
            'SELECT count(*) FROM "registroEvento" WHERE "tipoRegistroEvento"::text = ANY(:v)'
        ).bindparams(v=list(NEW_EVENTS))
    ).scalar_one()
    if used:
        raise RuntimeError(
            "No se puede bajar de 0005: el registro de eventos ya usa los tipos nuevos "
            "(recuperación de contraseña y correo)."
        )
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
    op.execute('ALTER TYPE "enumTipoEvento" RENAME TO "enumTipoEvento_0005"')
    postgresql.ENUM(*kept, name="enumTipoEvento").create(bind, checkfirst=False)
    op.execute(
        'ALTER TABLE "registroEvento" ALTER COLUMN "tipoRegistroEvento" TYPE "enumTipoEvento" '
        'USING "tipoRegistroEvento"::text::"enumTipoEvento"'
    )
    op.execute('DROP TYPE "enumTipoEvento_0005"')
    op.execute('ALTER TABLE "registroEvento" ENABLE TRIGGER "trg_registroEvento_soloInsercion"')
