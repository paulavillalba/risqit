"""Contract 2.3.0: optional full name of a user (usuario.nombreCompletoUsuario).

Nullable text, 1–100 characters without leading or trailing spaces. It depends only on the user
(3NF unaffected); the username stays the login identifier. No data migration: existing users
start without a full name.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuario", sa.Column("nombreCompletoUsuario", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_usuario_nombre_completo"),
        "usuario",
        '"nombreCompletoUsuario" IS NULL OR (char_length("nombreCompletoUsuario") BETWEEN 1 '
        'AND 100 AND "nombreCompletoUsuario" = btrim("nombreCompletoUsuario"))',
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_usuario_nombre_completo"), "usuario", type_="check")
    op.drop_column("usuario", "nombreCompletoUsuario")
