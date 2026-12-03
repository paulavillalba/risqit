"""Contract 3.2.0: "Continuar con Google" (OpenID Connect) and the guided tour (02/12/2026).

"Continuar con Google" (RF-AUT-05):

- `usuario.sujetoGoogleUsuario`: the Google account the user logs in with (the ID token's
  `sub` claim, stable for the Google account; the email can change). Unique.
- `usuario.hashContrasenaUsuario` becomes nullable: an account created with Google has no local
  password (password recovery does not apply to it). A CHECK constraint requires at least one
  credential: a password hash or a Google subject.
- enumTipoEvento: inicio_sesion_google and vinculacion_google.

Guided tour (RF-AYU-01): `usuario.fechaRecorridoUsuario`, when the user finished or skipped the
tour (NULL: the welcome is offered on the next login). Existing accounts start with NULL, so
everybody is offered the tour once.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

NEW_EVENTS = ("inicio_sesion_google", "vinculacion_google")
CHECKS = {
    "ck_usuario_credencial": (
        '"hashContrasenaUsuario" IS NOT NULL OR "sujetoGoogleUsuario" IS NOT NULL'
    ),
    "ck_usuario_sujeto_google": (
        '"sujetoGoogleUsuario" IS NULL OR char_length("sujetoGoogleUsuario") BETWEEN 1 AND 255'
    ),
}


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in NEW_EVENTS:
            op.execute(f"ALTER TYPE \"enumTipoEvento\" ADD VALUE IF NOT EXISTS '{value}'")
    op.add_column("usuario", sa.Column("sujetoGoogleUsuario", sa.Text(), nullable=True))
    op.create_unique_constraint(
        op.f("uq_usuario_sujetoGoogleUsuario"), "usuario", ["sujetoGoogleUsuario"]
    )
    op.alter_column("usuario", "hashContrasenaUsuario", nullable=True)
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(name), "usuario", condition)
    op.add_column(
        "usuario",
        sa.Column("fechaRecorridoUsuario", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(
        sa.text(
            'SELECT count(*) FROM "registroEvento" WHERE "tipoRegistroEvento"::text = ANY(:v)'
        ).bindparams(v=list(NEW_EVENTS))
    ).scalar_one()
    if used:
        raise RuntimeError(
            "No se puede bajar de 0010: el registro de eventos ya tiene inicios de sesión o "
            "vinculaciones con Google."
        )
    without_password = bind.execute(
        sa.text('SELECT count(*) FROM "usuario" WHERE "hashContrasenaUsuario" IS NULL')
    ).scalar_one()
    if without_password:
        raise RuntimeError(
            "No se puede bajar de 0010: hay cuentas creadas con Google, sin contraseña local."
        )

    op.drop_column("usuario", "fechaRecorridoUsuario")
    for name in CHECKS:
        op.drop_constraint(op.f(name), "usuario", type_="check")
    op.alter_column("usuario", "hashContrasenaUsuario", nullable=False)
    op.drop_constraint(op.f("uq_usuario_sujetoGoogleUsuario"), "usuario", type_="unique")
    op.drop_column("usuario", "sujetoGoogleUsuario")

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
    op.execute('ALTER TYPE "enumTipoEvento" RENAME TO "enumTipoEvento_0010"')
    postgresql.ENUM(*kept, name="enumTipoEvento").create(bind, checkfirst=False)
    op.execute(
        'ALTER TABLE "registroEvento" ALTER COLUMN "tipoRegistroEvento" TYPE "enumTipoEvento" '
        'USING "tipoRegistroEvento"::text::"enumTipoEvento"'
    )
    op.execute('DROP TYPE "enumTipoEvento_0010"')
    op.execute('ALTER TABLE "registroEvento" ENABLE TRIGGER "trg_registroEvento_soloInsercion"')
