"""Drop the unused lab tables (contract 5.0.0, 10/12/2026).

The lab (datasets uploaded by users, their trainings, trained models and dataset
classifications) was retired by 0012, which kept its tables unused so no stored row was lost.
This migration drops them, and the two enum types only they used:

- Tables `clasificacionConjunto`, `modeloEntrenado`, `entrenamiento`, `claseConjunto` and
  `conjuntoDatos` (with their indexes, constraints and identity sequences).
- Types `enumPropositoConjunto` and `enumMotivoEliminacion`.

Their rows are deleted with them (the files they pointed to in the `lab` volume are not touched).
Audit events about the lab (`registroEvento`) are kept: the audit log is append-only, and their
event types stay in `enumTipoEvento` for that reason. The downgrade recreates the tables EMPTY,
exactly as 0014 left them.

Revision ID: 0015
Revises: 0014
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

# Children first (foreign keys).
TABLES = (
    "clasificacionConjunto",
    "modeloEntrenado",
    "entrenamiento",
    "claseConjunto",
    "conjuntoDatos",
)
TYPES = ("enumPropositoConjunto", "enumMotivoEliminacion")


def upgrade() -> None:
    for table in TABLES:
        op.execute(f'DROP TABLE "{table}"')
    for name in TYPES:
        op.execute(f'DROP TYPE "{name}"')


# DDL as of 0014 (pg_dump --schema-only of a database migrated to 0014).
DOWNGRADE = [
    """CREATE TYPE "enumPropositoConjunto" AS ENUM ('entrenamiento', 'clasificacion')""",
    """CREATE TYPE "enumMotivoEliminacion" AS ENUM ('retencion', 'pedido')""",
    """CREATE TABLE "conjuntoDatos" (
    "idConjuntoDatos" bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    "idUsuario" bigint NOT NULL,
    "nombreConjuntoDatos" text NOT NULL,
    "propositoConjuntoDatos" "enumPropositoConjunto" NOT NULL,
    "columnaEtiquetaConjuntoDatos" text,
    "hashOrigenConjuntoDatos" character(64) NOT NULL,
    "hashConjuntoDatos" character(64) NOT NULL,
    "rutaConjuntoDatos" text,
    "filasOrigenConjuntoDatos" integer NOT NULL,
    "columnasOrigenConjuntoDatos" integer NOT NULL,
    "filasConjuntoDatos" integer NOT NULL,
    "columnasConjuntoDatos" integer NOT NULL,
    "informeConjuntoDatos" jsonb NOT NULL,
    "fechaCargaConjuntoDatos" timestamp with time zone DEFAULT now() NOT NULL,
    "fechaVencimientoConjuntoDatos" timestamp with time zone NOT NULL,
    "fechaEliminacionConjuntoDatos" timestamp with time zone,
    "motivoEliminacionConjuntoDatos" "enumMotivoEliminacion",
    CONSTRAINT "pk_conjuntoDatos" PRIMARY KEY ("idConjuntoDatos"),
    CONSTRAINT "fk_conjuntoDatos_idUsuario" FOREIGN KEY ("idUsuario")
        REFERENCES usuario("idUsuario") ON DELETE RESTRICT,
    CONSTRAINT "ck_conjuntoDatos_eliminacion" CHECK (
        ("rutaConjuntoDatos" IS NULL) = ("fechaEliminacionConjuntoDatos" IS NOT NULL)
        AND ("fechaEliminacionConjuntoDatos" IS NULL) = ("motivoEliminacionConjuntoDatos" IS NULL)),
    CONSTRAINT "ck_conjuntoDatos_etiqueta" CHECK (
        "propositoConjuntoDatos" <> 'entrenamiento' OR "columnaEtiquetaConjuntoDatos" IS NOT NULL),
    CONSTRAINT "ck_conjuntoDatos_hash" CHECK ("hashConjuntoDatos" ~ '^[0-9a-f]{64}$'),
    CONSTRAINT "ck_conjuntoDatos_hash_origen" CHECK (
        "hashOrigenConjuntoDatos" ~ '^[0-9a-f]{64}$'),
    CONSTRAINT "ck_conjuntoDatos_informe" CHECK (
        jsonb_typeof("informeConjuntoDatos") = 'object'),
    CONSTRAINT "ck_conjuntoDatos_nombre" CHECK (
        char_length("nombreConjuntoDatos") BETWEEN 1 AND 100),
    CONSTRAINT "ck_conjuntoDatos_tamanos" CHECK (
        "filasOrigenConjuntoDatos" > 0 AND "columnasOrigenConjuntoDatos" > 0
        AND "filasConjuntoDatos" > 0 AND "columnasConjuntoDatos" >= 2)
)""",
    """CREATE INDEX "ix_conjuntoDatos_idUsuario" ON "conjuntoDatos" ("idUsuario")""",
    """CREATE INDEX "ix_conjuntoDatos_vencimiento" ON "conjuntoDatos"
    ("fechaVencimientoConjuntoDatos") WHERE "fechaEliminacionConjuntoDatos" IS NULL""",
    """CREATE TABLE "claseConjunto" (
    "idClaseConjunto" bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    "idConjuntoDatos" bigint NOT NULL,
    "nombreClaseConjunto" text NOT NULL,
    "cantidadClaseConjunto" integer NOT NULL,
    CONSTRAINT "pk_claseConjunto" PRIMARY KEY ("idClaseConjunto"),
    CONSTRAINT "uq_claseConjunto_idConjuntoDatos_nombreClaseConjunto"
        UNIQUE ("idConjuntoDatos", "nombreClaseConjunto"),
    CONSTRAINT "fk_claseConjunto_idConjuntoDatos" FOREIGN KEY ("idConjuntoDatos")
        REFERENCES "conjuntoDatos"("idConjuntoDatos") ON DELETE RESTRICT,
    CONSTRAINT "ck_claseConjunto_cantidad" CHECK ("cantidadClaseConjunto" >= 1),
    CONSTRAINT "ck_claseConjunto_nombre" CHECK (
        char_length("nombreClaseConjunto") BETWEEN 1 AND 100)
)""",
    """CREATE TABLE entrenamiento (
    "idEntrenamiento" bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    "idConjuntoDatos" bigint NOT NULL,
    "idUsuario" bigint NOT NULL,
    "estadoEntrenamiento" "enumEstadoTrabajo" DEFAULT 'pendiente' NOT NULL,
    "intentosEntrenamiento" smallint DEFAULT 0 NOT NULL,
    "errorEntrenamiento" text,
    "fechaCreacionEntrenamiento" timestamp with time zone DEFAULT now() NOT NULL,
    "fechaInicioEntrenamiento" timestamp with time zone,
    "fechaFinEntrenamiento" timestamp with time zone,
    "nombreEntrenamiento" text NOT NULL,
    CONSTRAINT pk_entrenamiento PRIMARY KEY ("idEntrenamiento"),
    CONSTRAINT "fk_entrenamiento_idConjuntoDatos" FOREIGN KEY ("idConjuntoDatos")
        REFERENCES "conjuntoDatos"("idConjuntoDatos") ON DELETE RESTRICT,
    CONSTRAINT "fk_entrenamiento_idUsuario" FOREIGN KEY ("idUsuario")
        REFERENCES usuario("idUsuario") ON DELETE RESTRICT,
    CONSTRAINT ck_entrenamiento_estado CHECK (
        ("estadoEntrenamiento" <> 'en_proceso' OR "fechaInicioEntrenamiento" IS NOT NULL)
        AND ("estadoEntrenamiento" NOT IN ('completado', 'fallido')
             OR "fechaFinEntrenamiento" IS NOT NULL)
        AND ("estadoEntrenamiento" <> 'fallido' OR "errorEntrenamiento" IS NOT NULL)),
    CONSTRAINT ck_entrenamiento_intentos CHECK ("intentosEntrenamiento" BETWEEN 0 AND 2),
    CONSTRAINT ck_entrenamiento_nombre CHECK (
        char_length("nombreEntrenamiento") BETWEEN 1 AND 120
        AND "nombreEntrenamiento" = btrim("nombreEntrenamiento"))
)""",
    """CREATE INDEX ix_entrenamiento_cola ON entrenamiento
    ("estadoEntrenamiento", "idEntrenamiento")
    WHERE "estadoEntrenamiento" IN ('pendiente', 'en_proceso')""",
    """CREATE INDEX "ix_entrenamiento_idConjuntoDatos" ON entrenamiento ("idConjuntoDatos")""",
    """CREATE TABLE "modeloEntrenado" (
    "idModeloEntrenado" bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    "idEntrenamiento" bigint NOT NULL,
    "tipoModeloEntrenado" "enumTipoModelo" NOT NULL,
    "rutaModeloEntrenado" text,
    "hashModeloEntrenado" character(64) NOT NULL,
    "manifiestoModeloEntrenado" jsonb NOT NULL,
    "fechaEliminacionModeloEntrenado" timestamp with time zone,
    CONSTRAINT "pk_modeloEntrenado" PRIMARY KEY ("idModeloEntrenado"),
    CONSTRAINT "uq_modeloEntrenado_idEntrenamiento_tipoModeloEntrenado"
        UNIQUE ("idEntrenamiento", "tipoModeloEntrenado"),
    CONSTRAINT "fk_modeloEntrenado_idEntrenamiento" FOREIGN KEY ("idEntrenamiento")
        REFERENCES entrenamiento("idEntrenamiento") ON DELETE RESTRICT,
    CONSTRAINT "ck_modeloEntrenado_eliminacion" CHECK (
        ("rutaModeloEntrenado" IS NULL) = ("fechaEliminacionModeloEntrenado" IS NOT NULL)),
    CONSTRAINT "ck_modeloEntrenado_hash" CHECK ("hashModeloEntrenado" ~ '^[0-9a-f]{64}$'),
    CONSTRAINT "ck_modeloEntrenado_manifiesto" CHECK (
        jsonb_typeof("manifiestoModeloEntrenado") = 'object')
)""",
    """CREATE TABLE "clasificacionConjunto" (
    "idClasificacionConjunto" bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    "idEntrenamiento" bigint NOT NULL,
    "idConjuntoDatos" bigint NOT NULL,
    "idUsuario" bigint NOT NULL,
    "estadoClasificacionConjunto" "enumEstadoTrabajo" DEFAULT 'pendiente' NOT NULL,
    "intentosClasificacionConjunto" smallint DEFAULT 0 NOT NULL,
    "errorClasificacionConjunto" text,
    "rutaClasificacionConjunto" text,
    "hashClasificacionConjunto" character(64),
    "fechaCreacionClasificacionConjunto" timestamp with time zone DEFAULT now() NOT NULL,
    "fechaInicioClasificacionConjunto" timestamp with time zone,
    "fechaFinClasificacionConjunto" timestamp with time zone,
    "fechaEliminacionClasificacionConjunto" timestamp with time zone,
    CONSTRAINT "pk_clasificacionConjunto" PRIMARY KEY ("idClasificacionConjunto"),
    CONSTRAINT "fk_clasificacionConjunto_idConjuntoDatos" FOREIGN KEY ("idConjuntoDatos")
        REFERENCES "conjuntoDatos"("idConjuntoDatos") ON DELETE RESTRICT,
    CONSTRAINT "fk_clasificacionConjunto_idEntrenamiento" FOREIGN KEY ("idEntrenamiento")
        REFERENCES entrenamiento("idEntrenamiento") ON DELETE RESTRICT,
    CONSTRAINT "fk_clasificacionConjunto_idUsuario" FOREIGN KEY ("idUsuario")
        REFERENCES usuario("idUsuario") ON DELETE RESTRICT,
    CONSTRAINT "ck_clasificacionConjunto_estado" CHECK (
        ("estadoClasificacionConjunto" <> 'en_proceso'
         OR "fechaInicioClasificacionConjunto" IS NOT NULL)
        AND ("estadoClasificacionConjunto" NOT IN ('completado', 'fallido')
             OR "fechaFinClasificacionConjunto" IS NOT NULL)
        AND ("estadoClasificacionConjunto" <> 'fallido'
             OR "errorClasificacionConjunto" IS NOT NULL)),
    CONSTRAINT "ck_clasificacionConjunto_hash" CHECK (
        "hashClasificacionConjunto" IS NULL OR "hashClasificacionConjunto" ~ '^[0-9a-f]{64}$'),
    CONSTRAINT "ck_clasificacionConjunto_intentos" CHECK (
        "intentosClasificacionConjunto" BETWEEN 0 AND 3),
    CONSTRAINT "ck_clasificacionConjunto_resultado" CHECK (
        ("estadoClasificacionConjunto" <> 'completado'
         OR "hashClasificacionConjunto" IS NOT NULL)
        AND (("rutaClasificacionConjunto" IS NOT NULL)
             = ("estadoClasificacionConjunto" = 'completado'
                AND "fechaEliminacionClasificacionConjunto" IS NULL)))
)""",
    """CREATE INDEX "ix_clasificacionConjunto_cola" ON "clasificacionConjunto"
    ("estadoClasificacionConjunto", "idClasificacionConjunto")
    WHERE "estadoClasificacionConjunto" IN ('pendiente', 'en_proceso')""",
    """CREATE INDEX "ix_clasificacionConjunto_idConjuntoDatos" ON "clasificacionConjunto"
    ("idConjuntoDatos")""",
    """CREATE INDEX "ix_clasificacionConjunto_idEntrenamiento" ON "clasificacionConjunto"
    ("idEntrenamiento")""",
]


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
