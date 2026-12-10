"""Closed value sets, mirrored by PostgreSQL ENUM types (docs/db-schema.md, section 2).

Python names are English; the stored values (and the PostgreSQL type names) are the Spanish
ones fixed by the approved schema.
"""

from enum import StrEnum


class Task(StrEnum):
    BINARY = "binaria"
    MULTICLASS = "multiclase"


class ModelType(StrEnum):
    RF = "rf"
    XGB = "xgb"
    QSVC = "qsvc"
    SVM = "svm"


class TrafficClass(StrEnum):
    BENIGN = "Benigno"
    ATTACK = "Ataque"
    DOS = "DoS"
    DDOS = "DDoS"
    PORTSCAN = "PortScan"
    BRUTE_FORCE = "FuerzaBruta"
    WEB = "Web"
    BOTNET = "Botnet"


class FlowOrigin(StrEnum):
    TEST = "prueba"
    MANUAL = "manual"
    BATCH = "lote"
    # Legacy (the test-set replay removed by migration 0008, 01/12): kept so the requests it
    # created stay readable; the application never creates new ones.
    SIMULATION = "simulacion"
    # Contract 5.0.0 (migration 0012): a flow of the simulated stream (the IDS sensor), drawn
    # from the cleaned pool without the common test set nor any training subsample.
    SENSOR = "sensor"


class JobState(StrEnum):
    PENDING = "pendiente"
    RUNNING = "en_proceso"
    DONE = "completado"
    FAILED = "fallido"


class MetricScope(StrEnum):
    CV = "validacion_cruzada"
    TEST = "prueba"
    TEST_REPETITIONS = "prueba_repeticiones"


class MetricName(StrEnum):
    ACCURACY = "accuracy"
    PRECISION_MACRO = "precision_macro"
    RECALL_MACRO = "recall_macro"
    F1_MACRO = "f1_macro"
    PRECISION_MICRO = "precision_micro"
    RECALL_MICRO = "recall_micro"
    F1_MICRO = "f1_micro"
    PRECISION = "precision"
    RECALL = "recall"
    F1 = "f1"
    SUPPORT = "soporte"
    CV_SEARCH_S = "tiempo_busqueda_cv_s"
    CV_KERNEL_S = "tiempo_kernel_cv_s"
    TRAIN_S = "tiempo_entrenamiento_s"
    TRAIN_KERNEL_S = "tiempo_kernel_entrenamiento_s"
    INFERENCE_MS = "tiempo_inferencia_ms"


PER_CLASS_METRICS = (MetricName.PRECISION, MetricName.RECALL, MetricName.F1, MetricName.SUPPORT)


class EventType(StrEnum):
    LOGIN = "inicio_sesion"
    LOGIN_FAILED = "inicio_sesion_fallido"
    USER_LOCKED = "bloqueo_usuario"
    LOGOUT = "cierre_sesion"
    PASSWORD_CHANGED = "cambio_contrasena"
    USER_CREATED = "alta_usuario"
    USER_UPDATED = "modificacion_usuario"
    USER_DEACTIVATED = "desactivacion_usuario"
    PROFILE_CREATED = "alta_perfil"
    PROFILE_UPDATED = "modificacion_perfil"
    PROFILE_DEACTIVATED = "desactivacion_perfil"
    PROFILE_PERMISSIONS_CHANGED = "cambio_permisos_perfil"
    MODEL_REGISTERED = "registro_modelo"
    ARTIFACT_REJECTED = "rechazo_artefacto"
    ACTIVE_MODEL_CHANGED = "cambio_modelo_activo"
    SETTING_CHANGED = "cambio_configuracion"
    BATCH_CLASSIFIED = "clasificacion_lote"
    ACCESS_DENIED = "acceso_denegado"
    DATASET_UPLOADED = "carga_conjunto"
    DATASET_DELETED = "eliminacion_conjunto"
    TRAINING_CREATED = "alta_entrenamiento"
    TRAINING_FINISHED = "fin_entrenamiento"
    DATASET_CLASSIFICATION_CREATED = "alta_clasificacion_conjunto"
    # Alerts, verdicts and the simulated stream (written again from contract 5.0.0, migration
    # 0012; `retroalimentacion` is the analyst's verdict).
    ALERT_STATE_CHANGED = "cambio_estado_alerta"
    ALERT_ASSIGNED = "asignacion_alerta"
    ALERT_COMMENTED = "comentario_alerta"
    FEEDBACK = "retroalimentacion"
    SIMULATION_STARTED = "inicio_simulacion"
    SIMULATION_STOPPED = "fin_simulacion"
    EXPORT = "exportacion"
    # Contract 2.4.0 (migration 0005): password recovery by email and outgoing mail.
    RECOVERY_REQUESTED = "solicitud_recuperacion"
    PASSWORD_RESET = "restablecimiento_contrasena"
    MAIL_SENT = "envio_correo"
    MAIL_FAILED = "fallo_envio_correo"
    # Contract 2.5.0 (migration 0006): forced password change on first login.
    FORCED_PASSWORD_CHANGE = "cambio_contrasena_obligatorio"
    # Contract 2.6.0 (migration 0007): an administrator unlocks a locked account.
    USER_UNLOCKED = "desbloqueo_usuario"
    # Contract 3.0.0 (migration 0008): a training rejected by the per-user quota.
    TRAINING_REJECTED = "rechazo_entrenamiento"
    # Contract 3.1.0 (migration 0009): self-registration, its approval or rejection, and the
    # renaming of a training by its owner.
    REGISTRATION_REQUESTED = "solicitud_registro"
    REGISTRATION_APPROVED = "aprobacion_registro"
    REGISTRATION_REJECTED = "rechazo_registro"
    TRAINING_UPDATED = "modificacion_entrenamiento"
    # Contract 3.2.0 (migration 0010): "Continuar con Google" (OpenID Connect).
    GOOGLE_LOGIN = "inicio_sesion_google"
    GOOGLE_LINKED = "vinculacion_google"
    # Phase 2 (migration 0014): a run of the alert retention that changed something.
    ALERT_RETENTION = "retencion_alertas"


