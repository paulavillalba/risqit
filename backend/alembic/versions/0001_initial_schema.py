"""Initial schema (docs/db-schema.md, approved 23/11/2026).

Creates the 11 tables, the PostgreSQL ENUM types, the profile-manager guard rail (deferred
constraint triggers), the append-only trigger on registroEvento, and seeds the permission
catalog, the three profiles (P29) and the settings.

Every value below is a literal snapshot on purpose: a migration must not change if the
application code changes later. A test checks that the seeds match app.db.enums.

Revision ID: 0001
Revises:
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

ENUMS: dict[str, tuple[str, ...]] = {
    "enumTarea": ("binaria", "multiclase"),
    "enumTipoModelo": ("rf", "xgb", "qsvc", "svm"),
    "enumClase": ("Benigno", "Ataque", "DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet"),
    "enumOrigenFlujo": ("prueba", "manual", "lote"),
    "enumEstadoClasificacion": ("pendiente", "en_proceso", "completado", "fallido"),
    "enumAlcanceMetrica": ("validacion_cruzada", "prueba", "prueba_repeticiones"),
    "enumMetrica": (
        "accuracy",
        "precision_macro",
        "recall_macro",
        "f1_macro",
        "precision_micro",
        "recall_micro",
        "f1_micro",
        "precision",
        "recall",
        "f1",
        "soporte",
        "tiempo_busqueda_cv_s",
        "tiempo_kernel_cv_s",
        "tiempo_entrenamiento_s",
        "tiempo_kernel_entrenamiento_s",
        "tiempo_inferencia_ms",
    ),
    "enumTipoEvento": (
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
    "enumClaveConfiguracion": ("lote_tamano_maximo_mb", "lote_filas_maximas_qsvc"),
}

# (code, name shown in the UI, description)
PERMISSIONS = [
    ("ver_panel", "Ver panel", "Ver el tablero de métricas y los modelos registrados."),
    (
        "clasificar_flujos",
        "Clasificar flujos",
        "Clasificar flujos de prueba, registros manuales y lotes, y consultar su resultado.",
    ),
    ("ver_historial", "Ver historial", "Consultar el historial de clasificaciones."),
    (
        "gestionar_usuarios",
        "Gestionar usuarios",
        "Crear usuarios, asignarles perfil, desactivarlos y restablecer contraseñas.",
    ),
    (
        "gestionar_perfiles",
        "Gestionar perfiles",
        "Crear, editar y desactivar perfiles y asignarles permisos.",
    ),
    ("ver_auditoria", "Ver auditoría", "Consultar el registro de eventos."),
    (
        "modificar_configuracion",
        "Modificar configuración",
        "Cambiar el modelo activo, registrar artefactos y editar los parámetros del sistema.",
    ),
]

PROFILES = [
    ("Administrador", "Acceso completo.", [code for code, _, _ in PERMISSIONS]),
    (
        "Analista",
        "Panel, clasificación e historial.",
        ["ver_panel", "clasificar_flujos", "ver_historial"],
    ),
    (
        "Auditor",
        "Panel, historial y auditoría; solo lectura.",
        ["ver_panel", "ver_historial", "ver_auditoria"],
    ),
]

SETTINGS = [
    ("lote_tamano_maximo_mb", 5, "Tamaño máximo del archivo CSV de un lote, en MB."),
    (
        "lote_filas_maximas_qsvc",
        100,
        "Cantidad máxima de filas de un lote que se encolan para el QSVC (simulado).",
    ),
]

GUARD_LOCK_KEY = 7_420_290_001  # pg_advisory_xact_lock key shared with app.services.guard

GUARD_FUNCTION = f"""
CREATE FUNCTION "verificarGestorPerfiles"() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    relevante boolean := false;
    total bigint;
