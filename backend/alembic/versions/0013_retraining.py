"""Retraining with the analysts' verdicts (contract 5.0.0, phase 2, item 9).

- New table `reentrenamiento`: a job of the trainer launched by an administrator. It trains the
  active multiclass algorithms (or only the classical ones) on the reference training subsample
  plus the flows of the alerts with a verdict, and evaluates them on the common test set.
- `modelo.idReentrenamiento`: the retraining that produced a model (NULL: reference experiment).
- `modelo.fechaActivacionModelo`: when the model was first activated (NULL: never; the reference
  models active at this migration get the migration's time). Item 10 marks the versions that were
  never activated with it.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

STATE = postgresql.ENUM(name="enumEstadoTrabajo", create_type=False)


def upgrade() -> None:
    op.create_table(
        "reentrenamiento",
        sa.Column("idReentrenamiento", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column(
            "estadoReentrenamiento",
            STATE,
            server_default=sa.text("'pendiente'"),
            nullable=False,
        ),
        sa.Column(
            "soloClasicosReentrenamiento",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("veredictosReentrenamiento", sa.Integer(), nullable=False),
        sa.Column("flujosVeredictoReentrenamiento", sa.Integer(), nullable=False),
        sa.Column("filasBaseReentrenamiento", sa.Integer(), nullable=True),
        sa.Column("condicionReentrenamiento", sa.Text(), nullable=False),
        sa.Column("estimacionSegundosReentrenamiento", sa.Float(), nullable=True),
        sa.Column(
            "intentosReentrenamiento",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("errorReentrenamiento", sa.Text(), nullable=True),
        sa.Column(
            "fechaCreacionReentrenamiento",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaInicioReentrenamiento", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fechaFinReentrenamiento", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            """("estadoReentrenamiento" <> 'en_proceso' OR "fechaInicioReentrenamiento" IS NOT NULL)
            AND ("estadoReentrenamiento" NOT IN ('completado', 'fallido')
                 OR "fechaFinReentrenamiento" IS NOT NULL)
            AND ("estadoReentrenamiento" <> 'fallido' OR "errorReentrenamiento" IS NOT NULL)""",
            name=op.f("ck_reentrenamiento_estado"),
        ),
        sa.CheckConstraint(
            '"intentosReentrenamiento" BETWEEN 0 AND 1', name=op.f("ck_reentrenamiento_intentos")
        ),
        sa.CheckConstraint(
            '"veredictosReentrenamiento" >= 1 AND "flujosVeredictoReentrenamiento" >= '
            '"veredictosReentrenamiento" AND ("filasBaseReentrenamiento" IS NULL OR '
            '"filasBaseReentrenamiento" >= 1)',
            name=op.f("ck_reentrenamiento_cantidades"),
        ),
        sa.CheckConstraint(
            "\"condicionReentrenamiento\" ~ '^multiclass_n[0-9]{4}_p[0-9]{2}$'",
            name=op.f("ck_reentrenamiento_condicion"),
        ),
        sa.CheckConstraint(
            '"estimacionSegundosReentrenamiento" IS NULL'
            ' OR "estimacionSegundosReentrenamiento" > 0',
            name=op.f("ck_reentrenamiento_estimacion"),
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_reentrenamiento_idUsuario_usuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idReentrenamiento", name=op.f("pk_reentrenamiento")),
    )
    op.create_index(
        "ix_reentrenamiento_cola",
        "reentrenamiento",
        ["estadoReentrenamiento", "idReentrenamiento"],
        postgresql_where=sa.text("\"estadoReentrenamiento\" IN ('pendiente', 'en_proceso')"),
    )
    op.add_column("modelo", sa.Column("idReentrenamiento", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_modelo_idReentrenamiento_reentrenamiento"),
        "modelo",
        "reentrenamiento",
        ["idReentrenamiento"],
        ["idReentrenamiento"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_modelo_idReentrenamiento", "modelo", ["idReentrenamiento"])
    op.add_column(
        "modelo", sa.Column("fechaActivacionModelo", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute('UPDATE modelo SET "fechaActivacionModelo" = now() WHERE "activoModelo"')
    op.create_check_constraint(
        "activacion", "modelo", 'NOT "activoModelo" OR "fechaActivacionModelo" IS NOT NULL'
    )


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(
        sa.text('SELECT count(*) FROM modelo WHERE "idReentrenamiento" IS NOT NULL')
    ).scalar_one()
    if used:
        raise RuntimeError("No se puede bajar de 0013: hay modelos reentrenados registrados.")
    op.drop_constraint(op.f("ck_modelo_activacion"), "modelo", type_="check")
    op.drop_column("modelo", "fechaActivacionModelo")
    op.drop_index("ix_modelo_idReentrenamiento", table_name="modelo")
    op.drop_constraint(
        op.f("fk_modelo_idReentrenamiento_reentrenamiento"), "modelo", type_="foreignkey"
    )
    op.drop_column("modelo", "idReentrenamiento")
    op.drop_index("ix_reentrenamiento_cola", table_name="reentrenamiento")
    op.drop_table("reentrenamiento")
