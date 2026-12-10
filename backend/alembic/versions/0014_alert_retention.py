"""Alert retention (contract 5.0.0, phase 2, item 12).

- Two settings: `alerta_retencion_dias` (days a closed alert is kept as is; 0 = forever) and
  `alerta_retencion_accion` (`anonimizar` or `eliminar`).
- `alerta.fechaAnonimizacionAlerta`: when the alert was anonymized (NULL: not anonymized).
- Event type `retencion_alertas`: each run of the retention that changed something.

Revision ID: 0014
Revises: 0013
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

SETTINGS = [
    (
        "alerta_retencion_dias",
        365,
        "Días que se conserva una alerta cerrada (desde su cierre) antes de anonimizarla o "
        "eliminarla; 0 = sin límite.",
    ),
    (
        "alerta_retencion_accion",
        "anonimizar",
        "Qué se hace con una alerta cerrada al vencer la retención: «anonimizar» (quita IPs, "
        "comentarios y responsable; conserva la clase del veredicto) o «eliminar» (la alerta, "
        "sus flujos y su veredicto).",
    ),
]


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for key, _, _ in SETTINGS:
            op.execute(f"ALTER TYPE \"enumClaveConfiguracion\" ADD VALUE IF NOT EXISTS '{key}'")
        op.execute("ALTER TYPE \"enumTipoEvento\" ADD VALUE IF NOT EXISTS 'retencion_alertas'")
    bind = op.get_bind()
    for key, value, description in SETTINGS:
        bind.execute(
            sa.text(
                'INSERT INTO "configuracion" ("claveConfiguracion", "valorConfiguracion", '
                '"descripcionConfiguracion") VALUES (CAST(:k AS "enumClaveConfiguracion"), '
                "CAST(:v AS jsonb), :d)"
            ),
            {"k": key, "v": json.dumps(value), "d": description},
        )
    op.add_column(
        "alerta",
        sa.Column("fechaAnonimizacionAlerta", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "anonimizacion",
        "alerta",
        '"fechaAnonimizacionAlerta" IS NULL OR "estadoAlerta" = \'cerrada\'',
    )


def downgrade() -> None:
    """The enum values stay (PostgreSQL cannot drop them); the rows and the column go."""
    op.drop_constraint(op.f("ck_alerta_anonimizacion"), "alerta", type_="check")
    op.drop_column("alerta", "fechaAnonimizacionAlerta")
    op.get_bind().execute(
        sa.text('DELETE FROM "configuracion" WHERE "claveConfiguracion"::text = ANY(:k)'),
        {"k": [k for k, _, _ in SETTINGS]},
    )
