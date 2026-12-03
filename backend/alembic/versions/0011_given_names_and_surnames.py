"""Contract 4.0.0: given names and surnames instead of the full name (03/12/2026).

Usernames are assigned by RisQit (surname + initials), not chosen, so the person's given names
and surnames are needed separately (RF-AUT-04, RF-AUT-05, RF-USR-01, RF-USR-02):

- `usuario.nombresUsuario` and `usuario.apellidosUsuario` (1 to 100 characters, trimmed)
  replace `usuario.nombreCompletoUsuario`, which is derived from them (3NF).
- Existing full names are split at the first space: the first word is the given name and the
  rest are the surnames ("Paula Villalba" -> "Paula" / "Villalba"). There is no reliable way to
  tell a second given name from a first surname, so the person (or an administrator) can fix it
  in "Mi cuenta" or "Usuarios". A one-word full name becomes the given name with no surnames; an
  account with no full name keeps both empty. In both cases the interface asks for the missing
  part at the next login. The columns stay nullable only for those accounts: every account
  created from 0011 on must have both.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def _check(column: str) -> str:
    return (
        f'"{column}" IS NULL OR (char_length("{column}") BETWEEN 1 AND 100 '
        f'AND "{column}" = btrim("{column}"))'
    )


def upgrade() -> None:
    op.add_column("usuario", sa.Column("nombresUsuario", sa.Text(), nullable=True))
    op.add_column("usuario", sa.Column("apellidosUsuario", sa.Text(), nullable=True))
    op.execute(
        """
        UPDATE usuario SET
          "nombresUsuario" = split_part("nombreCompletoUsuario", ' ', 1),
          "apellidosUsuario" = NULLIF(btrim(substr("nombreCompletoUsuario",
              length(split_part("nombreCompletoUsuario", ' ', 1)) + 1)), '')
        WHERE "nombreCompletoUsuario" IS NOT NULL
        """
    )
    # Fire the deferred triggers of the UPDATE now: ALTER TABLE refuses pending trigger events.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.create_check_constraint(op.f("ck_usuario_nombres"), "usuario", _check("nombresUsuario"))
    op.create_check_constraint(op.f("ck_usuario_apellidos"), "usuario", _check("apellidosUsuario"))
    op.drop_constraint(op.f("ck_usuario_nombre_completo"), "usuario", type_="check")
    op.drop_column("usuario", "nombreCompletoUsuario")


def downgrade() -> None:
    op.add_column("usuario", sa.Column("nombreCompletoUsuario", sa.Text(), nullable=True))
    op.execute(
        """
        UPDATE usuario SET "nombreCompletoUsuario" = left(btrim(concat_ws(' ',
            "nombresUsuario", "apellidosUsuario")), 100)
        WHERE "nombresUsuario" IS NOT NULL OR "apellidosUsuario" IS NOT NULL
        """
    )
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.create_check_constraint(
        op.f("ck_usuario_nombre_completo"), "usuario", _check("nombreCompletoUsuario")
    )
    op.drop_constraint(op.f("ck_usuario_apellidos"), "usuario", type_="check")
    op.drop_constraint(op.f("ck_usuario_nombres"), "usuario", type_="check")
    op.drop_column("usuario", "apellidosUsuario")
    op.drop_column("usuario", "nombresUsuario")
