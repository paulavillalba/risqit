"""Contract 2.1.0: permission `ver_todos_los_conjuntos` (least privilege, Ley 25.326).

Without it, a user sees only the lab datasets they uploaded, with their trainings and
classifications. Granted to Administrador and Auditor (by name, only if the profile still exists
and is active, like 0002). No table or column changes.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

CODE = "ver_todos_los_conjuntos"
NAME = "Ver todos los conjuntos"
DESCRIPTION = (
    "Ver los conjuntos de datos de todos los usuarios, con sus entrenamientos y clasificaciones "
    "(sin este permiso, cada usuario ve solo los que subió)."
)
PROFILES = ["Administrador", "Auditor"]


def upgrade() -> None:
    op.execute(
        sa.text(
            'INSERT INTO "permiso" ("codigoPermiso", "nombrePermiso", "descripcionPermiso") '
            "VALUES (:code, :name, :description)"
        ).bindparams(code=CODE, name=NAME, description=DESCRIPTION)
    )
    op.execute(
        sa.text(
            'INSERT INTO "perfilPermiso" ("idPerfil", "idPermiso") '
            'SELECT pe."idPerfil", pm."idPermiso" FROM "perfil" pe, "permiso" pm '
            'WHERE pe."nombrePerfil" = ANY(:profiles) AND pe."activoPerfil" '
            'AND pm."codigoPermiso" = :code ON CONFLICT DO NOTHING'
        ).bindparams(profiles=PROFILES, code=CODE)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            'DELETE FROM "perfilPermiso" WHERE "idPermiso" IN '
            '(SELECT "idPermiso" FROM "permiso" WHERE "codigoPermiso" = :code)'
        ).bindparams(code=CODE)
    )
    op.execute(sa.text('DELETE FROM "permiso" WHERE "codigoPermiso" = :code').bindparams(code=CODE))
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
