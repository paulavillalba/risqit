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
    SIMULATION = "simulacion"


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


class SettingKey(StrEnum):
    BATCH_MAX_MB = "lote_tamano_maximo_mb"
    BATCH_MAX_QSVC_ROWS = "lote_filas_maximas_qsvc"
    DATASET_MAX_MB = "conjunto_tamano_maximo_mb"
    DATASET_MIN_ATTRIBUTES = "conjunto_atributos_minimos"
    DATASET_MAX_CLASSES = "conjunto_clases_maximas"
    DATASET_MIN_ROWS_PER_CLASS = "conjunto_filas_minimas_clase"
    DATASET_MAX_TRAIN_ROWS = "conjunto_filas_maximas_entrenamiento"
    DATASET_MAX_CLASSIFY_ROWS = "conjunto_filas_maximas_clasificacion"
    DATASET_RETENTION_DAYS = "conjunto_retencion_dias"
    TRAINING_MAX_MINUTES = "entrenamiento_tiempo_maximo_min"
    SIMULATION_MAX_RATE = "simulacion_tasa_maxima"


class Permission(StrEnum):
    """Stable permission codes (table `permiso`, seeded by migrations 0001, 0002 and 0003)."""

    VIEW_DASHBOARD = "ver_panel"
    CLASSIFY = "clasificar_flujos"
    VIEW_HISTORY = "ver_historial"
    MANAGE_USERS = "gestionar_usuarios"
    MANAGE_PROFILES = "gestionar_perfiles"
    VIEW_AUDIT = "ver_auditoria"
    EDIT_SETTINGS = "modificar_configuracion"
    VIEW_ALERTS = "ver_alertas"
    MANAGE_ALERTS = "gestionar_alertas"
    RECORD_FEEDBACK = "registrar_retroalimentacion"
    RUN_SIMULATION = "ejecutar_simulacion"
    VIEW_LAB = "ver_laboratorio"
    MANAGE_DATASETS = "gestionar_conjuntos_datos"
    TRAIN_MODELS = "entrenar_modelos"
    VIEW_SYSTEM_STATUS = "ver_estado_sistema"
    VIEW_ALL_DATASETS = "ver_todos_los_conjuntos"


class DatasetPurpose(StrEnum):
    TRAINING = "entrenamiento"
    CLASSIFICATION = "clasificacion"


class DeletionReason(StrEnum):
    RETENTION = "retencion"
    REQUEST = "pedido"


class AlertState(StrEnum):
    NEW = "nueva"
    IN_REVIEW = "en_revision"
    CONFIRMED = "confirmada"
    FALSE_POSITIVE = "falso_positivo"


CLOSED_ALERT_STATES = (AlertState.CONFIRMED, AlertState.FALSE_POSITIVE)


class FeedbackOrigin(StrEnum):
    ALERT = "alerta"
    HISTORY = "historial"


class WorkerType(StrEnum):
    QUANTUM = "cuantico"
    TRAINING = "entrenamiento"


class Severity(StrEnum):
    """API only: computed from the completed classifications, never stored."""

    HIGH = "alta"
    MEDIUM = "media"
    LOW = "baja"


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
    AlertState: "enumEstadoAlerta",
    FeedbackOrigin: "enumOrigenRetroalimentacion",
    WorkerType: "enumTipoTrabajador",
}
