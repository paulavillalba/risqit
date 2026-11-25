"""Contract 2.6.0: unlock event, and the forced password change for users created before 0006.

- enumTipoEvento: desbloqueo_usuario (an administrator unlocks a locked account; added in an
  autocommit block, like 0002 and 0006).
- Data (testing round of 25/11): 0006 left every existing user with
  debeCambiarContrasenaUsuario = false, so accounts an administrator created before it and that
  never logged in still had the administrator's password and were never asked to change it.
  This sets the flag for exactly those users:
    * created from Usuarios by an administrator: an `alta_usuario` event with an actor
      (the first administrator, created with `make create-admin`, has no actor and
      "origen": "cli", and chose their own password);
    * that never logged in: no session and no `inicio_sesion` event.
  Each flagged user gets a `modificacion_usuario` event saying so (the audit log is
  append-only). The downgrade leaves the flags as they are: they cannot be told apart from
  flags set by the application afterwards, and clearing them would re-open the gap.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-25
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

NEW_EVENTS = ("desbloqueo_usuario",)

PENDING = """
SELECT u."idUsuario", u."nombreUsuario"
FROM usuario u
WHERE NOT u."debeCambiarContrasenaUsuario"
  AND EXISTS (
    SELECT 1 FROM "registroEvento" e
    WHERE e."tipoRegistroEvento" = 'alta_usuario'
      AND e."idUsuario" IS NOT NULL
      AND COALESCE(e."detalleRegistroEvento"->>'origen', '') <> 'cli'
      AND (e."detalleRegistroEvento"->>'idUsuario')::bigint = u."idUsuario")
  AND NOT EXISTS (SELECT 1 FROM sesion s WHERE s."idUsuario" = u."idUsuario")
  AND NOT EXISTS (
    SELECT 1 FROM "registroEvento" e
    WHERE e."tipoRegistroEvento" = 'inicio_sesion' AND e."idUsuario" = u."idUsuario")
ORDER BY u."idUsuario"
"""


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in NEW_EVENTS:
            op.execute(f"ALTER TYPE \"enumTipoEvento\" ADD VALUE IF NOT EXISTS '{value}'")
    bind = op.get_bind()
    for user_id, username in bind.execute(sa.text(PENDING)).all():
        bind.execute(
            sa.text(
                'UPDATE usuario SET "debeCambiarContrasenaUsuario" = true WHERE "idUsuario" = :id'
            ),
            {"id": user_id},
        )
        bind.execute(
            sa.text(
                'INSERT INTO "registroEvento" ("tipoRegistroEvento", "detalleRegistroEvento") '
                "VALUES ('modificacion_usuario', CAST(:detail AS jsonb))"
            ),
            {
                "detail": json.dumps(
                    {
                        "idUsuario": user_id,
                        "nombreUsuario": username,
                        "origen": "migracion 0007",
                        "cambios": {"debeCambiarContrasena": {"antes": False, "despues": True}},
                    }
                )
            },
        )


def downgrade() -> None:
    # The flags set by upgrade() stay (see the docstring). Only the enum value is removed.
    bind = op.get_bind()
    used = bind.execute(
        sa.text(
            'SELECT count(*) FROM "registroEvento" WHERE "tipoRegistroEvento"::text = ANY(:v)'
        ).bindparams(v=list(NEW_EVENTS))
    ).scalar_one()
    if used:
        raise RuntimeError(
            "No se puede bajar de 0007: el registro de eventos ya usa el tipo desbloqueo_usuario."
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
    op.execute('ALTER TYPE "enumTipoEvento" RENAME TO "enumTipoEvento_0007"')
    postgresql.ENUM(*kept, name="enumTipoEvento").create(bind, checkfirst=False)
    op.execute(
        'ALTER TABLE "registroEvento" ALTER COLUMN "tipoRegistroEvento" TYPE "enumTipoEvento" '
        'USING "tipoRegistroEvento"::text::"enumTipoEvento"'
    )
    op.execute('DROP TYPE "enumTipoEvento_0007"')
    op.execute('ALTER TABLE "registroEvento" ENABLE TRIGGER "trg_registroEvento_soloInsercion"')
