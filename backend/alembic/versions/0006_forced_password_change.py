"""Contract 2.5.0: forced password change on first login (one usuario column, 1 event type).

- `debeCambiarContrasenaUsuario`: true while the user still has a password chosen by an
  administrator (account created or password reset from Usuarios). Every route except
  GET /api/auth/me, POST /api/auth/password and POST /api/auth/logout answers 403 until the
  user chooses their own. Existing users keep false.
- enumTipoEvento: cambio_contrasena_obligatorio (added in an autocommit block, like 0002).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

NEW_EVENTS = ("cambio_contrasena_obligatorio",)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in NEW_EVENTS:
            op.execute(f"ALTER TYPE \"enumTipoEvento\" ADD VALUE IF NOT EXISTS '{value}'")
    op.add_column(
        "usuario",
        sa.Column(
            "debeCambiarContrasenaUsuario",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("usuario", "debeCambiarContrasenaUsuario")
    # PostgreSQL cannot remove enum values: rebuild enumTipoEvento without the new one.
    bind = op.get_bind()
    used = bind.execute(
        sa.text(
            'SELECT count(*) FROM "registroEvento" WHERE "tipoRegistroEvento"::text = ANY(:v)'
        ).bindparams(v=list(NEW_EVENTS))
    ).scalar_one()
    if used:
        raise RuntimeError(
            "No se puede bajar de 0006: el registro de eventos ya usa el tipo "
            "cambio_contrasena_obligatorio."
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
    op.execute('ALTER TYPE "enumTipoEvento" RENAME TO "enumTipoEvento_0006"')
    postgresql.ENUM(*kept, name="enumTipoEvento").create(bind, checkfirst=False)
    op.execute(
        'ALTER TABLE "registroEvento" ALTER COLUMN "tipoRegistroEvento" TYPE "enumTipoEvento" '
        'USING "tipoRegistroEvento"::text::"enumTipoEvento"'
    )
    op.execute('DROP TYPE "enumTipoEvento_0006"')
    op.execute('ALTER TABLE "registroEvento" ENABLE TRIGGER "trg_registroEvento_soloInsercion"')
