"""Increment 6B: lab (datasets, trainings, user models, dataset classifications), alerts,
analyst feedback and worker heartbeat (docs/db-schema.md, part II, approved 23/11/2026).

Also: enumEstadoClasificacion renamed to enumEstadoTrabajo (shared by three queues); new values
in enumOrigenFlujo, enumTipoEvento and enumClaveConfiguracion (added in an autocommit block: a
new enum value cannot be used in the transaction that adds it); `simulacion` accepted by the
request origin check; 8 permissions and their assignment to the seeded profiles; new settings.
Seeds are literal snapshots, like in 0001.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

EXISTING = {
    "enumEstadoTrabajo": ("pendiente", "en_proceso", "completado", "fallido"),
    "enumTipoModelo": ("rf", "xgb", "qsvc", "svm"),
    "enumClase": ("Benigno", "Ataque", "DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet"),
}
NEW_ENUMS = {
    "enumPropositoConjunto": ("entrenamiento", "clasificacion"),
    "enumMotivoEliminacion": ("retencion", "pedido"),
    "enumEstadoAlerta": ("nueva", "en_revision", "confirmada", "falso_positivo"),
    "enumOrigenRetroalimentacion": ("alerta", "historial"),
    "enumTipoTrabajador": ("cuantico", "entrenamiento"),
}
# (type, values added by this revision, values it had before)
ADDED_VALUES = {
    "enumOrigenFlujo": (("simulacion",), ("prueba", "manual", "lote")),
    "enumTipoEvento": (
        (
            "carga_conjunto",
            "eliminacion_conjunto",
            "alta_entrenamiento",
            "fin_entrenamiento",
            "alta_clasificacion_conjunto",
            "cambio_estado_alerta",
            "asignacion_alerta",
            "comentario_alerta",
            "retroalimentacion",
            "inicio_simulacion",
            "fin_simulacion",
            "exportacion",
        ),
        (
            "inicio_sesion",
            "inicio_sesion_fallido",
            "bloqueo_usuario",
            "cierre_sesion",
            "cambio_contrasena",
            "alta_usuario",
            "modificacion_usuario",
            "desactivacion_usuario",
            "alta_perfil",
            "modificacion_perfil",
            "desactivacion_perfil",
            "cambio_permisos_perfil",
            "registro_modelo",
            "rechazo_artefacto",
            "cambio_modelo_activo",
            "cambio_configuracion",
            "clasificacion_lote",
            "acceso_denegado",
        ),
    ),
    "enumClaveConfiguracion": (
        (
            "conjunto_tamano_maximo_mb",
            "conjunto_atributos_minimos",
            "conjunto_clases_maximas",
            "conjunto_filas_minimas_clase",
            "conjunto_filas_maximas_entrenamiento",
            "conjunto_filas_maximas_clasificacion",
            "conjunto_retencion_dias",
            "entrenamiento_tiempo_maximo_min",
            "simulacion_tasa_maxima",
        ),
        ("lote_tamano_maximo_mb", "lote_filas_maximas_qsvc"),
    ),
}
# Columns using the types above (for rebuilding them on downgrade).
ENUM_COLUMNS = {
    "enumOrigenFlujo": [("solicitud", "origenSolicitud")],
    "enumTipoEvento": [("registroEvento", "tipoRegistroEvento")],
    "enumClaveConfiguracion": [("configuracion", "claveConfiguracion")],
}

PERMISSIONS = [
    ("ver_alertas", "Ver alertas", "Ver alertas, sus comentarios y su severidad; exportarlas."),
    (
        "gestionar_alertas",
        "Gestionar alertas",
        "Asignar, cambiar el estado, comentar y cerrar alertas con un veredicto.",
    ),
    (
        "registrar_retroalimentacion",
        "Registrar retroalimentación",
        "Marcar clasificaciones como correctas o incorrectas y exportar la retroalimentación.",
    ),
    (
        "ejecutar_simulacion",
        "Ejecutar simulación",
        "Iniciar y detener la simulación en vivo y ver su feed.",
    ),
    (
        "ver_laboratorio",
        "Ver laboratorio",
        "Ver fichas de conjuntos de datos, entrenamientos y comparaciones.",
    ),
    (
        "gestionar_conjuntos_datos",
        "Gestionar conjuntos de datos",
        "Validar, subir y eliminar conjuntos de datos propios.",
    ),
    (
        "entrenar_modelos",
        "Entrenar modelos",
        "Lanzar entrenamientos y clasificaciones de conjuntos de datos.",
    ),
    (
        "ver_estado_sistema",
        "Ver estado del sistema",
        "Ver colas, trabajadores, modelos cargados y tiempos.",
    ),
]
PROFILE_GRANTS = {
    "Administrador": [code for code, _, _ in PERMISSIONS],
    "Analista": [
        "ver_alertas",
        "gestionar_alertas",
        "registrar_retroalimentacion",
        "ejecutar_simulacion",
        "ver_laboratorio",
        "gestionar_conjuntos_datos",
        "entrenar_modelos",
    ],
    "Auditor": ["ver_alertas", "ver_laboratorio", "ver_estado_sistema"],
}
SETTINGS = [
    ("conjunto_tamano_maximo_mb", 50, "Tamaño máximo de un CSV de conjunto de datos, en MB."),
    ("conjunto_atributos_minimos", 2, "Atributos numéricos mínimos después de la limpieza."),
    ("conjunto_clases_maximas", 10, "Cantidad máxima de clases de un conjunto de entrenamiento."),
    ("conjunto_filas_minimas_clase", 10, "Filas mínimas por clase para entrenar."),
    (
        "conjunto_filas_maximas_entrenamiento",
        2000,
        "Filas máximas para entrenar; si hay más, se usa una submuestra estratificada.",
    ),
    ("conjunto_filas_maximas_clasificacion", 10000, "Filas máximas de un conjunto a clasificar."),
    ("conjunto_retencion_dias", 30, "Días que se conserva un conjunto antes de la purga."),
    ("entrenamiento_tiempo_maximo_min", 120, "Tiempo máximo de un entrenamiento, en minutos."),
    ("simulacion_tasa_maxima", 20, "Flujos por segundo máximos de la simulación en vivo."),
]

ORIGIN_CHECK = """("origenSolicitud" IN ({test})
                 AND "codigoPruebaSolicitud" IS NOT NULL AND "etiquetaRealSolicitud" IS NOT NULL
                 AND "atributosSolicitud" IS NULL AND "loteSolicitud" IS NULL)
            OR ("origenSolicitud" = 'manual'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NULL)
            OR ("origenSolicitud" = 'lote'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NOT NULL)"""


def _enum(name: str) -> postgresql.ENUM:
    values = {**EXISTING, **NEW_ENUMS}[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def _set_origin_check(test_origins: str) -> None:
    op.drop_constraint(op.f("ck_solicitud_origen"), "solicitud", type_="check")
    op.create_check_constraint(
        op.f("ck_solicitud_origen"), "solicitud", ORIGIN_CHECK.format(test=test_origins)
    )


def _seed() -> None:
    permiso = sa.table(
        "permiso",
        sa.column("codigoPermiso"),
        sa.column("nombrePermiso"),
        sa.column("descripcionPermiso"),
    )
    op.bulk_insert(
        permiso,
        [
            {"codigoPermiso": c, "nombrePermiso": n, "descripcionPermiso": d}
            for c, n, d in PERMISSIONS
        ],
    )
    for profile, codes in PROFILE_GRANTS.items():  # by name, only if it still exists and is active
        op.execute(
            sa.text(
                'INSERT INTO "perfilPermiso" ("idPerfil", "idPermiso") '
                'SELECT pe."idPerfil", pm."idPermiso" FROM "perfil" pe, "permiso" pm '
                'WHERE pe."nombrePerfil" = :name AND pe."activoPerfil" '
                'AND pm."codigoPermiso" = ANY(:codes) ON CONFLICT DO NOTHING'
            ).bindparams(name=profile, codes=codes)
        )
    configuracion = sa.table(
        "configuracion",
        sa.column(
            "claveConfiguracion", postgresql.ENUM(name="enumClaveConfiguracion", create_type=False)
        ),
        sa.column("valorConfiguracion", postgresql.JSONB),
        sa.column("descripcionConfiguracion"),
    )
    op.bulk_insert(
        configuracion,
        [
            {"claveConfiguracion": k, "valorConfiguracion": v, "descripcionConfiguracion": d}
            for k, v, d in SETTINGS
        ],
    )


def upgrade() -> None:
    # First, outside the transaction and idempotent: if anything below fails, only these
    # additions (harmless, re-runnable) survive the rollback.
    with op.get_context().autocommit_block():
        for type_name, (added, _) in ADDED_VALUES.items():
            for value in added:
                op.execute(f"ALTER TYPE \"{type_name}\" ADD VALUE IF NOT EXISTS '{value}'")
    op.execute('ALTER TYPE "enumEstadoClasificacion" RENAME TO "enumEstadoTrabajo"')
    bind = op.get_bind()
    for name, values in NEW_ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=False)
    op.create_table(
        "trabajador",
        sa.Column("idTrabajador", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("nombreTrabajador", sa.Text(), nullable=False),
        sa.Column("tipoTrabajador", _enum("enumTipoTrabajador"), nullable=False),
        sa.Column("fechaInicioTrabajador", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fechaLatidoTrabajador", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("idTrabajador", name=op.f("pk_trabajador")),
        sa.UniqueConstraint("nombreTrabajador", name=op.f("uq_trabajador_nombreTrabajador")),
    )
    op.create_table(
        "conjuntoDatos",
        sa.Column("idConjuntoDatos", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("nombreConjuntoDatos", sa.Text(), nullable=False),
        sa.Column("propositoConjuntoDatos", _enum("enumPropositoConjunto"), nullable=False),
        sa.Column("columnaEtiquetaConjuntoDatos", sa.Text(), nullable=True),
        sa.Column("hashOrigenConjuntoDatos", sa.CHAR(length=64), nullable=False),
        sa.Column("hashConjuntoDatos", sa.CHAR(length=64), nullable=False),
        sa.Column("rutaConjuntoDatos", sa.Text(), nullable=True),
        sa.Column("filasOrigenConjuntoDatos", sa.Integer(), nullable=False),
        sa.Column("columnasOrigenConjuntoDatos", sa.Integer(), nullable=False),
        sa.Column("filasConjuntoDatos", sa.Integer(), nullable=False),
        sa.Column("columnasConjuntoDatos", sa.Integer(), nullable=False),
        sa.Column("informeConjuntoDatos", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "fechaCargaConjuntoDatos",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaVencimientoConjuntoDatos", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fechaEliminacionConjuntoDatos", sa.DateTime(timezone=True), nullable=True),
        sa.Column("motivoEliminacionConjuntoDatos", _enum("enumMotivoEliminacion"), nullable=True),
        sa.CheckConstraint(
            '"filasOrigenConjuntoDatos" > 0 AND "columnasOrigenConjuntoDatos" > 0 AND "filasConjuntoDatos" > 0 AND "columnasConjuntoDatos" >= 2',
            name=op.f("ck_conjuntoDatos_tamanos"),
        ),
        sa.CheckConstraint(
            "\"hashConjuntoDatos\" ~ '^[0-9a-f]{64}$'", name=op.f("ck_conjuntoDatos_hash")
        ),
        sa.CheckConstraint(
            "\"hashOrigenConjuntoDatos\" ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_conjuntoDatos_hash_origen"),
        ),
        sa.CheckConstraint(
            '"propositoConjuntoDatos" <> \'entrenamiento\'\n            OR "columnaEtiquetaConjuntoDatos" IS NOT NULL',
            name=op.f("ck_conjuntoDatos_etiqueta"),
        ),
        sa.CheckConstraint(
            '("rutaConjuntoDatos" IS NULL) = ("fechaEliminacionConjuntoDatos" IS NOT NULL)\n            AND ("fechaEliminacionConjuntoDatos" IS NULL)\n                = ("motivoEliminacionConjuntoDatos" IS NULL)',
            name=op.f("ck_conjuntoDatos_eliminacion"),
        ),
        sa.CheckConstraint(
            'char_length("nombreConjuntoDatos") BETWEEN 1 AND 100',
            name=op.f("ck_conjuntoDatos_nombre"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(\"informeConjuntoDatos\") = 'object'",
            name=op.f("ck_conjuntoDatos_informe"),
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_conjuntoDatos_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idConjuntoDatos", name=op.f("pk_conjuntoDatos")),
    )
    op.create_index(
        op.f("ix_conjuntoDatos_idUsuario"), "conjuntoDatos", ["idUsuario"], unique=False
    )
    op.create_index(
        "ix_conjuntoDatos_vencimiento",
        "conjuntoDatos",
        ["fechaVencimientoConjuntoDatos"],
        unique=False,
        postgresql_where=sa.text('"fechaEliminacionConjuntoDatos" IS NULL'),
    )
    op.create_table(
        "alerta",
        sa.Column("idAlerta", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idSolicitud", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=True),
        sa.Column(
            "estadoAlerta",
            _enum("enumEstadoAlerta"),
            server_default=sa.text("'nueva'"),
            nullable=False,
        ),
        sa.Column(
            "fechaCreacionAlerta",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaCierreAlerta", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(\"fechaCierreAlerta\" IS NOT NULL)\n            = (\"estadoAlerta\" IN ('confirmada', 'falso_positivo'))",
            name=op.f("ck_alerta_cierre"),
        ),
        sa.ForeignKeyConstraint(
            ["idSolicitud"],
            ["solicitud.idSolicitud"],
            name=op.f("fk_alerta_idSolicitud"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_alerta_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idAlerta", name=op.f("pk_alerta")),
        sa.UniqueConstraint("idSolicitud", name=op.f("uq_alerta_idSolicitud")),
    )
    op.create_index(
        "ix_alerta_estado_fecha",
        "alerta",
        ["estadoAlerta", sa.literal_column('"fechaCreacionAlerta" DESC')],
        unique=False,
    )
    op.create_index(
        "ix_alerta_idUsuario",
        "alerta",
        ["idUsuario"],
        unique=False,
        postgresql_where=sa.text('"idUsuario" IS NOT NULL'),
    )
    op.create_table(
        "claseConjunto",
        sa.Column("idClaseConjunto", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idConjuntoDatos", sa.BigInteger(), nullable=False),
        sa.Column("nombreClaseConjunto", sa.Text(), nullable=False),
        sa.Column("cantidadClaseConjunto", sa.Integer(), nullable=False),
        sa.CheckConstraint('"cantidadClaseConjunto" >= 1', name=op.f("ck_claseConjunto_cantidad")),
        sa.CheckConstraint(
            'char_length("nombreClaseConjunto") BETWEEN 1 AND 100',
            name=op.f("ck_claseConjunto_nombre"),
        ),
        sa.ForeignKeyConstraint(
            ["idConjuntoDatos"],
            ["conjuntoDatos.idConjuntoDatos"],
            name=op.f("fk_claseConjunto_idConjuntoDatos"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idClaseConjunto", name=op.f("pk_claseConjunto")),
        sa.UniqueConstraint(
            "idConjuntoDatos",
            "nombreClaseConjunto",
            name=op.f("uq_claseConjunto_idConjuntoDatos_nombreClaseConjunto"),
        ),
    )
    op.create_table(
        "entrenamiento",
        sa.Column("idEntrenamiento", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idConjuntoDatos", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column(
            "estadoEntrenamiento",
            _enum("enumEstadoTrabajo"),
            server_default=sa.text("'pendiente'"),
            nullable=False,
        ),
        sa.Column(
            "intentosEntrenamiento", sa.SmallInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("errorEntrenamiento", sa.Text(), nullable=True),
        sa.Column(
            "fechaCreacionEntrenamiento",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaInicioEntrenamiento", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fechaFinEntrenamiento", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            '"intentosEntrenamiento" BETWEEN 0 AND 2', name=op.f("ck_entrenamiento_intentos")
        ),
        sa.CheckConstraint(
            '("estadoEntrenamiento" <> \'en_proceso\' OR "fechaInicioEntrenamiento" IS NOT NULL)\n            AND ("estadoEntrenamiento" NOT IN (\'completado\', \'fallido\') OR "fechaFinEntrenamiento" IS NOT NULL)\n            AND ("estadoEntrenamiento" <> \'fallido\' OR "errorEntrenamiento" IS NOT NULL)',
            name=op.f("ck_entrenamiento_estado"),
        ),
        sa.ForeignKeyConstraint(
            ["idConjuntoDatos"],
            ["conjuntoDatos.idConjuntoDatos"],
            name=op.f("fk_entrenamiento_idConjuntoDatos"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_entrenamiento_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idEntrenamiento", name=op.f("pk_entrenamiento")),
    )
    op.create_index(
        "ix_entrenamiento_cola",
        "entrenamiento",
        ["estadoEntrenamiento", "idEntrenamiento"],
        unique=False,
        postgresql_where=sa.text("\"estadoEntrenamiento\" IN ('pendiente', 'en_proceso')"),
    )
    op.create_index(
        op.f("ix_entrenamiento_idConjuntoDatos"), "entrenamiento", ["idConjuntoDatos"], unique=False
    )
    op.create_table(
        "retroalimentacion",
        sa.Column("idRetroalimentacion", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idSolicitud", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("claseRetroalimentacion", _enum("enumClase"), nullable=False),
        sa.Column("origenRetroalimentacion", _enum("enumOrigenRetroalimentacion"), nullable=False),
        sa.Column(
            "fechaRetroalimentacion",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["idSolicitud"],
            ["solicitud.idSolicitud"],
            name=op.f("fk_retroalimentacion_idSolicitud"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_retroalimentacion_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idRetroalimentacion", name=op.f("pk_retroalimentacion")),
        sa.UniqueConstraint("idSolicitud", name=op.f("uq_retroalimentacion_idSolicitud")),
    )
    op.create_table(
        "clasificacionConjunto",
        sa.Column(
            "idClasificacionConjunto", sa.BigInteger(), sa.Identity(always=True), nullable=False
        ),
        sa.Column("idEntrenamiento", sa.BigInteger(), nullable=False),
        sa.Column("idConjuntoDatos", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column(
            "estadoClasificacionConjunto",
            _enum("enumEstadoTrabajo"),
            server_default=sa.text("'pendiente'"),
            nullable=False,
        ),
        sa.Column(
            "intentosClasificacionConjunto",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("errorClasificacionConjunto", sa.Text(), nullable=True),
        sa.Column("rutaClasificacionConjunto", sa.Text(), nullable=True),
        sa.Column("hashClasificacionConjunto", sa.CHAR(length=64), nullable=True),
        sa.Column(
            "fechaCreacionClasificacionConjunto",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaInicioClasificacionConjunto", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fechaFinClasificacionConjunto", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "fechaEliminacionClasificacionConjunto", sa.DateTime(timezone=True), nullable=True
        ),
        sa.CheckConstraint(
            '"hashClasificacionConjunto" IS NULL OR "hashClasificacionConjunto" ~ \'^[0-9a-f]{64}$\'',
            name=op.f("ck_clasificacionConjunto_hash"),
        ),
        sa.CheckConstraint(
            '"intentosClasificacionConjunto" BETWEEN 0 AND 3',
            name=op.f("ck_clasificacionConjunto_intentos"),
        ),
        sa.CheckConstraint(
            '("estadoClasificacionConjunto" <> \'completado\'\n                 OR "hashClasificacionConjunto" IS NOT NULL)\n            AND (("rutaClasificacionConjunto" IS NOT NULL)\n                 = ("estadoClasificacionConjunto" = \'completado\'\n                    AND "fechaEliminacionClasificacionConjunto" IS NULL))',
            name=op.f("ck_clasificacionConjunto_resultado"),
        ),
        sa.CheckConstraint(
            '("estadoClasificacionConjunto" <> \'en_proceso\' OR "fechaInicioClasificacionConjunto" IS NOT NULL)\n            AND ("estadoClasificacionConjunto" NOT IN (\'completado\', \'fallido\') OR "fechaFinClasificacionConjunto" IS NOT NULL)\n            AND ("estadoClasificacionConjunto" <> \'fallido\' OR "errorClasificacionConjunto" IS NOT NULL)',
            name=op.f("ck_clasificacionConjunto_estado"),
        ),
        sa.ForeignKeyConstraint(
            ["idConjuntoDatos"],
            ["conjuntoDatos.idConjuntoDatos"],
            name=op.f("fk_clasificacionConjunto_idConjuntoDatos"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idEntrenamiento"],
            ["entrenamiento.idEntrenamiento"],
            name=op.f("fk_clasificacionConjunto_idEntrenamiento"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_clasificacionConjunto_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idClasificacionConjunto", name=op.f("pk_clasificacionConjunto")),
    )
    op.create_index(
        "ix_clasificacionConjunto_cola",
        "clasificacionConjunto",
        ["estadoClasificacionConjunto", "idClasificacionConjunto"],
        unique=False,
        postgresql_where=sa.text("\"estadoClasificacionConjunto\" IN ('pendiente', 'en_proceso')"),
    )
    op.create_index(
        op.f("ix_clasificacionConjunto_idConjuntoDatos"),
        "clasificacionConjunto",
        ["idConjuntoDatos"],
        unique=False,
    )
    op.create_index(
        op.f("ix_clasificacionConjunto_idEntrenamiento"),
        "clasificacionConjunto",
        ["idEntrenamiento"],
        unique=False,
    )
    op.create_table(
        "comentarioAlerta",
        sa.Column("idComentarioAlerta", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idAlerta", sa.BigInteger(), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("textoComentarioAlerta", sa.Text(), nullable=False),
        sa.Column(
            "fechaComentarioAlerta",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            'char_length("textoComentarioAlerta") BETWEEN 1 AND 2000',
            name=op.f("ck_comentarioAlerta_texto"),
        ),
        sa.ForeignKeyConstraint(
            ["idAlerta"],
            ["alerta.idAlerta"],
            name=op.f("fk_comentarioAlerta_idAlerta"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_comentarioAlerta_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idComentarioAlerta", name=op.f("pk_comentarioAlerta")),
    )
    op.create_index(
        "ix_comentarioAlerta_idAlerta_fecha",
        "comentarioAlerta",
        ["idAlerta", "fechaComentarioAlerta"],
        unique=False,
    )
    op.create_table(
        "modeloEntrenado",
        sa.Column("idModeloEntrenado", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idEntrenamiento", sa.BigInteger(), nullable=False),
        sa.Column("tipoModeloEntrenado", _enum("enumTipoModelo"), nullable=False),
        sa.Column("rutaModeloEntrenado", sa.Text(), nullable=True),
        sa.Column("hashModeloEntrenado", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "manifiestoModeloEntrenado", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("fechaEliminacionModeloEntrenado", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "\"hashModeloEntrenado\" ~ '^[0-9a-f]{64}$'", name=op.f("ck_modeloEntrenado_hash")
        ),
        sa.CheckConstraint(
            '("rutaModeloEntrenado" IS NULL) = ("fechaEliminacionModeloEntrenado" IS NOT NULL)',
            name=op.f("ck_modeloEntrenado_eliminacion"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(\"manifiestoModeloEntrenado\") = 'object'",
            name=op.f("ck_modeloEntrenado_manifiesto"),
        ),
        sa.ForeignKeyConstraint(
            ["idEntrenamiento"],
            ["entrenamiento.idEntrenamiento"],
            name=op.f("fk_modeloEntrenado_idEntrenamiento"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idModeloEntrenado", name=op.f("pk_modeloEntrenado")),
        sa.UniqueConstraint(
            "idEntrenamiento",
            "tipoModeloEntrenado",
            name=op.f("uq_modeloEntrenado_idEntrenamiento_tipoModeloEntrenado"),
        ),
    )

    _set_origin_check("'prueba', 'simulacion'")
    _seed()


def _drop_added_values(type_name: str, kept: tuple[str, ...]) -> None:
    """PostgreSQL cannot remove enum values: rebuild the type with the old values."""
    bind = op.get_bind()
    for table, column in ENUM_COLUMNS[type_name]:
        used = bind.execute(
            sa.text(
                f'SELECT count(*) FROM "{table}" WHERE "{column}"::text <> ALL(:kept)'
            ).bindparams(kept=list(kept))
        ).scalar_one()
        if used:
            raise RuntimeError(
                f"No se puede bajar de 0002: {table}.{column} ya usa valores nuevos de {type_name}."
            )
    op.execute(f'ALTER TYPE "{type_name}" RENAME TO "{type_name}_0002"')
    postgresql.ENUM(*kept, name=type_name).create(bind, checkfirst=False)
    for table, column in ENUM_COLUMNS[type_name]:
        op.execute(f'ALTER TABLE "{table}" ALTER COLUMN "{column}" DROP DEFAULT')
        op.execute(
            f'ALTER TABLE "{table}" ALTER COLUMN "{column}" TYPE "{type_name}" '
            f'USING "{column}"::text::"{type_name}"'
        )
    op.execute(f'DROP TYPE "{type_name}_0002"')


def downgrade() -> None:
    codes = [c for c, _, _ in PERMISSIONS]
    op.execute(
        sa.text(
            'DELETE FROM "perfilPermiso" WHERE "idPermiso" IN '
            '(SELECT "idPermiso" FROM "permiso" WHERE "codigoPermiso" = ANY(:codes))'
        ).bindparams(codes=codes)
    )
    op.execute(
        sa.text('DELETE FROM "permiso" WHERE "codigoPermiso" = ANY(:codes)').bindparams(codes=codes)
    )
    op.execute(
        sa.text(
            'DELETE FROM "configuracion" WHERE "claveConfiguracion"::text = ANY(:keys)'
        ).bindparams(keys=[k for k, _, _ in SETTINGS])
    )
    # Fire the deferred guard-rail triggers of the deletes now, so a downgrade to base can
    # drop "perfilPermiso" in the same transaction.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.drop_table("modeloEntrenado")
    op.drop_index("ix_comentarioAlerta_idAlerta_fecha", table_name="comentarioAlerta")
    op.drop_table("comentarioAlerta")
    op.drop_index(
        op.f("ix_clasificacionConjunto_idEntrenamiento"), table_name="clasificacionConjunto"
    )
    op.drop_index(
        op.f("ix_clasificacionConjunto_idConjuntoDatos"), table_name="clasificacionConjunto"
    )
    op.drop_index(
        "ix_clasificacionConjunto_cola",
        table_name="clasificacionConjunto",
        postgresql_where=sa.text("\"estadoClasificacionConjunto\" IN ('pendiente', 'en_proceso')"),
    )
    op.drop_table("clasificacionConjunto")
    op.drop_table("retroalimentacion")
    op.drop_index(op.f("ix_entrenamiento_idConjuntoDatos"), table_name="entrenamiento")
    op.drop_index(
        "ix_entrenamiento_cola",
        table_name="entrenamiento",
        postgresql_where=sa.text("\"estadoEntrenamiento\" IN ('pendiente', 'en_proceso')"),
    )
    op.drop_table("entrenamiento")
    op.drop_table("claseConjunto")
    op.drop_index(
        "ix_alerta_idUsuario",
        table_name="alerta",
        postgresql_where=sa.text('"idUsuario" IS NOT NULL'),
    )
    op.drop_index("ix_alerta_estado_fecha", table_name="alerta")
    op.drop_table("alerta")
    op.drop_index(
        "ix_conjuntoDatos_vencimiento",
        table_name="conjuntoDatos",
        postgresql_where=sa.text('"fechaEliminacionConjuntoDatos" IS NULL'),
    )
    op.drop_index(op.f("ix_conjuntoDatos_idUsuario"), table_name="conjuntoDatos")
    op.drop_table("conjuntoDatos")
    op.drop_table("trabajador")
    bind = op.get_bind()
    for name in reversed(list(NEW_ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=False)
    # The origin check compares the column with typed literals: drop it during the rebuild.
    op.drop_constraint(op.f("ck_solicitud_origen"), "solicitud", type_="check")
    # The audit log is append-only: its trigger would block the type rebuild's rewrite, so it
    # is disabled only for this statement and re-enabled right after.
    op.execute('ALTER TABLE "registroEvento" DISABLE TRIGGER "trg_registroEvento_soloInsercion"')
    for type_name, (_, kept) in ADDED_VALUES.items():
        _drop_added_values(type_name, kept)
    op.execute('ALTER TABLE "registroEvento" ENABLE TRIGGER "trg_registroEvento_soloInsercion"')
    op.create_check_constraint(
        op.f("ck_solicitud_origen"), "solicitud", ORIGIN_CHECK.format(test="'prueba'")
    )
    op.execute('ALTER TYPE "enumEstadoTrabajo" RENAME TO "enumEstadoClasificacion"')
