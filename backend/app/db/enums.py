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


class SettingKey(StrEnum):
    BATCH_MAX_MB = "lote_tamano_maximo_mb"
    BATCH_MAX_QSVC_ROWS = "lote_filas_maximas_qsvc"


class Permission(StrEnum):
    """Stable permission codes (table `permiso`, seeded by the initial migration)."""

    VIEW_DASHBOARD = "ver_panel"
    CLASSIFY = "clasificar_flujos"
    VIEW_HISTORY = "ver_historial"
    MANAGE_USERS = "gestionar_usuarios"
    MANAGE_PROFILES = "gestionar_perfiles"
    VIEW_AUDIT = "ver_auditoria"
    EDIT_SETTINGS = "modificar_configuracion"


# PostgreSQL ENUM type name for each Python enum.
PG_ENUM_NAMES: dict[type[StrEnum], str] = {
    Task: "enumTarea",
    ModelType: "enumTipoModelo",
    TrafficClass: "enumClase",
    FlowOrigin: "enumOrigenFlujo",
    JobState: "enumEstadoClasificacion",
    MetricScope: "enumAlcanceMetrica",
    MetricName: "enumMetrica",
    EventType: "enumTipoEvento",
    SettingKey: "enumClaveConfiguracion",
}