BEGIN
    -- Only act when the old row contributed profile managers (an empty system is allowed).
    -- If the same transaction also removed the permission from the profile, the perfilPermiso
    -- trigger fires and checks instead.
    IF TG_TABLE_NAME = 'usuario' THEN
        relevante := OLD."activoUsuario"
            AND (TG_OP = 'DELETE' OR NOT NEW."activoUsuario" OR NEW."idPerfil" <> OLD."idPerfil")
            AND EXISTS (SELECT 1 FROM "perfilPermiso" pp
                          JOIN "permiso" pm ON pm."idPermiso" = pp."idPermiso"
                         WHERE pp."idPerfil" = OLD."idPerfil"
                           AND pm."codigoPermiso" = 'gestionar_perfiles');
    ELSIF TG_TABLE_NAME = 'perfil' THEN
        relevante := OLD."activoPerfil" AND (TG_OP = 'DELETE' OR NOT NEW."activoPerfil")
            AND EXISTS (SELECT 1 FROM "perfilPermiso" pp
                          JOIN "permiso" pm ON pm."idPermiso" = pp."idPermiso"
                         WHERE pp."idPerfil" = OLD."idPerfil"
                           AND pm."codigoPermiso" = 'gestionar_perfiles');
    ELSIF TG_TABLE_NAME = 'perfilPermiso' THEN
        relevante := EXISTS (SELECT 1 FROM "permiso" p
                             WHERE p."idPermiso" = OLD."idPermiso"
                               AND p."codigoPermiso" = 'gestionar_perfiles');
    END IF;
    IF NOT relevante THEN
        RETURN NULL;
    END IF;

    PERFORM pg_advisory_xact_lock({GUARD_LOCK_KEY});
    SELECT count(*) INTO total
      FROM "usuario" u
      JOIN "perfil" pe ON pe."idPerfil" = u."idPerfil"
      JOIN "perfilPermiso" pp ON pp."idPerfil" = pe."idPerfil"
      JOIN "permiso" pm ON pm."idPermiso" = pp."idPermiso"
     WHERE u."activoUsuario" AND pe."activoPerfil" AND pm."codigoPermiso" = 'gestionar_perfiles';
    IF total = 0 THEN
        RAISE EXCEPTION 'No puede quedar ningún usuario activo sin el permiso gestionar_perfiles'
            USING ERRCODE = 'RQ001';
    END IF;
    RETURN NULL;