class SettingKey(StrEnum):
    BATCH_MAX_MB = "lote_tamano_maximo_mb"
    BATCH_MAX_QSVC_ROWS = "lote_filas_maximas_qsvc"
    TRAINING_MAX_MINUTES = "entrenamiento_tiempo_maximo_min"
    # Contract 5.0.0 (migration 0012): the IDS.
    SIMULATION_MAX_RATE = "simulacion_tasa_maxima"
    ALERT_GROUPING_MINUTES = "alerta_ventana_agrupacion_min"
    NOTIFY_MIN_SEVERITY = "notificacion_severidad_minima"
    NOTIFY_WINDOW_MINUTES = "notificacion_ventana_min"
    NOTIFY_MAX_PER_HOUR = "notificacion_correos_maximos_hora"
    # Phase 2 (migration 0014): retention of closed alerts.
    ALERT_RETENTION_DAYS = "alerta_retencion_dias"
    ALERT_RETENTION_ACTION = "alerta_retencion_accion"


class Severity(StrEnum):
    """Contract 5.0.0: alert severity (most severe first)."""

    CRITICAL = "critica"
    HIGH = "alta"
    MEDIUM = "media"
    LOW = "baja"


SEVERITY_RANK = {Severity.CRITICAL: 4, Severity.HIGH: 3, Severity.MEDIUM: 2, Severity.LOW: 1}


class AlertState(StrEnum):
    """Contract 5.0.0: Nueva -> En revisión -> Confirmada / Falso positivo -> Cerrada."""

    NEW = "nueva"
    IN_REVIEW = "en_revision"
    CONFIRMED = "confirmada"
    FALSE_POSITIVE = "falso_positivo"
    CLOSED = "cerrada"


OPEN_ALERT_STATES = (AlertState.NEW, AlertState.IN_REVIEW)


class Permission(StrEnum):
    """Stable permission codes (table `permiso`; catalog of migration 0012, the IDS)."""

    VIEW_DASHBOARD = "ver_panel"
    CLASSIFY = "clasificar_flujos"
    VIEW_HISTORY = "ver_historial"
    MANAGE_USERS = "gestionar_usuarios"
    MANAGE_PROFILES = "gestionar_perfiles"
    VIEW_AUDIT = "ver_auditoria"
    EDIT_SETTINGS = "modificar_configuracion"
    VIEW_SYSTEM_STATUS = "ver_estado_sistema"
    VIEW_ALERTS = "ver_alertas"
    MANAGE_ALERTS = "gestionar_alertas"
    CONTROL_SIMULATION = "controlar_simulacion"


class DatasetPurpose(StrEnum):
    TRAINING = "entrenamiento"
    CLASSIFICATION = "clasificacion"


class DeletionReason(StrEnum):
    RETENTION = "retencion"
    REQUEST = "pedido"


class UserState(StrEnum):
    """Contract 3.1.0 (migration 0009): where an account stands in the registration flow.

    `activoUsuario` is still the administrator's on/off switch; only an `activo` account can be
    switched on (a CHECK constraint), so pending and rejected accounts never log in."""

    PENDING = "pendiente"
    ACTIVE = "activo"
    REJECTED = "rechazado"


class WorkerType(StrEnum):
    QUANTUM = "cuantico"
    TRAINING = "entrenamiento"


# PostgreSQL ENUM type name for each Python enum.
PG_ENUM_NAMES: dict[type[StrEnum], str] = {
    Task: "enumTarea",
    ModelType: "enumTipoModelo",
    TrafficClass: "enumClase",
    FlowOrigin: "enumOrigenFlujo",
    JobState: "enumEstadoTrabajo",
    MetricScope: "enumAlcanceMetrica",
    MetricName: "enumMetrica",
    EventType: "enumTipoEvento",
    SettingKey: "enumClaveConfiguracion",
    DatasetPurpose: "enumPropositoConjunto",
    DeletionReason: "enumMotivoEliminacion",
    WorkerType: "enumTipoTrabajador",
    UserState: "enumEstadoUsuario",
    Severity: "enumSeveridad",
    AlertState: "enumEstadoAlerta",
}
