# Operaciones del dominio: funciones principales por entidad

Las clases del modelo (`backend/app/db/models.py`) no tienen métodos propios. El comportamiento está en la capa de servicios (`backend/app/services/`) y en los procesos de fondo (`worker/`, `trainer/`, `registry/`). Esta lista recoge las funciones principales, con el archivo donde están, para describirlas en la tesis. Se armó leyendo el código el 30/11/2026 y se actualizó el 01/12/2026 (migración `0008`: sin alertas ni retroalimentación).

| Entidad | Función (archivo) | Qué hace |
|---|---|---|
| **Usuario**, **Sesion** | `authenticate` (`services/auth.py`) | Valida usuario y contraseña (Argon2id); maneja el contador de fallos y el bloqueo; crea la sesión y devuelve el token. Siempre audita. |
| | `resolve_session` (`services/auth.py`) | Devuelve la sesión válida (no revocada ni vencida por inactividad) de un usuario activo y renueva su última actividad. |
| | `revoke_user_sessions` (`services/auth.py`) | Revoca las sesiones de un usuario (al desactivarlo o al cambiar la contraseña), salvo la actual si se indica. |
| | `request_recovery`, `reset_password` (`services/recovery.py`) | Recuperación de contraseña por correo: emite el enlace y el código, y después los valida y fija la contraseña nueva. |
| | `create_user`, `update_user`, `unlock_user` (`api/users.py`) | Alta, modificación y desbloqueo de usuarios. Están en el manejador de la API, no en `services/`. |
| **Perfil**, **Permiso**, **PerfilPermiso** | `permissions_of` (`services/auth.py`) | Códigos de permiso de un perfil (ninguno si el perfil está inactivo). |
| | `create_profile`, `update_profile` (`api/profiles.py`) | Alta y modificación de perfiles y de sus permisos (filas de `perfilPermiso`). |
| | `ensure_managers_remain` (`services/guard.py`) | Salvaguarda: falla si no queda ningún usuario activo con «gestionar perfiles». |
| **RegistroEvento** | `record` (`services/audit.py`) | Agrega un evento de auditoría a la transacción en curso. |
| **Modelo**, **MetricaModelo** | `scan` (`registry/scan.py`) | Recorre `./artifacts`, verifica los manifiestos y el SHA-256 y registra cada modelo con sus métricas; registra «solo con resultados» los del experimento de referencia sin artefacto (`results/referencia/`) y verifica su artefacto cuando aparece. |
| | `load_verified`, `load_active` (`services/models.py`) | Verifican el SHA-256 antes de `joblib.load` y cargan en memoria los modelos activos. |
| | `set_active` (`services/models.py`) | Cambia el modelo activo de un algoritmo y tarea (en una transacción, y recién después la memoria). |
| **Solicitud**, **Clasificacion** | `classify_test_flow`, `classify_rows` (`services/classification.py`) | Crean la solicitud (flujo de prueba, manual o lote), clasifican al momento con RF y XGBoost y encolan el QSVC. |
| | `claim`, `complete`, `fail`, `recover` (`worker/queue.py`) | Cola cuántica: toman la clasificación pendiente más antigua (`FOR UPDATE SKIP LOCKED`), guardan el resultado, reintentan hasta 3 veces y recuperan las que quedaron en proceso. |
| **ConjuntoDatos**, **ClaseConjunto** | `analyze`, `confirm` (`services/datasets.py`) | Analizan el CSV subido (gobierno de datos, seudonimización, límites) y guardan la ficha y las clases. |
| | `delete`, `purge_expired` (`services/datasets.py`) | Borran los archivos del conjunto y lo derivado de él, a pedido o por vencimiento (purga diaria). |
| **Entrenamiento**, **ModeloEntrenado** | `create_training`, `_check_quota` (`api/lab.py`) | Encolan un entrenamiento si el usuario no superó el cupo `entrenamientos_maximos_usuario`; si lo superó, lo rechazan y lo auditan. |
| | `training_results` (`api/lab.py`) | Resultados de un entrenamiento para el Panel: CV de los manifiestos y la última clasificación etiquetada. |
| | `process_training` (`trainer/__main__.py`), `train` (`lab/training.py`) | Toman un entrenamiento de la cola y entrenan los 4 modelos de usuario (RF, XGBoost, QSVC y SVM clásico). |
| **ClasificacionConjunto** | `process_classification` (`trainer/__main__.py`), `classify` (`lab/training.py`) | Clasifican un conjunto completo con los 4 modelos de un entrenamiento y guardan el resultado. |
| | `claim`, `fail`, `recover` (`services/queues.py`) | Cola genérica del laboratorio (entrenamientos y clasificaciones de conjuntos). |
| **Trabajador** | `heartbeat` (`services/queues.py`) | Inserta o actualiza el latido del proceso; la página de estado lo considera vivo si lo vio en los últimos 30 s. |
| **Configuracion** | `limits` (`services/datasets.py`) | Lee los límites configurables del laboratorio. La edición es `PUT /api/config/settings` (`api/config.py`, permiso `modificar_configuracion`). |