END;
$$;
"""

GUARD_TRIGGERS = {
    "usuario": "UPDATE OR DELETE",
    "perfil": "UPDATE OR DELETE",
    "perfilPermiso": "UPDATE OR DELETE",
}

APPEND_ONLY_FUNCTION = """
CREATE FUNCTION "rechazarCambioRegistroEvento"() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'registroEvento solo admite inserciones' USING ERRCODE = 'RQ002';
END;
$$;
"""


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def _create_enums() -> None:
    bind = op.get_bind()
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=False)


def _create_triggers() -> None:
    op.execute(GUARD_FUNCTION)
    for table, events in GUARD_TRIGGERS.items():
        op.execute(
            f'CREATE CONSTRAINT TRIGGER "trg_{table}_gestorPerfiles" AFTER {events} ON "{table}" '
            'DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION "verificarGestorPerfiles"()'
        )
    op.execute(APPEND_ONLY_FUNCTION)
    op.execute(
        'CREATE TRIGGER "trg_registroEvento_soloInsercion" BEFORE UPDATE OR DELETE ON "registroEvento" '
        'FOR EACH ROW EXECUTE FUNCTION "rechazarCambioRegistroEvento"()'
    )
    op.execute(
        'CREATE TRIGGER "trg_registroEvento_sinTruncate" BEFORE TRUNCATE ON "registroEvento" '
        'FOR EACH STATEMENT EXECUTE FUNCTION "rechazarCambioRegistroEvento"()'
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
    perfil = sa.table("perfil", sa.column("nombrePerfil"), sa.column("descripcionPerfil"))
    op.bulk_insert(perfil, [{"nombrePerfil": n, "descripcionPerfil": d} for n, d, _ in PROFILES])
    for name, _, codes in PROFILES:
        op.execute(
            sa.text(
                'INSERT INTO "perfilPermiso" ("idPerfil", "idPermiso") '
                'SELECT pe."idPerfil", pm."idPermiso" FROM "perfil" pe, "permiso" pm '
                'WHERE pe."nombrePerfil" = :name AND pm."codigoPermiso" = ANY(:codes)'
            ).bindparams(name=name, codes=codes)
        )
    configuracion = sa.table(
        "configuracion",
        sa.column("claveConfiguracion", _enum("enumClaveConfiguracion")),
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
    _create_enums()
    op.create_table(
        "configuracion",
        sa.Column("idConfiguracion", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("claveConfiguracion", _enum("enumClaveConfiguracion"), nullable=False),
        sa.Column("valorConfiguracion", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("descripcionConfiguracion", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("idConfiguracion", name=op.f("pk_configuracion")),
        sa.UniqueConstraint("claveConfiguracion", name=op.f("uq_configuracion_claveConfiguracion")),
    )
    op.create_table(
        "modelo",
        sa.Column("idModelo", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("versionModelo", sa.Text(), nullable=False),
        sa.Column("tipoModelo", _enum("enumTipoModelo"), nullable=False),
        sa.Column("tareaModelo", _enum("enumTarea"), nullable=False),
        sa.Column("tamanoModelo", sa.Integer(), nullable=False),
        sa.Column("proporcionAtaqueModelo", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column("rutaModelo", sa.Text(), nullable=False),
        sa.Column("hashModelo", sa.CHAR(length=64), nullable=False),
        sa.Column("hashPrediccionesModelo", sa.CHAR(length=64), nullable=False),
        sa.Column("manifiestoModelo", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("activoModelo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "fechaRegistroModelo",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("\"hashModelo\" ~ '^[0-9a-f]{64}$'", name=op.f("ck_modelo_hash")),
        sa.CheckConstraint(
            "\"hashPrediccionesModelo\" ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_modelo_hash_predicciones"),
        ),
        sa.CheckConstraint(
            '"proporcionAtaqueModelo" > 0 AND "proporcionAtaqueModelo" < 1',
            name=op.f("ck_modelo_proporcion"),
        ),
        sa.CheckConstraint('"tamanoModelo" > 0', name=op.f("ck_modelo_tamano")),
        sa.CheckConstraint(
            "jsonb_typeof(\"manifiestoModelo\") = 'object'", name=op.f("ck_modelo_manifiesto")
        ),
        sa.PrimaryKeyConstraint("idModelo", name=op.f("pk_modelo")),
        sa.UniqueConstraint("rutaModelo", name=op.f("uq_modelo_rutaModelo")),
        sa.UniqueConstraint("versionModelo", name=op.f("uq_modelo_versionModelo")),
    )
    op.create_index(
        "ix_modelo_condicion",
        "modelo",
        ["tareaModelo", "tamanoModelo", "proporcionAtaqueModelo"],
        unique=False,
    )
    op.create_index(
        "uq_modelo_activo",
        "modelo",
        ["tipoModelo", "tareaModelo"],
        unique=True,
        postgresql_where=sa.text('"activoModelo"'),
    )
    op.create_table(
        "perfil",
        sa.Column("idPerfil", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("nombrePerfil", sa.Text(), nullable=False),
        sa.Column("descripcionPerfil", sa.Text(), nullable=True),
        sa.Column("activoPerfil", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "fechaCreacionPerfil",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            '"descripcionPerfil" IS NULL OR char_length("descripcionPerfil") <= 200',
            name=op.f("ck_perfil_descripcion"),
        ),
        sa.CheckConstraint(
            'char_length("nombrePerfil") BETWEEN 1 AND 50 AND "nombrePerfil" = btrim("nombrePerfil")',
            name=op.f("ck_perfil_nombre"),
        ),
        sa.PrimaryKeyConstraint("idPerfil", name=op.f("pk_perfil")),
    )
    op.create_index(
        "uq_perfil_nombrePerfil_lower",
        "perfil",
        [sa.literal_column('lower("nombrePerfil")')],
        unique=True,
    )
    op.create_table(
        "permiso",
        sa.Column("idPermiso", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("codigoPermiso", sa.Text(), nullable=False),
        sa.Column("nombrePermiso", sa.Text(), nullable=False),
        sa.Column("descripcionPermiso", sa.Text(), nullable=False),
        sa.CheckConstraint("\"codigoPermiso\" ~ '^[a-z_]+$'", name=op.f("ck_permiso_codigo")),
        sa.PrimaryKeyConstraint("idPermiso", name=op.f("pk_permiso")),
        sa.UniqueConstraint("codigoPermiso", name=op.f("uq_permiso_codigoPermiso")),
        sa.UniqueConstraint("nombrePermiso", name=op.f("uq_permiso_nombrePermiso")),
    )
    op.create_table(
        "metricaModelo",
        sa.Column("idMetricaModelo", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idModelo", sa.BigInteger(), nullable=False),
        sa.Column("alcanceMetricaModelo", _enum("enumAlcanceMetrica"), nullable=False),
        sa.Column("nombreMetricaModelo", _enum("enumMetrica"), nullable=False),
        sa.Column("claseMetricaModelo", _enum("enumClase"), nullable=True),
        sa.Column("valorMetricaModelo", sa.Double(), nullable=False),
        sa.Column("desvioMetricaModelo", sa.Double(), nullable=True),
        sa.Column("cantidadMetricaModelo", sa.SmallInteger(), nullable=True),
        sa.CheckConstraint(
            '"cantidadMetricaModelo" IS NULL OR "cantidadMetricaModelo" > 0',
            name=op.f("ck_metricaModelo_cantidad"),
        ),
        sa.CheckConstraint(
            '"desvioMetricaModelo" IS NULL OR "desvioMetricaModelo" >= 0',
            name=op.f("ck_metricaModelo_desvio"),
        ),
        sa.CheckConstraint(
            "(\"nombreMetricaModelo\" IN ('precision', 'recall', 'f1', 'soporte')) = (\"claseMetricaModelo\" IS NOT NULL)",
            name=op.f("ck_metricaModelo_por_clase"),
        ),
        sa.ForeignKeyConstraint(
            ["idModelo"],
            ["modelo.idModelo"],
            name=op.f("fk_metricaModelo_idModelo"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("idMetricaModelo", name=op.f("pk_metricaModelo")),
        sa.UniqueConstraint(
            "idModelo",
            "alcanceMetricaModelo",
            "nombreMetricaModelo",
            "claseMetricaModelo",
            name="uq_metricaModelo_clave",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "perfilPermiso",
        sa.Column("idPerfilPermiso", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idPerfil", sa.BigInteger(), nullable=False),
        sa.Column("idPermiso", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["idPerfil"],
            ["perfil.idPerfil"],
            name=op.f("fk_perfilPermiso_idPerfil"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["idPermiso"],
            ["permiso.idPermiso"],
            name=op.f("fk_perfilPermiso_idPermiso"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idPerfilPermiso", name=op.f("pk_perfilPermiso")),
        sa.UniqueConstraint(
            "idPerfil", "idPermiso", name=op.f("uq_perfilPermiso_idPerfil_idPermiso")
        ),
    )
    op.create_index(
        op.f("ix_perfilPermiso_idPermiso"), "perfilPermiso", ["idPermiso"], unique=False
    )
    op.create_table(
        "usuario",
        sa.Column("idUsuario", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idPerfil", sa.BigInteger(), nullable=False),
        sa.Column("nombreUsuario", sa.Text(), nullable=False),
        sa.Column("hashContrasenaUsuario", sa.Text(), nullable=False),
        sa.Column("activoUsuario", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "intentosFallidosUsuario",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("fechaFinBloqueoUsuario", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "fechaAltaUsuario",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint('"intentosFallidosUsuario" >= 0', name=op.f("ck_usuario_intentos")),
        sa.CheckConstraint(
            "\"nombreUsuario\" ~ '^[a-z0-9._-]{3,50}$'", name=op.f("ck_usuario_nombre")
        ),
        sa.ForeignKeyConstraint(
            ["idPerfil"], ["perfil.idPerfil"], name=op.f("fk_usuario_idPerfil"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("idUsuario", name=op.f("pk_usuario")),
        sa.UniqueConstraint("nombreUsuario", name=op.f("uq_usuario_nombreUsuario")),
    )
    op.create_index(op.f("ix_usuario_idPerfil"), "usuario", ["idPerfil"], unique=False)
    op.create_table(
        "registroEvento",
        sa.Column("idRegistroEvento", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=True),
        sa.Column("tipoRegistroEvento", _enum("enumTipoEvento"), nullable=False),
        sa.Column(
            "fechaRegistroEvento",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ipRegistroEvento", postgresql.INET(), nullable=True),
        sa.Column(
            "detalleRegistroEvento",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "jsonb_typeof(\"detalleRegistroEvento\") = 'object'",
            name=op.f("ck_registroEvento_detalle"),
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_registroEvento_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idRegistroEvento", name=op.f("pk_registroEvento")),
    )
    op.create_index(
        "ix_registroEvento_fecha",
        "registroEvento",
        [sa.literal_column('"fechaRegistroEvento" DESC')],
        unique=False,
    )
    op.create_index(
        "ix_registroEvento_idUsuario_fecha",
        "registroEvento",
        ["idUsuario", sa.literal_column('"fechaRegistroEvento" DESC')],
        unique=False,
    )
    op.create_index(
        "ix_registroEvento_tipo_fecha",
        "registroEvento",
        ["tipoRegistroEvento", sa.literal_column('"fechaRegistroEvento" DESC')],
        unique=False,
    )
    op.create_table(
        "sesion",
        sa.Column("idSesion", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("hashTokenSesion", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "fechaInicioSesion",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "fechaUltimaActividadSesion",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaRevocacionSesion", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            '"fechaUltimaActividadSesion" >= "fechaInicioSesion"', name=op.f("ck_sesion_actividad")
        ),
        sa.CheckConstraint("\"hashTokenSesion\" ~ '^[0-9a-f]{64}$'", name=op.f("ck_sesion_hash")),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_sesion_idUsuario"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("idSesion", name=op.f("pk_sesion")),
        sa.UniqueConstraint("hashTokenSesion", name=op.f("uq_sesion_hashTokenSesion")),
    )
    op.create_index(
        "ix_sesion_idUsuario_vigente",
        "sesion",
        ["idUsuario"],
        unique=False,
        postgresql_where=sa.text('"fechaRevocacionSesion" IS NULL'),
    )
    op.create_table(
        "solicitud",
        sa.Column("idSolicitud", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idUsuario", sa.BigInteger(), nullable=False),
        sa.Column("origenSolicitud", _enum("enumOrigenFlujo"), nullable=False),
        sa.Column("tareaSolicitud", _enum("enumTarea"), nullable=False),
        sa.Column(
            "fechaSolicitud",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("codigoPruebaSolicitud", sa.BigInteger(), nullable=True),
        sa.Column("etiquetaRealSolicitud", _enum("enumClase"), nullable=True),
        sa.Column("atributosSolicitud", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("loteSolicitud", sa.UUID(), nullable=True),
        sa.CheckConstraint(
            '"atributosSolicitud" IS NULL OR jsonb_typeof("atributosSolicitud") = \'object\'',
            name=op.f("ck_solicitud_atributos"),
        ),
        sa.CheckConstraint(
            "\"etiquetaRealSolicitud\" IS NULL\n            OR (\"tareaSolicitud\" = 'binaria' AND \"etiquetaRealSolicitud\" IN ('Benigno', 'Ataque'))\n            OR (\"tareaSolicitud\" = 'multiclase' AND \"etiquetaRealSolicitud\" <> 'Ataque')",
            name=op.f("ck_solicitud_etiqueta_tarea"),
        ),
        sa.CheckConstraint(
            '("origenSolicitud" = \'prueba\'\n                 AND "codigoPruebaSolicitud" IS NOT NULL AND "etiquetaRealSolicitud" IS NOT NULL\n                 AND "atributosSolicitud" IS NULL AND "loteSolicitud" IS NULL)\n            OR ("origenSolicitud" = \'manual\'\n                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL\n                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NULL)\n            OR ("origenSolicitud" = \'lote\'\n                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL\n                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NOT NULL)',
            name=op.f("ck_solicitud_origen"),
        ),
        sa.ForeignKeyConstraint(
            ["idUsuario"],
            ["usuario.idUsuario"],
            name=op.f("fk_solicitud_idUsuario"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("idSolicitud", name=op.f("pk_solicitud")),
    )
    op.create_index(
        "ix_solicitud_fechaSolicitud",
        "solicitud",
        [sa.literal_column('"fechaSolicitud" DESC')],
        unique=False,
    )
    op.create_index(op.f("ix_solicitud_idUsuario"), "solicitud", ["idUsuario"], unique=False)
    op.create_index(
        "ix_solicitud_loteSolicitud",
        "solicitud",
        ["loteSolicitud"],
        unique=False,
        postgresql_where=sa.text('"loteSolicitud" IS NOT NULL'),
    )
    op.create_index(
        "ix_solicitud_origen_fecha",
        "solicitud",
        ["origenSolicitud", sa.literal_column('"fechaSolicitud" DESC')],
        unique=False,
    )
    op.create_table(
        "clasificacion",
        sa.Column("idClasificacion", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("idSolicitud", sa.BigInteger(), nullable=False),
        sa.Column("idModelo", sa.BigInteger(), nullable=False),
        sa.Column(
            "estadoClasificacion",
            _enum("enumEstadoClasificacion"),
            server_default=sa.text("'pendiente'"),
            nullable=False,
        ),
        sa.Column("claseClasificacion", _enum("enumClase"), nullable=True),
        sa.Column("puntajeClasificacion", sa.Double(), nullable=True),
        sa.Column("tiempoMsClasificacion", sa.Double(), nullable=True),
        sa.Column(
            "intentosClasificacion", sa.SmallInteger(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("errorClasificacion", sa.Text(), nullable=True),
        sa.Column(
            "fechaCreacionClasificacion",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fechaInicioClasificacion", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fechaFinClasificacion", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            '"intentosClasificacion" BETWEEN 0 AND 3', name=op.f("ck_clasificacion_intentos")
        ),
        sa.CheckConstraint(
            '"tiempoMsClasificacion" IS NULL OR "tiempoMsClasificacion" >= 0',
            name=op.f("ck_clasificacion_tiempo"),
        ),
        sa.CheckConstraint(
            '("estadoClasificacion" <> \'completado\'\n                 OR ("claseClasificacion" IS NOT NULL AND "puntajeClasificacion" IS NOT NULL\n                     AND "tiempoMsClasificacion" IS NOT NULL\n                     AND "fechaFinClasificacion" IS NOT NULL))\n            AND ("estadoClasificacion" <> \'fallido\'\n                 OR ("errorClasificacion" IS NOT NULL AND "fechaFinClasificacion" IS NOT NULL))\n            AND ("estadoClasificacion" <> \'en_proceso\' OR "fechaInicioClasificacion" IS NOT NULL)\n            AND ("estadoClasificacion" <> \'pendiente\'\n                 OR ("claseClasificacion" IS NULL AND "puntajeClasificacion" IS NULL))',
            name=op.f("ck_clasificacion_estado"),
        ),
        sa.ForeignKeyConstraint(
            ["idModelo"],
            ["modelo.idModelo"],
            name=op.f("fk_clasificacion_idModelo"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["idSolicitud"],
            ["solicitud.idSolicitud"],
            name=op.f("fk_clasificacion_idSolicitud"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("idClasificacion", name=op.f("pk_clasificacion")),
        sa.UniqueConstraint(
            "idSolicitud", "idModelo", name=op.f("uq_clasificacion_idSolicitud_idModelo")
        ),
    )
    op.create_index(
        "ix_clasificacion_cola",
        "clasificacion",
        ["estadoClasificacion", "idClasificacion"],
        unique=False,
        postgresql_where=sa.text("\"estadoClasificacion\" IN ('pendiente', 'en_proceso')"),
    )
    op.create_index(
        "ix_clasificacion_modelo_clase",
        "clasificacion",
        ["idModelo", "claseClasificacion"],
        unique=False,
    )

    _create_triggers()
    _seed()


def downgrade() -> None:
    op.execute('DROP TRIGGER "trg_registroEvento_sinTruncate" ON "registroEvento"')
    op.execute('DROP TRIGGER "trg_registroEvento_soloInsercion" ON "registroEvento"')
    op.execute('DROP FUNCTION "rechazarCambioRegistroEvento"()')
    for table in GUARD_TRIGGERS:
        op.execute(f'DROP TRIGGER "trg_{table}_gestorPerfiles" ON "{table}"')
    op.execute('DROP FUNCTION "verificarGestorPerfiles"()')
    op.drop_index("ix_clasificacion_modelo_clase", table_name="clasificacion")
    op.drop_index(
        "ix_clasificacion_cola",
        table_name="clasificacion",
        postgresql_where=sa.text("\"estadoClasificacion\" IN ('pendiente', 'en_proceso')"),
    )
    op.drop_table("clasificacion")
    op.drop_index("ix_solicitud_origen_fecha", table_name="solicitud")
    op.drop_index(
        "ix_solicitud_loteSolicitud",
        table_name="solicitud",
        postgresql_where=sa.text('"loteSolicitud" IS NOT NULL'),
    )
    op.drop_index(op.f("ix_solicitud_idUsuario"), table_name="solicitud")
    op.drop_index("ix_solicitud_fechaSolicitud", table_name="solicitud")
    op.drop_table("solicitud")
    op.drop_index(
        "ix_sesion_idUsuario_vigente",
        table_name="sesion",
        postgresql_where=sa.text('"fechaRevocacionSesion" IS NULL'),
    )
    op.drop_table("sesion")
    op.drop_index("ix_registroEvento_tipo_fecha", table_name="registroEvento")
    op.drop_index("ix_registroEvento_idUsuario_fecha", table_name="registroEvento")
    op.drop_index("ix_registroEvento_fecha", table_name="registroEvento")
    op.drop_table("registroEvento")
    op.drop_index(op.f("ix_usuario_idPerfil"), table_name="usuario")
    op.drop_table("usuario")
    op.drop_index(op.f("ix_perfilPermiso_idPermiso"), table_name="perfilPermiso")
    op.drop_table("perfilPermiso")
    op.drop_table("metricaModelo")
    op.drop_table("permiso")
    op.drop_index("uq_perfil_nombrePerfil_lower", table_name="perfil")
    op.drop_table("perfil")
    op.drop_index(
        "uq_modelo_activo", table_name="modelo", postgresql_where=sa.text('"activoModelo"')
    )
    op.drop_index("ix_modelo_condicion", table_name="modelo")
    op.drop_table("modelo")
    op.drop_table("configuracion")
    bind = op.get_bind()
    for name in reversed(list(ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=False)
