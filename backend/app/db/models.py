"""ORM models for the approved schema (docs/db-schema.md).

Classes and attributes are English (CLAUDE.md rule 5); the first argument of every
`mapped_column` is the Spanish database name. The initial migration creates exactly this schema
(a test compares both).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Double,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.enums import (
    PG_ENUM_NAMES,
    AlertState,
    DatasetPurpose,
    DeletionReason,
    EventType,
    FlowOrigin,
    JobState,
    MetricName,
    MetricScope,
    ModelType,
    SettingKey,
    Severity,
    Task,
    TrafficClass,
    UserState,
    WorkerType,
)


def pg_enum(enum_cls: type[StrEnum]) -> SAEnum:
    """Native PostgreSQL ENUM storing the member *values*; created by the migration."""
    return SAEnum(
        enum_cls,
        name=PG_ENUM_NAMES[enum_cls],
        values_callable=lambda e: [m.value for m in e],
        create_type=False,
        validate_strings=True,
    )


def pk(name: str) -> Mapped[int]:
    return mapped_column(name, BigInteger, Identity(always=True), primary_key=True)


TS = DateTime(timezone=True)
SHA256_CHECK = "~ '^[0-9a-f]{64}$'"


class Profile(Base):
    __tablename__ = "perfil"
    __table_args__ = (
        CheckConstraint(
            'char_length("nombrePerfil") BETWEEN 1 AND 50'
            ' AND "nombrePerfil" = btrim("nombrePerfil")',
            name="nombre",
        ),
        CheckConstraint(
            '"descripcionPerfil" IS NULL OR char_length("descripcionPerfil") <= 200',
            name="descripcion",
        ),
        Index("uq_perfil_nombrePerfil_lower", text('lower("nombrePerfil")'), unique=True),
    )

    id: Mapped[int] = pk("idPerfil")
    name: Mapped[str] = mapped_column("nombrePerfil", Text, nullable=False)
    description: Mapped[str | None] = mapped_column("descripcionPerfil", Text)
    active: Mapped[bool] = mapped_column(
        "activoPerfil", Boolean, nullable=False, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        "fechaCreacionPerfil", TS, nullable=False, server_default=func.now()
    )

    permission_links: Mapped[list[ProfilePermission]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )


class PermissionRow(Base):
    __tablename__ = "permiso"
    __table_args__ = (CheckConstraint("\"codigoPermiso\" ~ '^[a-z_]+$'", name="codigo"),)

    id: Mapped[int] = pk("idPermiso")
    code: Mapped[str] = mapped_column("codigoPermiso", Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column("nombrePermiso", Text, nullable=False, unique=True)
    description: Mapped[str] = mapped_column("descripcionPermiso", Text, nullable=False)


class ProfilePermission(Base):
    __tablename__ = "perfilPermiso"
    __table_args__ = (UniqueConstraint("idPerfil", "idPermiso"),)

    id: Mapped[int] = pk("idPerfilPermiso")
    profile_id: Mapped[int] = mapped_column(
        "idPerfil", ForeignKey("perfil.idPerfil", ondelete="CASCADE"), nullable=False
    )
    permission_id: Mapped[int] = mapped_column(
        "idPermiso",
        ForeignKey("permiso.idPermiso", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    profile: Mapped[Profile] = relationship(back_populates="permission_links")
    permission: Mapped[PermissionRow] = relationship(lazy="joined", innerjoin=True)


class User(Base):
    __tablename__ = "usuario"
    __table_args__ = (
        CheckConstraint("\"nombreUsuario\" ~ '^[a-z0-9._-]{3,50}$'", name="nombre"),
        CheckConstraint('"intentosFallidosUsuario" >= 0', name="intentos"),
        # Contract 4.0.0 (migration 0011): given names and surnames, required for every new
        # account; NULL only in accounts created before 0011 without them (asked on login).
        CheckConstraint(
            '"nombresUsuario" IS NULL OR (char_length("nombresUsuario") BETWEEN 1 '
            'AND 100 AND "nombresUsuario" = btrim("nombresUsuario"))',
            name="nombres",
        ),
        CheckConstraint(
            '"apellidosUsuario" IS NULL OR (char_length("apellidosUsuario") BETWEEN 1 '
            'AND 100 AND "apellidosUsuario" = btrim("apellidosUsuario"))',
            name="apellidos",
        ),
        # Contract 2.4.0 (migration 0005): email, stored lower-cased (case-insensitive unique).
        CheckConstraint(
            '"correoUsuario" IS NULL OR (char_length("correoUsuario") BETWEEN 3 AND 254 '
            'AND "correoUsuario" = lower(btrim("correoUsuario")) '
            "AND \"correoUsuario\" ~ '^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$')",
            name="correo",
        ),
        CheckConstraint(
            f'"hashTokenRecuperacionUsuario" IS NULL OR "hashTokenRecuperacionUsuario" '
            f"{SHA256_CHECK}",
            name="hash_token_recuperacion",
        ),
        CheckConstraint(
            f'"hashCodigoRecuperacionUsuario" IS NULL OR "hashCodigoRecuperacionUsuario" '
            f"{SHA256_CHECK}",
            name="hash_codigo_recuperacion",
        ),
        CheckConstraint(
            '("hashTokenRecuperacionUsuario" IS NULL) = ("hashCodigoRecuperacionUsuario" IS NULL) '
            'AND ("hashTokenRecuperacionUsuario" IS NULL) = '
            '("fechaVencimientoRecuperacionUsuario" IS NULL)',
            name="recuperacion",
        ),
        CheckConstraint(
            '"intentosRecuperacionUsuario" BETWEEN 0 AND 5', name="intentos_recuperacion"
        ),
        # Contract 3.1.0 (migration 0009): self-registration.
        CheckConstraint('"estadoUsuario" = \'activo\' OR NOT "activoUsuario"', name="estado"),
        CheckConstraint(
            '"motivoRegistroUsuario" IS NULL OR (char_length("motivoRegistroUsuario") '
            'BETWEEN 1 AND 500 AND "motivoRegistroUsuario" = btrim("motivoRegistroUsuario"))',
            name="motivo_registro",
        ),
        CheckConstraint(
            '"estadoUsuario" <> \'pendiente\' OR "motivoRegistroUsuario" IS NOT NULL',
            name="pendiente_motivo",
        ),
        CheckConstraint(
            '"motivoRechazoUsuario" IS NULL OR ("estadoUsuario" = \'rechazado\' '
            'AND char_length("motivoRechazoUsuario") BETWEEN 1 AND 500 '
            'AND "motivoRechazoUsuario" = btrim("motivoRechazoUsuario"))',
            name="motivo_rechazo",
        ),
        # Contract 3.2.0 (migration 0010): an account created with Google has no local password.
        CheckConstraint(
            '"hashContrasenaUsuario" IS NOT NULL OR "sujetoGoogleUsuario" IS NOT NULL',
            name="credencial",
        ),
        CheckConstraint(
            '"sujetoGoogleUsuario" IS NULL OR char_length("sujetoGoogleUsuario") BETWEEN 1 AND 255',
            name="sujeto_google",
        ),
    )

    id: Mapped[int] = pk("idUsuario")
    profile_id: Mapped[int] = mapped_column(
        "idPerfil", ForeignKey("perfil.idPerfil", ondelete="RESTRICT"), nullable=False, index=True
    )
    username: Mapped[str] = mapped_column("nombreUsuario", Text, nullable=False, unique=True)
    # Contract 4.0.0 (migration 0011): given names and surnames (the full name is derived).
    given_names: Mapped[str | None] = mapped_column("nombresUsuario", Text)
    surnames: Mapped[str | None] = mapped_column("apellidosUsuario", Text)
    # NULL only for an account created with "Continuar con Google" (contract 3.2.0).
    password_hash: Mapped[str | None] = mapped_column("hashContrasenaUsuario", Text)
    active: Mapped[bool] = mapped_column(
        "activoUsuario", Boolean, nullable=False, server_default=text("true")
    )
    failed_attempts: Mapped[int] = mapped_column(
        "intentosFallidosUsuario", SmallInteger, nullable=False, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column("fechaFinBloqueoUsuario", TS)
    created_at: Mapped[datetime] = mapped_column(
        "fechaAltaUsuario", TS, nullable=False, server_default=func.now()
    )
    # Contract 2.4.0: optional email (unique) and at most one pending password recovery.
    email: Mapped[str | None] = mapped_column("correoUsuario", Text, unique=True)
    recovery_token_hash: Mapped[str | None] = mapped_column(
        "hashTokenRecuperacionUsuario", CHAR(64), unique=True
    )
    recovery_code_hash: Mapped[str | None] = mapped_column(
        "hashCodigoRecuperacionUsuario", CHAR(64)
    )
    recovery_expires_at: Mapped[datetime | None] = mapped_column(
        "fechaVencimientoRecuperacionUsuario", TS
    )
    recovery_attempts: Mapped[int] = mapped_column(
        "intentosRecuperacionUsuario", SmallInteger, nullable=False, server_default=text("0")
    )
    # Contract 2.5.0 (migration 0006): the password was set by an administrator; until the user
    # chooses their own, only the password change, /api/auth/me and logout are allowed.
    must_change_password: Mapped[bool] = mapped_column(
        "debeCambiarContrasenaUsuario", Boolean, nullable=False, server_default=text("false")
    )
    # Contract 3.1.0 (migration 0009): self-registration. `state` is where the account stands
    # (pending approval, active or rejected); `registration_reason` answers "¿Para qué vas a usar
    # la plataforma?" (only self-registered accounts have one); `rejection_reason` is the
    # administrator's optional note when rejecting.
    state: Mapped[UserState] = mapped_column(
        "estadoUsuario", pg_enum(UserState), nullable=False, server_default=text("'activo'")
    )
    registration_reason: Mapped[str | None] = mapped_column("motivoRegistroUsuario", Text)
    rejection_reason: Mapped[str | None] = mapped_column("motivoRechazoUsuario", Text)
    # Contract 3.2.0 (migration 0010): the Google account ("sub" claim of the ID token) this
    # account logs in with, and when the user finished (or skipped) the guided tour (NULL: the
    # welcome is offered on the next login).
    google_subject: Mapped[str | None] = mapped_column("sujetoGoogleUsuario", Text, unique=True)
    tour_completed_at: Mapped[datetime | None] = mapped_column("fechaRecorridoUsuario", TS)
    # Contract 5.0.0 (migration 0012): alert digests by email (only with "gestionar alertas").
    notifications: Mapped[bool] = mapped_column(
        "notificacionesUsuario", Boolean, nullable=False, server_default=text("false")
    )

    profile: Mapped[Profile] = relationship(lazy="joined", innerjoin=True)

    @property
    def full_name(self) -> str | None:
        """ "Nombres Apellidos" (what the interface, emails and reports show), or None."""
        parts = [p for p in (self.given_names, self.surnames) if p]
        return " ".join(parts) or None

    @property
    def name_missing(self) -> bool:
        return not self.given_names or not self.surnames


class UserSession(Base):
    __tablename__ = "sesion"
    __table_args__ = (
        CheckConstraint(f'"hashTokenSesion" {SHA256_CHECK}', name="hash"),
        CheckConstraint('"fechaUltimaActividadSesion" >= "fechaInicioSesion"', name="actividad"),
        Index(
            "ix_sesion_idUsuario_vigente",
            "idUsuario",
            postgresql_where=text('"fechaRevocacionSesion" IS NULL'),
        ),
    )

    id: Mapped[int] = pk("idSesion")
    user_id: Mapped[int] = mapped_column(
        "idUsuario", ForeignKey("usuario.idUsuario", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(
        "hashTokenSesion", CHAR(64), nullable=False, unique=True
    )
    started_at: Mapped[datetime] = mapped_column(
        "fechaInicioSesion", TS, nullable=False, server_default=func.now()
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        "fechaUltimaActividadSesion", TS, nullable=False, server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column("fechaRevocacionSesion", TS)

    user: Mapped[User] = relationship(lazy="joined", innerjoin=True)


class Model(Base):
    __tablename__ = "modelo"
    __table_args__ = (
        CheckConstraint('"tamanoModelo" > 0', name="tamano"),
        CheckConstraint(
            '"proporcionAtaqueModelo" > 0 AND "proporcionAtaqueModelo" < 1', name="proporcion"
        ),
        CheckConstraint(f'"hashModelo" {SHA256_CHECK}', name="hash"),
        CheckConstraint(
            'NOT "activoModelo" OR "fechaActivacionModelo" IS NOT NULL', name="activacion"
        ),
        CheckConstraint(f'"hashPrediccionesModelo" {SHA256_CHECK}', name="hash_predicciones"),
        CheckConstraint("jsonb_typeof(\"manifiestoModelo\") = 'object'", name="manifiesto"),
        Index(
            "uq_modelo_activo",
            "tipoModelo",
            "tareaModelo",
            unique=True,
            postgresql_where=text('"activoModelo"'),
        ),
        Index("ix_modelo_condicion", "tareaModelo", "tamanoModelo", "proporcionAtaqueModelo"),
    )

    id: Mapped[int] = pk("idModelo")
    version: Mapped[str] = mapped_column("versionModelo", Text, nullable=False, unique=True)
    model_type: Mapped[ModelType] = mapped_column("tipoModelo", pg_enum(ModelType), nullable=False)
    task: Mapped[Task] = mapped_column("tareaModelo", pg_enum(Task), nullable=False)
    size: Mapped[int] = mapped_column("tamanoModelo", Integer, nullable=False)
    attack_proportion: Mapped[Decimal] = mapped_column(
        "proporcionAtaqueModelo", Numeric(3, 2), nullable=False
    )
    path: Mapped[str] = mapped_column("rutaModelo", Text, nullable=False, unique=True)
    sha256: Mapped[str] = mapped_column("hashModelo", CHAR(64), nullable=False)
    predictions_sha256: Mapped[str] = mapped_column(
        "hashPrediccionesModelo", CHAR(64), nullable=False
    )
    manifest: Mapped[dict[str, Any]] = mapped_column("manifiestoModelo", JSONB, nullable=False)
    active: Mapped[bool] = mapped_column(
        "activoModelo", Boolean, nullable=False, server_default=text("false")
    )
    # Migration 0008: true when model.joblib and test_predictions.parquet were verified against
    # the manifest on registration; false for a model registered only from the reference
    # experiment's committed results (results/referencia/), without its artifact (fresh clone).
    artifact_verified: Mapped[bool] = mapped_column(
        "artefactoVerificadoModelo", Boolean, nullable=False, server_default=text("true")
    )
    registered_at: Mapped[datetime] = mapped_column(
        "fechaRegistroModelo", TS, nullable=False, server_default=func.now()
    )
    # Migration 0013 (contract 5.0.0, phase 2): the retraining that produced the model (None:
    # reference experiment) and its first activation (None: never activated).
    retraining_id: Mapped[int | None] = mapped_column(
        "idReentrenamiento",
        ForeignKey("reentrenamiento.idReentrenamiento", ondelete="RESTRICT"),
        index=True,
    )
    activated_at: Mapped[datetime | None] = mapped_column("fechaActivacionModelo", TS)


_PER_CLASS = "'precision', 'recall', 'f1', 'soporte'"


class ModelMetric(Base):
    __tablename__ = "metricaModelo"
    __table_args__ = (
        UniqueConstraint(
            "idModelo",
            "alcanceMetricaModelo",
            "nombreMetricaModelo",
            "claseMetricaModelo",
            name="uq_metricaModelo_clave",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            f'("nombreMetricaModelo" IN ({_PER_CLASS})) = ("claseMetricaModelo" IS NOT NULL)',
            name="por_clase",
        ),
        CheckConstraint(
            '"desvioMetricaModelo" IS NULL OR "desvioMetricaModelo" >= 0', name="desvio"
        ),
        CheckConstraint(
            '"cantidadMetricaModelo" IS NULL OR "cantidadMetricaModelo" > 0', name="cantidad"
        ),
    )

    id: Mapped[int] = pk("idMetricaModelo")
    model_id: Mapped[int] = mapped_column(
        "idModelo", ForeignKey("modelo.idModelo", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[MetricScope] = mapped_column(
        "alcanceMetricaModelo", pg_enum(MetricScope), nullable=False
    )
    name: Mapped[MetricName] = mapped_column(
        "nombreMetricaModelo", pg_enum(MetricName), nullable=False
    )
    traffic_class: Mapped[TrafficClass | None] = mapped_column(
        "claseMetricaModelo", pg_enum(TrafficClass)
    )
    value: Mapped[float] = mapped_column("valorMetricaModelo", Double, nullable=False)
    std: Mapped[float | None] = mapped_column("desvioMetricaModelo", Double)
    count: Mapped[int | None] = mapped_column("cantidadMetricaModelo", SmallInteger)


class ClassificationRequest(Base):
    __tablename__ = "solicitud"
    __table_args__ = (
        CheckConstraint(
            """("origenSolicitud" IN ('prueba', 'simulacion')
                 AND "codigoPruebaSolicitud" IS NOT NULL AND "etiquetaRealSolicitud" IS NOT NULL
                 AND "atributosSolicitud" IS NULL AND "loteSolicitud" IS NULL
                 AND "codigoFlujoSolicitud" IS NULL)
            OR ("origenSolicitud" = 'manual'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NULL
                 AND "codigoFlujoSolicitud" IS NULL)
            OR ("origenSolicitud" = 'lote'
                 AND "codigoPruebaSolicitud" IS NULL AND "etiquetaRealSolicitud" IS NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NOT NULL
                 AND "codigoFlujoSolicitud" IS NULL)
            OR ("origenSolicitud" = 'sensor'
                 AND "codigoPruebaSolicitud" IS NULL AND "codigoFlujoSolicitud" IS NOT NULL
                 AND "etiquetaRealSolicitud" IS NOT NULL
                 AND "atributosSolicitud" IS NOT NULL AND "loteSolicitud" IS NULL)""",
            name="origen",
        ),
        # Contract 5.0.0 (migration 0012): only a flow of the simulated stream has (synthetic)
        # IPs, and a port or protocol only when the source data has them.
        CheckConstraint(
            """("origenSolicitud" = 'sensor')
                 = ("ipOrigenSolicitud" IS NOT NULL AND "ipDestinoSolicitud" IS NOT NULL)
            AND ("origenSolicitud" = 'sensor'
                 OR ("puertoDestinoSolicitud" IS NULL AND "protocoloSolicitud" IS NULL))""",
            name="red",
        ),
        CheckConstraint(
            '"puertoDestinoSolicitud" IS NULL OR "puertoDestinoSolicitud" BETWEEN 0 AND 65535',
            name="puerto",
        ),
        CheckConstraint(
            '"protocoloSolicitud" IS NULL OR char_length("protocoloSolicitud") BETWEEN 1 AND 20',
            name="protocolo",
        ),
        CheckConstraint(
            """"etiquetaRealSolicitud" IS NULL
            OR ("tareaSolicitud" = 'binaria' AND "etiquetaRealSolicitud" IN ('Benigno', 'Ataque'))
            OR ("tareaSolicitud" = 'multiclase' AND "etiquetaRealSolicitud" <> 'Ataque')""",
            name="etiqueta_tarea",
        ),
        CheckConstraint(
            '"atributosSolicitud" IS NULL OR jsonb_typeof("atributosSolicitud") = \'object\'',
            name="atributos",
        ),
        Index("ix_solicitud_fechaSolicitud", text('"fechaSolicitud" DESC')),
        Index("ix_solicitud_origen_fecha", "origenSolicitud", text('"fechaSolicitud" DESC')),
        Index(
            "ix_solicitud_codigoFlujoSolicitud",
            "codigoFlujoSolicitud",
            postgresql_where=text('"codigoFlujoSolicitud" IS NOT NULL'),
        ),
        Index(
            "ix_solicitud_loteSolicitud",
            "loteSolicitud",
            postgresql_where=text('"loteSolicitud" IS NOT NULL'),
        ),
    )

    id: Mapped[int] = pk("idSolicitud")
    user_id: Mapped[int] = mapped_column(
        "idUsuario",
        ForeignKey("usuario.idUsuario", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    origin: Mapped[FlowOrigin] = mapped_column(
        "origenSolicitud", pg_enum(FlowOrigin), nullable=False
    )
    task: Mapped[Task] = mapped_column("tareaSolicitud", pg_enum(Task), nullable=False)
    requested_at: Mapped[datetime] = mapped_column(
        "fechaSolicitud", TS, nullable=False, server_default=func.now()
    )
    test_flow_id: Mapped[int | None] = mapped_column("codigoPruebaSolicitud", BigInteger)
    true_label: Mapped[TrafficClass | None] = mapped_column(
        "etiquetaRealSolicitud", pg_enum(TrafficClass)
    )
    features: Mapped[dict[str, Any] | None] = mapped_column("atributosSolicitud", JSONB)
    batch_id: Mapped[uuid.UUID | None] = mapped_column("loteSolicitud", UUID(as_uuid=True))
    # Contract 5.0.0 (migration 0012): a flow of the simulated stream. `true_label` holds its
    # dataset label, used ONLY for the live evaluation, never for alerts, severity or verdicts.
    stream_flow_id: Mapped[int | None] = mapped_column("codigoFlujoSolicitud", BigInteger)
    source_ip: Mapped[str | None] = mapped_column("ipOrigenSolicitud", INET)
    destination_ip: Mapped[str | None] = mapped_column("ipDestinoSolicitud", INET)
    destination_port: Mapped[int | None] = mapped_column("puertoDestinoSolicitud", Integer)
    protocol: Mapped[str | None] = mapped_column("protocoloSolicitud", Text)

    classifications: Mapped[list[Classification]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )


class Classification(Base):
    __tablename__ = "clasificacion"
    __table_args__ = (
        UniqueConstraint("idSolicitud", "idModelo"),
        CheckConstraint(
            '"tiempoMsClasificacion" IS NULL OR "tiempoMsClasificacion" >= 0', name="tiempo"
        ),
        CheckConstraint('"intentosClasificacion" BETWEEN 0 AND 3', name="intentos"),
        CheckConstraint(
            """("estadoClasificacion" <> 'completado'
                 OR ("claseClasificacion" IS NOT NULL AND "puntajeClasificacion" IS NOT NULL
                     AND "tiempoMsClasificacion" IS NOT NULL
                     AND "fechaFinClasificacion" IS NOT NULL))
            AND ("estadoClasificacion" <> 'fallido'
                 OR ("errorClasificacion" IS NOT NULL AND "fechaFinClasificacion" IS NOT NULL))
            AND ("estadoClasificacion" <> 'en_proceso' OR "fechaInicioClasificacion" IS NOT NULL)
            AND ("estadoClasificacion" <> 'pendiente'
                 OR ("claseClasificacion" IS NULL AND "puntajeClasificacion" IS NULL))""",
            name="estado",
        ),
        Index(
            "ix_clasificacion_cola",
            "estadoClasificacion",
            "idClasificacion",
            postgresql_where=text("\"estadoClasificacion\" IN ('pendiente', 'en_proceso')"),
        ),
        Index("ix_clasificacion_modelo_clase", "idModelo", "claseClasificacion"),
    )

    id: Mapped[int] = pk("idClasificacion")
    request_id: Mapped[int] = mapped_column(
        "idSolicitud", ForeignKey("solicitud.idSolicitud", ondelete="CASCADE"), nullable=False
    )
    model_id: Mapped[int] = mapped_column(
        "idModelo", ForeignKey("modelo.idModelo", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[JobState] = mapped_column(
        "estadoClasificacion",
        pg_enum(JobState),
        nullable=False,
        server_default=text("'pendiente'"),
    )
    predicted_class: Mapped[TrafficClass | None] = mapped_column(
        "claseClasificacion", pg_enum(TrafficClass)
    )
    score: Mapped[float | None] = mapped_column("puntajeClasificacion", Double)
    time_ms: Mapped[float | None] = mapped_column("tiempoMsClasificacion", Double)
    attempts: Mapped[int] = mapped_column(
        "intentosClasificacion", SmallInteger, nullable=False, server_default=text("0")
    )
    error: Mapped[str | None] = mapped_column("errorClasificacion", Text)
    created_at: Mapped[datetime] = mapped_column(
        "fechaCreacionClasificacion", TS, nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column("fechaInicioClasificacion", TS)
    finished_at: Mapped[datetime | None] = mapped_column("fechaFinClasificacion", TS)

    request: Mapped[ClassificationRequest] = relationship(back_populates="classifications")
    model: Mapped[Model] = relationship()


class AuditEvent(Base):
    __tablename__ = "registroEvento"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(\"detalleRegistroEvento\") = 'object'", name="detalle"),
        Index("ix_registroEvento_fecha", text('"fechaRegistroEvento" DESC')),
        Index("ix_registroEvento_idUsuario_fecha", "idUsuario", text('"fechaRegistroEvento" DESC')),
        Index(
            "ix_registroEvento_tipo_fecha", "tipoRegistroEvento", text('"fechaRegistroEvento" DESC')
        ),
    )

    id: Mapped[int] = pk("idRegistroEvento")
    user_id: Mapped[int | None] = mapped_column(
        "idUsuario", ForeignKey("usuario.idUsuario", ondelete="RESTRICT")
    )
    event_type: Mapped[EventType] = mapped_column(
        "tipoRegistroEvento", pg_enum(EventType), nullable=False
    )
    occurred_at: Mapped[datetime] = mapped_column(
        "fechaRegistroEvento", TS, nullable=False, server_default=func.now()
    )
    ip: Mapped[str | None] = mapped_column("ipRegistroEvento", INET)
    detail: Mapped[dict[str, Any]] = mapped_column(
        "detalleRegistroEvento", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class Setting(Base):
    __tablename__ = "configuracion"

    id: Mapped[int] = pk("idConfiguracion")
    key: Mapped[SettingKey] = mapped_column(
        "claveConfiguracion", pg_enum(SettingKey), nullable=False, unique=True
    )
    value: Mapped[Any] = mapped_column("valorConfiguracion", JSONB, nullable=False)
    description: Mapped[str] = mapped_column("descripcionConfiguracion", Text, nullable=False)


def _hash_check(column: str, name: str, nullable: bool = False) -> CheckConstraint:
    expr = f'"{column}" {SHA256_CHECK}'
    if nullable:
        expr = f'"{column}" IS NULL OR {expr}'
    return CheckConstraint(expr, name=name)


def _queue_checks(table: str) -> tuple[CheckConstraint, ...]:
    state, start, end, error = (
        f"{p}{table}" for p in ("estado", "fechaInicio", "fechaFin", "error")
    )
    return (
        CheckConstraint(
            f"""("{state}" <> 'en_proceso' OR "{start}" IS NOT NULL)
            AND ("{state}" NOT IN ('completado', 'fallido') OR "{end}" IS NOT NULL)
            AND ("{state}" <> 'fallido' OR "{error}" IS NOT NULL)""",
            name="estado",
        ),
    )


def _queue_index(table: str) -> Index:
    return Index(
        f"ix_{table}_cola",
        f"estado{table[0].upper()}{table[1:]}",
        f"id{table[0].upper()}{table[1:]}",
        postgresql_where=text(
            f"\"estado{table[0].upper()}{table[1:]}\" IN ('pendiente', 'en_proceso')"
        ),
    )


class Dataset(Base):
    __tablename__ = "conjuntoDatos"
    __table_args__ = (
        CheckConstraint('char_length("nombreConjuntoDatos") BETWEEN 1 AND 100', name="nombre"),
        CheckConstraint(
            """("rutaConjuntoDatos" IS NULL) = ("fechaEliminacionConjuntoDatos" IS NOT NULL)
            AND ("fechaEliminacionConjuntoDatos" IS NULL)
                = ("motivoEliminacionConjuntoDatos" IS NULL)""",
            name="eliminacion",
        ),
        CheckConstraint(
            """"propositoConjuntoDatos" <> 'entrenamiento'
            OR "columnaEtiquetaConjuntoDatos" IS NOT NULL""",
            name="etiqueta",
        ),
        CheckConstraint(
            '"filasOrigenConjuntoDatos" > 0 AND "columnasOrigenConjuntoDatos" > 0'
            ' AND "filasConjuntoDatos" > 0 AND "columnasConjuntoDatos" >= 2',
            name="tamanos",
        ),
        CheckConstraint("jsonb_typeof(\"informeConjuntoDatos\") = 'object'", name="informe"),
        _hash_check("hashOrigenConjuntoDatos", "hash_origen"),
        _hash_check("hashConjuntoDatos", "hash"),
        Index(
            "ix_conjuntoDatos_vencimiento",
            "fechaVencimientoConjuntoDatos",
            postgresql_where=text('"fechaEliminacionConjuntoDatos" IS NULL'),
        ),
    )

    id: Mapped[int] = pk("idConjuntoDatos")
    user_id: Mapped[int] = mapped_column(
        "idUsuario",
        ForeignKey("usuario.idUsuario", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column("nombreConjuntoDatos", Text, nullable=False)
    purpose: Mapped[DatasetPurpose] = mapped_column(
        "propositoConjuntoDatos", pg_enum(DatasetPurpose), nullable=False
    )
    label_column: Mapped[str | None] = mapped_column("columnaEtiquetaConjuntoDatos", Text)
    raw_sha256: Mapped[str] = mapped_column("hashOrigenConjuntoDatos", CHAR(64), nullable=False)
    sha256: Mapped[str] = mapped_column("hashConjuntoDatos", CHAR(64), nullable=False)
    path: Mapped[str | None] = mapped_column("rutaConjuntoDatos", Text)
    raw_rows: Mapped[int] = mapped_column("filasOrigenConjuntoDatos", Integer, nullable=False)
    raw_columns: Mapped[int] = mapped_column("columnasOrigenConjuntoDatos", Integer, nullable=False)
    rows: Mapped[int] = mapped_column("filasConjuntoDatos", Integer, nullable=False)
    columns: Mapped[int] = mapped_column("columnasConjuntoDatos", Integer, nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column("informeConjuntoDatos", JSONB, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        "fechaCargaConjuntoDatos", TS, nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(
        "fechaVencimientoConjuntoDatos", TS, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column("fechaEliminacionConjuntoDatos", TS)
    deletion_reason: Mapped[DeletionReason | None] = mapped_column(
        "motivoEliminacionConjuntoDatos", pg_enum(DeletionReason)
    )

    classes: Mapped[list[DatasetClass]] = relationship(
        back_populates="dataset", order_by="DatasetClass.id"
    )
    user: Mapped[User] = relationship(lazy="joined", innerjoin=True)


class DatasetClass(Base):
    __tablename__ = "claseConjunto"
    __table_args__ = (
        UniqueConstraint("idConjuntoDatos", "nombreClaseConjunto"),
        CheckConstraint('char_length("nombreClaseConjunto") BETWEEN 1 AND 100', name="nombre"),
        CheckConstraint('"cantidadClaseConjunto" >= 1', name="cantidad"),
    )

    id: Mapped[int] = pk("idClaseConjunto")
    dataset_id: Mapped[int] = mapped_column(
        "idConjuntoDatos",
        ForeignKey("conjuntoDatos.idConjuntoDatos", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column("nombreClaseConjunto", Text, nullable=False)
    count: Mapped[int] = mapped_column("cantidadClaseConjunto", Integer, nullable=False)

    dataset: Mapped[Dataset] = relationship(back_populates="classes")


class Training(Base):
    __tablename__ = "entrenamiento"
    __table_args__ = (
        *_queue_checks("Entrenamiento"),
        CheckConstraint('"intentosEntrenamiento" BETWEEN 0 AND 2', name="intentos"),
        # Contract 3.1.0 (migration 0009): a name the owner can edit.
        CheckConstraint(
            'char_length("nombreEntrenamiento") BETWEEN 1 AND 120'
            ' AND "nombreEntrenamiento" = btrim("nombreEntrenamiento")',
            name="nombre",
        ),
        _queue_index("entrenamiento"),
    )

    id: Mapped[int] = pk("idEntrenamiento")
    dataset_id: Mapped[int] = mapped_column(
        "idConjuntoDatos",
        ForeignKey("conjuntoDatos.idConjuntoDatos", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        "idUsuario", ForeignKey("usuario.idUsuario", ondelete="RESTRICT"), nullable=False
    )
    # Default: the dataset's name and the creation date (app.api.lab.default_training_name).
    name: Mapped[str] = mapped_column("nombreEntrenamiento", Text, nullable=False)
    state: Mapped[JobState] = mapped_column(
        "estadoEntrenamiento",
        pg_enum(JobState),
        nullable=False,
        server_default=text("'pendiente'"),
    )
    attempts: Mapped[int] = mapped_column(
        "intentosEntrenamiento", SmallInteger, nullable=False, server_default=text("0")
    )
    error: Mapped[str | None] = mapped_column("errorEntrenamiento", Text)
    created_at: Mapped[datetime] = mapped_column(
        "fechaCreacionEntrenamiento", TS, nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column("fechaInicioEntrenamiento", TS)
    finished_at: Mapped[datetime | None] = mapped_column("fechaFinEntrenamiento", TS)

    dataset: Mapped[Dataset] = relationship(lazy="joined", innerjoin=True)
    user: Mapped[User] = relationship(lazy="joined", innerjoin=True)
    models: Mapped[list[TrainedModel]] = relationship(
        back_populates="training", order_by="TrainedModel.id"
    )


class TrainedModel(Base):
    __tablename__ = "modeloEntrenado"
    __table_args__ = (
        UniqueConstraint("idEntrenamiento", "tipoModeloEntrenado"),
        CheckConstraint(
            '("rutaModeloEntrenado" IS NULL) = ("fechaEliminacionModeloEntrenado" IS NOT NULL)',
            name="eliminacion",
        ),
        CheckConstraint(
            "jsonb_typeof(\"manifiestoModeloEntrenado\") = 'object'", name="manifiesto"
        ),
        _hash_check("hashModeloEntrenado", "hash"),
    )

    id: Mapped[int] = pk("idModeloEntrenado")
    training_id: Mapped[int] = mapped_column(
        "idEntrenamiento",
        ForeignKey("entrenamiento.idEntrenamiento", ondelete="RESTRICT"),
        nullable=False,
    )
    model_type: Mapped[ModelType] = mapped_column(
        "tipoModeloEntrenado", pg_enum(ModelType), nullable=False
    )
    path: Mapped[str | None] = mapped_column("rutaModeloEntrenado", Text)
    sha256: Mapped[str] = mapped_column("hashModeloEntrenado", CHAR(64), nullable=False)
    manifest: Mapped[dict[str, Any]] = mapped_column(
        "manifiestoModeloEntrenado", JSONB, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column("fechaEliminacionModeloEntrenado", TS)

    training: Mapped[Training] = relationship(back_populates="models")


class DatasetClassification(Base):
    __tablename__ = "clasificacionConjunto"
    __table_args__ = (
        *_queue_checks("ClasificacionConjunto"),
        CheckConstraint('"intentosClasificacionConjunto" BETWEEN 0 AND 3', name="intentos"),
        CheckConstraint(
            """("estadoClasificacionConjunto" <> 'completado'
                 OR "hashClasificacionConjunto" IS NOT NULL)
            AND (("rutaClasificacionConjunto" IS NOT NULL)
                 = ("estadoClasificacionConjunto" = 'completado'
                    AND "fechaEliminacionClasificacionConjunto" IS NULL))""",
            name="resultado",
        ),
        _hash_check("hashClasificacionConjunto", "hash", nullable=True),
        _queue_index("clasificacionConjunto"),
    )

    id: Mapped[int] = pk("idClasificacionConjunto")
    training_id: Mapped[int] = mapped_column(
        "idEntrenamiento",
        ForeignKey("entrenamiento.idEntrenamiento", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    dataset_id: Mapped[int] = mapped_column(
        "idConjuntoDatos",
        ForeignKey("conjuntoDatos.idConjuntoDatos", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        "idUsuario", ForeignKey("usuario.idUsuario", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[JobState] = mapped_column(
        "estadoClasificacionConjunto",
        pg_enum(JobState),
        nullable=False,
        server_default=text("'pendiente'"),
    )
    attempts: Mapped[int] = mapped_column(
        "intentosClasificacionConjunto", SmallInteger, nullable=False, server_default=text("0")
    )
    error: Mapped[str | None] = mapped_column("errorClasificacionConjunto", Text)
    path: Mapped[str | None] = mapped_column("rutaClasificacionConjunto", Text)
    sha256: Mapped[str | None] = mapped_column("hashClasificacionConjunto", CHAR(64))
    created_at: Mapped[datetime] = mapped_column(
        "fechaCreacionClasificacionConjunto", TS, nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column("fechaInicioClasificacionConjunto", TS)
    finished_at: Mapped[datetime | None] = mapped_column("fechaFinClasificacionConjunto", TS)
    deleted_at: Mapped[datetime | None] = mapped_column("fechaEliminacionClasificacionConjunto", TS)

    training: Mapped[Training] = relationship(lazy="joined", innerjoin=True)
    dataset: Mapped[Dataset] = relationship(lazy="joined", innerjoin=True)
    user: Mapped[User] = relationship(lazy="joined", innerjoin=True)


class Worker(Base):
    __tablename__ = "trabajador"

    id: Mapped[int] = pk("idTrabajador")
    name: Mapped[str] = mapped_column("nombreTrabajador", Text, nullable=False, unique=True)
    worker_type: Mapped[WorkerType] = mapped_column(
        "tipoTrabajador", pg_enum(WorkerType), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column("fechaInicioTrabajador", TS, nullable=False)
    heartbeat_at: Mapped[datetime] = mapped_column("fechaLatidoTrabajador", TS, nullable=False)


class Alert(Base):
    """Contract 5.0.0 (migration 0012): one alert per group of flows of the simulated stream
    (same simulated source and majority family within the grouping window)."""

    __tablename__ = "alerta"
    __table_args__ = (
        CheckConstraint(
            '("fechaCierreAlerta" IS NOT NULL) = ("estadoAlerta" = \'cerrada\')',
            name="cierre",
        ),
        CheckConstraint('"ocurrenciasAlerta" >= 1', name="ocurrencias"),
        CheckConstraint("\"familiaAlerta\" NOT IN ('Benigno', 'Ataque')", name="familia"),
        CheckConstraint('"fechaUltimaAlerta" >= "fechaCreacionAlerta"', name="ultima"),
        CheckConstraint(
            '"fechaAnonimizacionAlerta" IS NULL OR "estadoAlerta" = \'cerrada\'',
            name="anonimizacion",
        ),
        Index("ix_alerta_estado_fecha", "estadoAlerta", text('"fechaCreacionAlerta" DESC')),
        Index(
            "ix_alerta_agrupacion",
            "ipOrigenAlerta",
            "familiaAlerta",
            text('"fechaUltimaAlerta" DESC'),
            postgresql_where=text("\"estadoAlerta\" IN ('nueva', 'en_revision')"),
        ),
        Index(
            "ix_alerta_idUsuario",
            "idUsuario",
            postgresql_where=text('"idUsuario" IS NOT NULL'),
        ),
        Index(
            "ix_alerta_notificacion",
            "fechaCreacionAlerta",
            postgresql_where=text('"fechaNotificacionAlerta" IS NULL'),
        ),
    )

    id: Mapped[int] = pk("idAlerta")
    # The flow that opened the alert.
    request_id: Mapped[int] = mapped_column(
        "idSolicitud",
        ForeignKey("solicitud.idSolicitud", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    assignee_id: Mapped[int | None] = mapped_column(
        "idUsuario", ForeignKey("usuario.idUsuario", ondelete="RESTRICT")
    )
    source_ip: Mapped[str] = mapped_column("ipOrigenAlerta", INET, nullable=False)
    family: Mapped[TrafficClass] = mapped_column(
        "familiaAlerta", pg_enum(TrafficClass), nullable=False
    )
    severity: Mapped[Severity] = mapped_column("severidadAlerta", pg_enum(Severity), nullable=False)
    state: Mapped[AlertState] = mapped_column(
        "estadoAlerta", pg_enum(AlertState), nullable=False, server_default=text("'nueva'")
    )
    occurrences: Mapped[int] = mapped_column(
        "ocurrenciasAlerta", Integer, nullable=False, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        "fechaCreacionAlerta", TS, nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        "fechaUltimaAlerta", TS, nullable=False, server_default=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column("fechaCierreAlerta", TS)
    notified_at: Mapped[datetime | None] = mapped_column("fechaNotificacionAlerta", TS)
    # Migration 0014: anonymized by the retention (None: not anonymized).
    anonymized_at: Mapped[datetime | None] = mapped_column("fechaAnonimizacionAlerta", TS)

    assignee: Mapped[User | None] = relationship()
    flows: Mapped[list[AlertFlow]] = relationship(
        back_populates="alert", order_by="AlertFlow.id", cascade="all, delete-orphan"
    )
    verdict: Mapped[Verdict | None] = relationship(
        back_populates="alert", uselist=False, cascade="all, delete-orphan"
    )


class AlertFlow(Base):
    """A flow of an alert, with the severity of that flow alone."""

    __tablename__ = "alertaSolicitud"

    id: Mapped[int] = pk("idAlertaSolicitud")
    alert_id: Mapped[int] = mapped_column(
        "idAlerta", ForeignKey("alerta.idAlerta", ondelete="CASCADE"), nullable=False, index=True
    )
    request_id: Mapped[int] = mapped_column(
        "idSolicitud",
        ForeignKey("solicitud.idSolicitud", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    severity: Mapped[Severity] = mapped_column(
        "severidadAlertaSolicitud", pg_enum(Severity), nullable=False
    )
    added_at: Mapped[datetime] = mapped_column(
        "fechaAlertaSolicitud", TS, nullable=False, server_default=func.now()
    )

    alert: Mapped[Alert] = relationship(back_populates="flows")
    request: Mapped[ClassificationRequest] = relationship()


class Verdict(Base):
    """The analyst's real class for an alert: every flow of the alert becomes a labeled
    example for retraining."""

    __tablename__ = "veredicto"
    __table_args__ = (
        CheckConstraint("\"claseVeredicto\" <> 'Ataque'", name="clase"),
        CheckConstraint(
            '"comentarioVeredicto" IS NULL'
            ' OR char_length("comentarioVeredicto") BETWEEN 1 AND 2000',
            name="comentario",
        ),
    )

    id: Mapped[int] = pk("idVeredicto")
    alert_id: Mapped[int] = mapped_column(
        "idAlerta", ForeignKey("alerta.idAlerta", ondelete="CASCADE"), nullable=False, unique=True
    )
    user_id: Mapped[int] = mapped_column(
        "idUsuario", ForeignKey("usuario.idUsuario", ondelete="RESTRICT"), nullable=False
    )
    true_class: Mapped[TrafficClass] = mapped_column(
        "claseVeredicto", pg_enum(TrafficClass), nullable=False
    )
    comment: Mapped[str | None] = mapped_column("comentarioVeredicto", Text)
    recorded_at: Mapped[datetime] = mapped_column(
        "fechaVeredicto", TS, nullable=False, server_default=func.now()
    )

    alert: Mapped[Alert] = relationship(back_populates="verdict")
    user: Mapped[User] = relationship(lazy="joined")


class Notification(Base):
    """A digest email (one per window, to every recipient), for the hourly cap."""

    __tablename__ = "notificacion"
    __table_args__ = (
        CheckConstraint(
            '"alertasNotificacion" >= 1 AND "destinatariosNotificacion" >= 0 '
            'AND "enviadosNotificacion" BETWEEN 0 AND "destinatariosNotificacion"',
            name="cantidades",
        ),
        Index("ix_notificacion_fecha", text('"fechaNotificacion" DESC')),
    )

    id: Mapped[int] = pk("idNotificacion")
    sent_at: Mapped[datetime] = mapped_column(
        "fechaNotificacion", TS, nullable=False, server_default=func.now()
    )
    alerts: Mapped[int] = mapped_column("alertasNotificacion", Integer, nullable=False)
    recipients: Mapped[int] = mapped_column("destinatariosNotificacion", Integer, nullable=False)
    sent: Mapped[int] = mapped_column("enviadosNotificacion", Integer, nullable=False)


class Retraining(Base):
    """A retraining with the analysts' verdicts (migration 0013, contract 5.0.0, phase 2): a
    trainer job launched by an administrator; its models are registered in `modelo` (inactive)."""

    __tablename__ = "reentrenamiento"
    __table_args__ = (
        *_queue_checks("Reentrenamiento"),
        CheckConstraint('"intentosReentrenamiento" BETWEEN 0 AND 1', name="intentos"),
        CheckConstraint(
            '"veredictosReentrenamiento" >= 1 AND "flujosVeredictoReentrenamiento" >= '
            '"veredictosReentrenamiento" AND ("filasBaseReentrenamiento" IS NULL OR '
            '"filasBaseReentrenamiento" >= 1)',
            name="cantidades",
        ),
        CheckConstraint(
            "\"condicionReentrenamiento\" ~ '^multiclass_n[0-9]{4}_p[0-9]{2}$'",
            name="condicion",
        ),
        CheckConstraint(
            '"estimacionSegundosReentrenamiento" IS NULL'
            ' OR "estimacionSegundosReentrenamiento" > 0',
            name="estimacion",
        ),
        _queue_index("reentrenamiento"),
    )

    id: Mapped[int] = pk("idReentrenamiento")
    user_id: Mapped[int] = mapped_column(
        "idUsuario", ForeignKey("usuario.idUsuario", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[JobState] = mapped_column(
        "estadoReentrenamiento",
        pg_enum(JobState),
        nullable=False,
        server_default=text("'pendiente'"),
    )
    classic_only: Mapped[bool] = mapped_column(
        "soloClasicosReentrenamiento", Boolean, nullable=False, server_default=text("false")
    )
    verdicts: Mapped[int] = mapped_column("veredictosReentrenamiento", Integer, nullable=False)
    verdict_flows: Mapped[int] = mapped_column(
        "flujosVeredictoReentrenamiento", Integer, nullable=False
    )
    base_rows: Mapped[int | None] = mapped_column("filasBaseReentrenamiento", Integer)
    condition: Mapped[str] = mapped_column("condicionReentrenamiento", Text, nullable=False)
    estimate_s: Mapped[float | None] = mapped_column("estimacionSegundosReentrenamiento", Float)
    attempts: Mapped[int] = mapped_column(
        "intentosReentrenamiento", SmallInteger, nullable=False, server_default=text("0")
    )
    error: Mapped[str | None] = mapped_column("errorReentrenamiento", Text)
    created_at: Mapped[datetime] = mapped_column(
        "fechaCreacionReentrenamiento", TS, nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column("fechaInicioReentrenamiento", TS)
    finished_at: Mapped[datetime | None] = mapped_column("fechaFinReentrenamiento", TS)

    user: Mapped[User] = relationship(lazy="joined", innerjoin=True)
    models: Mapped[list[Model]] = relationship(order_by="Model.id")
