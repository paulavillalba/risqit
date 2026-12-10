# Esquema de la base de datos (incrementos 4–6 y ampliación 6B)

**Estado actual (10/12/2026):** contrato **5.0.0**, migración `0015` (sección 29): **17 tablas, 147 columnas**. Las secciones 26 a 29 describen el sistema de detección de intrusiones y la fase 2; las tablas del laboratorio (sección 11.1 a 11.5) se eliminaron en `0015`.

**Fecha:** 23/11/2026, actualizado el 02/12/2026 · **Estado anterior:** contrato **3.2.0** (sección 24, migración `0010`: «Continuar con Google» y recorrido guiado; siguen siendo **17 tablas**). Contrato 3.1.0: sección 23, migración `0009` (autorregistro con aprobación y nombre editable de los entrenamientos). Contrato 3.0.0: sección 22, migración `0008` (replanteo como plataforma de experimentación; se eliminaron `alerta`, `comentarioAlerta` y `retroalimentacion`). Contratos anteriores: secciones 17 a 21, migraciones `0003` a `0007`. Partes 1–7 **aprobadas el 23/11/2026** e implementadas (incrementos 4–6). **La parte II (ampliación 6B) fue aprobada el 23/11** con las respuestas de la sección 16; se implementa en el incremento 6B. Partes 1–7: aprobadas con tres cambios (tabla `flujo` → `solicitud`, columnas de fecha con prefijo `fecha`, sección de excepciones a la 1FN) y las respuestas de la sección 7. Se implementa en el incremento 4.

PostgreSQL 16 · SQLAlchemy 2 · Alembic. Reemplaza la lista de 10 tablas de la especificación (`usuarios`, `sesiones`, `auditoria`, `versiones_modelo`, `modelo_activo`, `metricas`, `predicciones_prueba`, `lotes`, `clasificaciones`, `resultados_clasificacion`) por **11 tablas**: las del punto de partida del 23/11, sin agregar ninguna. Dónde quedó cada tabla vieja: sección 6.

---

## 1. Convenciones

| Regla | Aplicación |
|---|---|
| Tablas | Singular, camelCase, en español: `usuario`, `perfilPermiso`, `registroEvento`. |
| Clave primaria | `id` + nombre de la tabla, `bigint GENERATED ALWAYS AS IDENTITY`: `idUsuario`, `idPerfilPermiso`. |
| Claves foráneas | Mismo nombre que la PK a la que apuntan: `usuario.idPerfil` → `perfil.idPerfil`. |
| Demás columnas | Terminan con el nombre de la tabla: `nombreUsuario`, `codigoPermiso`, `estadoClasificacion`. Las FK son la única excepción. |
| Conjuntos cerrados | Tipos `ENUM` de PostgreSQL, con prefijo `enum` para no confundir el tipo con la columna: `enumEstadoClasificacion`. Perfiles y permisos son **tablas**, porque se administran. |
| Fechas | `timestamptz` (UTC). El nombre empieza con `fecha` y sigue terminando con el nombre de la tabla: `fechaAltaUsuario`, `fechaInicioSesion`, `fechaFinClasificacion`. |
| Nombres de restricciones e índices | Deterministas, por `MetaData(naming_convention=…)`: `pk_<tabla>`, `fk_<tabla>_<columna>`, `uq_<tabla>_<columnas>`, `ck_<tabla>_<regla>`, `ix_<tabla>_<columnas>`. PostgreSQL corta en 63 caracteres: las pocas restricciones compuestas que se pasarían (p. ej., la única de `metricaModelo`) llevan un nombre corto explícito (`uq_metricaModelo_clave`), y la prueba de la convención controla que ninguno quede truncado. |

### 1.1 Comillas y SQLAlchemy

PostgreSQL pasa a minúsculas todo identificador sin comillas, así que `idUsuario` tiene que ir siempre como `"idUsuario"`. Cómo se resuelve:

- **SQLAlchemy pone las comillas solo:** su `IdentifierPreparer` cita todo nombre que tenga mayúsculas. Basta con declarar el nombre exacto una sola vez y no escribir nunca SQL a mano con esos nombres.
- **Idioma del código (regla 5 de `CLAUDE.md`):** clases y atributos de Python en inglés; el nombre en español va explícito en cada `mapped_column`:
  ```python
  class User(Base):
      __tablename__ = "usuario"
      id: Mapped[int] = mapped_column("idUsuario", BigInteger, Identity(always=True), primary_key=True)
      username: Mapped[str] = mapped_column("nombreUsuario", Text, nullable=False)
      profile_id: Mapped[int] = mapped_column("idPerfil", ForeignKey("perfil.idPerfil", ondelete="RESTRICT"))
  ```
- **Enums:** `sqlalchemy.Enum(PythonEnum, name="enumEstadoClasificacion", values_callable=lambda e: [m.value for m in e], create_type=False)`; la migración los crea con `postgresql.ENUM(...).create(...)`, así que el `downgrade` también los borra.
- **Consulta del trabajador:** se arma con el lenguaje de expresiones de SQLAlchemy (`update(...).where(... == select(...).with_for_update(skip_locked=True).scalar_subquery()).returning(...)`), no con `text()`. Las únicas sentencias SQL a mano son las funciones de los disparadores (sección 4), escritas en la migración con todas las comillas puestas.
- **Prueba de la convención (incremento 4):** refleja la base después de `alembic upgrade head` y falla si alguna tabla o columna no cumple las reglas de arriba (excepto `alembic_version`).

---

## 2. Tipos enumerados

| Tipo | Valores | Uso |
|---|---|---|
| `enumTarea` | `binaria`, `multiclase` | `modelo`, `solicitud`. El registro traduce `binary`/`multiclass` de los manifiestos. |
| `enumTipoModelo` | `rf`, `xgb`, `qsvc`, `svm` | `modelo`. Son los mismos códigos del campo `algorithm` de los manifiestos; los rótulos ("QSVC (simulado)", "SVM clásico (control)") salen de `display_name`. |
| `enumClase` | `Benigno`, `Ataque`, `DoS`, `DDoS`, `PortScan`, `FuerzaBruta`, `Web`, `Botnet` | Clase real y clase predicha. Incluye las 6 familias de ataque y las 2 clases binarias, escritas igual que en `schema.json` y los artefactos (sin traducción). Es la "familia de ataque" pedida; va en un solo tipo porque la misma columna guarda la clase de las dos tareas. Infiltración y Heartbleed quedan afuera: ninguna tarea las usa. |
| `enumOrigenFlujo` | `prueba`, `manual`, `lote` | `solicitud`. |
| `enumEstadoClasificacion` | `pendiente`, `en_proceso`, `completado`, `fallido` | `clasificacion` (estado de la cola). |
| `enumAlcanceMetrica` | `validacion_cruzada`, `prueba`, `prueba_repeticiones` | `metricaModelo`: media ± desvío entre pliegues de la CV (r = 0), valor único en la prueba (r = 0), media ± desvío entre las 5 repeticiones en la prueba. |
| `enumMetrica` | `accuracy`, `precision_macro`, `recall_macro`, `f1_macro`, `precision_micro`, `recall_micro`, `f1_micro`, `precision`, `recall`, `f1`, `soporte`, `tiempo_busqueda_cv_s`, `tiempo_kernel_cv_s`, `tiempo_entrenamiento_s`, `tiempo_kernel_entrenamiento_s`, `tiempo_inferencia_ms` | `metricaModelo`. Las cuatro primeras sin `_macro`/`_micro` son por clase. |
| `enumTipoEvento` | `inicio_sesion`, `inicio_sesion_fallido`, `bloqueo_usuario`, `cierre_sesion`, `cambio_contrasena`, `alta_usuario`, `modificacion_usuario`, `desactivacion_usuario`, `alta_perfil`, `modificacion_perfil`, `desactivacion_perfil`, `cambio_permisos_perfil`, `registro_modelo`, `rechazo_artefacto`, `cambio_modelo_activo`, `cambio_configuracion`, `clasificacion_lote`, `acceso_denegado` | `registroEvento`. |
| `enumClaveConfiguracion` | `lote_tamano_maximo_mb`, `lote_filas_maximas_qsvc` | `configuracion`. Las claves son un conjunto cerrado que define el código; agregar una es una migración (que también la siembra). |

Agregar un valor a un enum es `ALTER TYPE … ADD VALUE` en una migración nueva; quitarlo no se puede sin recrear el tipo. Por eso los perfiles y los permisos no son enums.

---

## 3. Tablas

Notación: **PK** clave primaria · **FK** clave foránea · **NN** `NOT NULL` · **UQ** único. Las PK son `bigint GENERATED ALWAYS AS IDENTITY`.

### 3.1 `perfil`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idPerfil` | bigint | ✓ | **PK** |
| `nombrePerfil` | text | ✓ | `ck`: 1–50 caracteres sin espacios en los extremos; **UQ** sobre `lower("nombrePerfil")` |
| `descripcionPerfil` | text |  | ≤ 200 caracteres |
| `activoPerfil` | boolean | ✓ | `true` |
| `fechaCreacionPerfil` | timestamptz | ✓ | `now()` |

- Índices: el único de `lower("nombrePerfil")`.
- **No se borran:** se desactivan (`usuario.idPerfil` es `RESTRICT`). Un perfil desactivado no da ningún permiso: sus usuarios pueden iniciar sesión pero el servicio responde 403 en todo salvo `/api/auth/*`.
- Siembra (migración): **Administrador** (los 7 permisos), **Analista** (`ver_panel`, `clasificar_flujos`, `ver_historial`), **Auditor** (`ver_panel`, `ver_historial`, `ver_auditoria`). Son editables como cualquier otro, con la salvaguarda de la sección 4.
- **3FN:** todos los atributos dependen solo de `idPerfil`; `nombrePerfil` es clave candidata y no determina nada más.

### 3.2 `permiso`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idPermiso` | bigint | ✓ | **PK** |
| `codigoPermiso` | text | ✓ | **UQ**; `ck`: `^[a-z_]+$` |
| `nombrePermiso` | text | ✓ | **UQ** (rótulo en la interfaz) |
| `descripcionPermiso` | text | ✓ | |

- **Catálogo fijo:** solo lo escribe la migración; ninguna ruta lo modifica. El servicio usa `codigoPermiso`, nunca `idPermiso`, así que el código es el contrato estable.

| `codigoPermiso` | `nombrePermiso` | Rutas (resumen) |
|---|---|---|
| `ver_panel` | Ver panel | `GET /api/metrics/*`, `GET /api/models` |
| `clasificar_flujos` | Clasificar flujos | `GET /api/test-flows`, `POST /api/classify/*`, `GET /api/classifications/{id}` |
| `ver_historial` | Ver historial | `GET /api/history` |
| `gestionar_usuarios` | Gestionar usuarios | `GET/POST/PATCH /api/users` |
| `gestionar_perfiles` | Gestionar perfiles | `GET/POST/PATCH /api/profiles`, `GET /api/permissions` |
| `ver_auditoria` | Ver auditoría | `GET /api/audit` |
| `modificar_configuracion` | Modificar configuración | `PUT /api/config/active`, `POST /api/models/scan`, `PUT /api/config/settings` |

  `/api/auth/*` (incluido el cambio de la propia contraseña) y `/api/health` solo exigen sesión válida o nada, respectivamente. Las rutas de perfiles y de configuración general son nuevas respecto de la especificación; entran al contrato del incremento 5.
- **3FN:** dos claves candidatas (`codigoPermiso`, `nombrePermiso`); la descripción depende de cualquiera de ellas.

### 3.3 `perfilPermiso`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idPerfilPermiso` | bigint | ✓ | **PK** |
| `idPerfil` | bigint | ✓ | **FK** → `perfil` `ON DELETE CASCADE` |
| `idPermiso` | bigint | ✓ | **FK** → `permiso` `ON DELETE RESTRICT` |

- **UQ** (`idPerfil`, `idPermiso`) — también sirve de índice para "permisos de un perfil".
- Índice `ix_perfilPermiso_idPermiso` (para "qué perfiles tienen `gestionar_perfiles`", sección 4).
- `CASCADE` en `idPerfil` porque la fila no significa nada sin su perfil (y los perfiles no se borran, así que en la práctica no dispara); `RESTRICT` en `idPermiso` porque el catálogo es fijo.
- La PK sustituta cumple la convención; la clave natural es el par único.
- **3FN:** no tiene atributos no clave.

### 3.4 `usuario`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idUsuario` | bigint | ✓ | **PK** |
| `idPerfil` | bigint | ✓ | **FK** → `perfil` `ON DELETE RESTRICT` |
| `nombreUsuario` | text | ✓ | `ck`: `^[a-z0-9._-]{3,50}$` (se guarda en minúsculas); **UQ** |
| `nombresUsuario` | text |  | Nombre(s) (contrato 4.0.0, migración `0011`; reemplaza a `nombreCompletoUsuario`); `ck`: 1–100 caracteres, sin espacios en los extremos. Obligatorio en toda cuenta nueva; NULL solo en cuentas migradas a las que les falta (sección 25) |
| `apellidosUsuario` | text |  | Apellido(s) (contrato 4.0.0, migración `0011`); mismas reglas que `nombresUsuario` |
| `hashContrasenaUsuario` | text | ✓ | Cadena PHC de Argon2id (incluye sal y parámetros) |
| `activoUsuario` | boolean | ✓ | `true` |
| `intentosFallidosUsuario` | smallint | ✓ | `0`; `ck`: ≥ 0 |
| `fechaFinBloqueoUsuario` | timestamptz |  | `NULL` = sin bloqueo |
| `fechaAltaUsuario` | timestamptz | ✓ | `now()` |
| `correoUsuario` | text |  | Opcional (contrato 2.4.0, `0005`); guardado en minúsculas; **UQ**; `ck`: 3–254 caracteres, forma `nombre@dominio.ext` |
| `hashTokenRecuperacionUsuario` | char(64) |  | SHA-256 del enlace de recuperación; **UQ**; `ck`: hex de 64 |
| `hashCodigoRecuperacionUsuario` | char(64) |  | HMAC-SHA256 del código de 6 dígitos (clave `SESSION_SECRET`) |
| `fechaVencimientoRecuperacionUsuario` | timestamptz |  | Vencimiento (emisión + 30 min) |
| `intentosRecuperacionUsuario` | smallint | ✓ | `0`; `ck`: 0–5 |

- Índice `ix_usuario_idPerfil`.
- **Un perfil por usuario.** Contador de fallos y bloqueo como columnas (no hay tabla de intentos): el 5.º fallo consecutivo pone `fechaFinBloqueoUsuario = now() + 15 min` y el contador en 0; un inicio correcto lo vuelve a 0.
- **No se borran:** se desactivan (las FK de `sesion`, `solicitud` y `registroEvento` lo impiden igual). Desactivar revoca sus sesiones en la misma transacción.
- **3FN:** todo depende de `idUsuario`; `nombreUsuario` es clave candidata. Los permisos no se copian acá: se obtienen por `idPerfil`.

### 3.5 `sesion`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idSesion` | bigint | ✓ | **PK** |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `ON DELETE CASCADE` |
| `hashTokenSesion` | char(64) | ✓ | **UQ**; `ck`: `^[0-9a-f]{64}$` — SHA-256 del token aleatorio de 32 bytes. El token viaja solo en la cookie firmada. |
| `fechaInicioSesion` | timestamptz | ✓ | `now()` |
| `fechaUltimaActividadSesion` | timestamptz | ✓ | `now()`; `ck`: ≥ `fechaInicioSesion` |
| `fechaRevocacionSesion` | timestamptz |  | `NULL` = vigente (salvo inactividad) |

- Índice parcial `ix_sesion_idUsuario_vigente` sobre (`idUsuario`) `WHERE "fechaRevocacionSesion" IS NULL` (revocar todas al desactivar un usuario o cambiar la contraseña).
- **El vencimiento no se guarda:** es `fechaUltimaActividadSesion + 30 min`, se calcula en cada pedido. Guardarlo sería un dato derivado.
- SHA-256 y no Argon2 para el token: tiene 256 bits de entropía (no se puede adivinar por fuerza bruta) y hay que buscarlo por igualdad en cada pedido.
- **3FN:** todo depende de `idSesion`; `hashTokenSesion` es clave candidata.

### 3.6 `modelo`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idModelo` | bigint | ✓ | **PK** |
| `versionModelo` | text | ✓ | **UQ** — el `version_id` del artefacto (p. ej., `qsvc-binary_n0250_p05-8015d1e7`) |
| `tipoModelo` | enumTipoModelo | ✓ | |
| `tareaModelo` | enumTarea | ✓ | |
| `tamanoModelo` | integer | ✓ | `ck`: > 0 |
| `proporcionAtaqueModelo` | numeric(3,2) | ✓ | `ck`: > 0 y < 1 |
| `rutaModelo` | text | ✓ | **UQ** — carpeta relativa a `/artifacts` |
| `hashModelo` | char(64) | ✓ | `ck`: `^[0-9a-f]{64}$` — SHA-256 de `model.joblib` |
| `hashPrediccionesModelo` | char(64) | ✓ | mismo `ck` — SHA-256 de `test_predictions.parquet` |
| `manifiestoModelo` | jsonb | ✓ | `ck`: `jsonb_typeof = 'object'` — manifiesto completo |
| `activoModelo` | boolean | ✓ | `false` |
| `artefactoVerificadoModelo` | boolean | ✓ | `true` — `false` si el modelo se registró solo con los resultados versionados del experimento de referencia, sin su artefacto (**migración `0008`**, sección 22) |
| `fechaRegistroModelo` | timestamptz | ✓ | `now()` |

- **Índice único parcial** `uq_modelo_activo` sobre (`tipoModelo`, `tareaModelo`) `WHERE "activoModelo"`: a lo sumo un modelo activo por algoritmo y tarea. Reemplaza a la tabla `modelo_activo` sin perder la integridad referencial (el "activo" es una fila real de `modelo`). El cambio es una transacción: primero se apaga el anterior, después se prende el nuevo, después se cambia la memoria (si la transacción falla, la memoria no se toca).
- Índice `ix_modelo_condicion` (`tareaModelo`, `tamanoModelo`, `proporcionAtaqueModelo`) para los filtros del tablero.
- `hashModelo` es la **referencia de confianza** desde el registro: cada carga posterior del joblib (API o trabajador) verifica contra este valor, no contra el manifiesto, antes de `joblib.load`. Un artefacto cuya huella no coincide con su manifiesto en el escaneo no se registra: queda un evento `rechazo_artefacto`.
- **No se borran** (los `clasificacion` los referencian).
- **3FN, con una desnormalización deliberada** (y `manifiestoModelo` como excepción a la 1FN, sección 3.12): `tipoModelo`, `tareaModelo`, `tamanoModelo` y `proporcionAtaqueModelo` también están dentro de `manifiestoModelo`. Se extraen para tener restricciones (el índice único parcial), índices y filtros sin abrir el JSON. No hay anomalía de actualización posible: el manifiesto es inmutable una vez registrado y las columnas se escriben una sola vez, en la misma inserción. La condición (`binary_n0250_p05`) **no** se guarda: se deriva de tarea + tamaño + proporción.
- Matriz de confusión, curva PR, recall por familia, importancia por permutación, hiperparámetros, convergencia, flags y versiones de bibliotecas quedan en `manifiestoModelo`: se muestran enteros y no se filtran por ellos.

### 3.7 `metricaModelo`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idMetricaModelo` | bigint | ✓ | **PK** |
| `idModelo` | bigint | ✓ | **FK** → `modelo` `ON DELETE CASCADE` |
| `alcanceMetricaModelo` | enumAlcanceMetrica | ✓ | |
| `nombreMetricaModelo` | enumMetrica | ✓ | |
| `claseMetricaModelo` | enumClase |  | `NULL` = métrica global; con valor = métrica por clase |
| `valorMetricaModelo` | double precision | ✓ | Valor único o media |
| `desvioMetricaModelo` | double precision |  | Desvío estándar (pliegues o repeticiones); `NULL` en `prueba`; `ck`: ≥ 0 |
| `cantidadMetricaModelo` | smallint |  | Pliegues o repeticiones promediados; `ck`: > 0 |

- **UQ** `uq_metricaModelo_clave` (`idModelo`, `alcanceMetricaModelo`, `nombreMetricaModelo`, `claseMetricaModelo`) `NULLS NOT DISTINCT` (PostgreSQL ≥ 15), que también es el índice de lectura del tablero.
- `ck`: las métricas por clase (`precision`, `recall`, `f1`, `soporte`) llevan clase y las demás no.
- Una fila por valor: tabla angosta, así una métrica nueva es un valor de enum y no una columna. Volumen: ≈ 112 modelos × ~60 filas ≈ 7 mil filas.
- **De dónde sale:** `validacion_cruzada` y `prueba` del manifiesto (r = 0, el modelo que la aplicación usa); `prueba_repeticiones` de `results/resumen_grilla_f1.csv` y `results/resumen_grilla_tiempos.csv` (media ± desvío entre las 5 repeticiones, las cifras de la tesis). `./results` se monta de solo lectura en `api` (decisión 4 de la sección 7: aprobado).
- **3FN, con una desnormalización deliberada:** las filas `validacion_cruzada` y `prueba` repiten valores que ya están en `manifiestoModelo`. Es una copia derivada, escrita una sola vez en el escaneo (en la misma transacción que el `modelo`), para que el tablero filtre, ordene y arme las curvas con SQL. Dentro de la tabla no hay dependencias transitivas: valor, desvío y cantidad dependen de la clave completa.

### 3.8 `solicitud`

Una **solicitud de clasificación**: cada pedido crea una fila (el mismo flujo de prueba clasificado dos veces genera dos filas), por eso la tabla guarda solicitudes y no flujos. Es la cabecera del pedido: quién, cuándo, qué tarea y qué flujo (de la prueba, manual o de un lote; `enumOrigenFlujo` conserva su nombre porque describe de dónde vino el flujo).

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idSolicitud` | bigint | ✓ | **PK** |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `ON DELETE RESTRICT` |
| `origenSolicitud` | enumOrigenFlujo | ✓ | |
| `tareaSolicitud` | enumTarea | ✓ | |
| `fechaSolicitud` | timestamptz | ✓ | `now()` |
| `codigoPruebaSolicitud` | bigint |  | `flow_id` del conjunto de prueba común (solo `prueba`) |
| `etiquetaRealSolicitud` | enumClase |  | Clase real del flujo de prueba en esa tarea (solo `prueba`) |
| `atributosSolicitud` | jsonb |  | Los 68 atributos (solo `manual` y `lote`); `ck`: `jsonb_typeof = 'object'` |
| `loteSolicitud` | uuid |  | Agrupa las filas de un mismo archivo (solo `lote`) |

- `ck` por origen: `prueba` ⇒ `codigoPruebaSolicitud` y `etiquetaRealSolicitud` con valor, `atributosSolicitud` y `loteSolicitud` nulos; `manual` ⇒ `atributosSolicitud` con valor, los otros tres nulos; `lote` ⇒ `atributosSolicitud` y `loteSolicitud` con valor, los otros dos nulos.
- `ck` de coherencia: en `binaria`, `etiquetaRealSolicitud` ∈ {`Benigno`, `Ataque`}; en `multiclase`, ≠ `Ataque`.
- Índices del historial: `ix_solicitud_fechaSolicitud` (`fechaSolicitud` DESC) para el período; `ix_solicitud_origen_fecha` (`origenSolicitud`, `fechaSolicitud` DESC) para origen + período; `ix_solicitud_idUsuario`; parcial `ix_solicitud_loteSolicitud` `WHERE "loteSolicitud" IS NOT NULL`.
- **Atributos como `jsonb`, no como 68 columnas** (excepción a la 1FN, sección 3.12):
  1. El esquema de atributos ya tiene dueño: `data/processed/schema.json` (nombres, orden y tipos), que el validador usa antes de insertar. 68 columnas lo duplicarían en la migración y cualquier cambio del preprocesamiento obligaría a migrar.
  2. Nunca se filtra ni se agrega por un atributo; se guarda para mostrar lo que se clasificó y para que el trabajador lo lea.
  3. Los flujos de prueba no guardan atributos (la aplicación no tiene las características de la prueba: no se monta `data/`), así que 68 columnas quedarían nulas en todas esas filas.
  4. `jsonb` guarda los números como `numeric` exacto: se conserva lo que pegó el usuario, sin redondeo de float.
- **Por qué no se carga el conjunto de prueba como filas de `solicitud`:** la aplicación no tiene sus atributos y lo que necesita de él (`flow_id`, familia, clase real, predicción y puntaje de cada modelo) ya está en `test_predictions.parquet`, verificado por `hashPrediccionesModelo` y en memoria. `GET /api/test-flows` se sirve desde ahí. Por eso también desaparece `predicciones_prueba` (serían 10.000 × 112 ≈ 1,1 millones de filas copiadas de archivos inmutables).
- **Lotes sin tabla:** `loteSolicitud` agrupa; el nombre del archivo, la cantidad de filas y las filas rechazadas van en el `detalleRegistroEvento` del evento `clasificacion_lote`; el resumen estadístico se calcula con un `GROUP BY "loteSolicitud"`.
- **3FN, con una desnormalización deliberada** (y `atributosSolicitud` como excepción a la 1FN, sección 3.12): `etiquetaRealSolicitud` depende de (`codigoPruebaSolicitud`, `tareaSolicitud`), que no es clave de `solicitud` (dependencia transitiva). Se guarda igual porque el conjunto de prueba es inmutable (su huella está fija desde el incremento 1), así que la copia no puede quedar desactualizada, y porque permite mostrar y filtrar el historial por clase real con SQL. El resto depende solo de `idSolicitud`.

### 3.9 `clasificacion`

Una fila por **(solicitud, modelo)**: el resultado de un modelo para un pedido. Es **también la cola del trabajador cuántico** (no hay tabla de cola).

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idClasificacion` | bigint | ✓ | **PK** (orden de la cola) |
| `idSolicitud` | bigint | ✓ | **FK** → `solicitud` `ON DELETE CASCADE` |
| `idModelo` | bigint | ✓ | **FK** → `modelo` `ON DELETE RESTRICT` |
| `estadoClasificacion` | enumEstadoClasificacion | ✓ | `pendiente` |
| `claseClasificacion` | enumClase |  | Clase predicha |
| `puntajeClasificacion` | double precision |  | Probabilidad (RF/XGB) o margen (QSVC); el rótulo sale del tipo de modelo |
| `tiempoMsClasificacion` | double precision |  | Tiempo de inferencia; `ck`: ≥ 0 |
| `intentosClasificacion` | smallint | ✓ | `0`; `ck`: entre 0 y 3 |
| `errorClasificacion` | text |  | Último error |
| `fechaCreacionClasificacion` | timestamptz | ✓ | `now()` |
| `fechaInicioClasificacion` | timestamptz |  | Cuándo la tomó el trabajador (`tomado_en`) |
| `fechaFinClasificacion` | timestamptz |  | |

- **UQ** (`idSolicitud`, `idModelo`): también es el índice para traer los resultados de un pedido (`GET /api/classifications/{id}`, historial).
- `ck` por estado: `completado` ⇒ clase, puntaje, tiempo y `fechaFinClasificacion` con valor; `fallido` ⇒ `errorClasificacion` y `fechaFinClasificacion` con valor; `en_proceso` ⇒ `fechaInicioClasificacion` con valor; `pendiente` ⇒ clase y puntaje nulos.
- **Índice de la cola** (parcial): `ix_clasificacion_cola` sobre (`estadoClasificacion`, `idClasificacion`) `WHERE "estadoClasificacion" IN ('pendiente', 'en_proceso')`. Solo contiene las filas vivas de la cola (unas pocas), así que la toma y la recuperación no recorren el historial:
  ```sql
  UPDATE "clasificacion"
     SET "estadoClasificacion" = 'en_proceso', "fechaInicioClasificacion" = now(),
         "intentosClasificacion" = "intentosClasificacion" + 1
   WHERE "idClasificacion" = (SELECT "idClasificacion" FROM "clasificacion"
                               WHERE "estadoClasificacion" = 'pendiente'
                               ORDER BY "idClasificacion"
                               FOR UPDATE SKIP LOCKED LIMIT 1)
  RETURNING *;
  ```
  (Lo genera SQLAlchemy, sección 1.1; está escrito para la revisión.) Recuperación al arrancar: `en_proceso` → `pendiente` si quedan intentos, si no → `fallido`.
- Índice `ix_clasificacion_modelo_clase` (`idModelo`, `claseClasificacion`) para los filtros del historial por modelo y clase.
- **Cómo se llena:** en la misma transacción que crea la `solicitud`, una fila por modelo activo de la tarea. RF y XGBoost (y los tres modelos en un flujo de prueba, desde las predicciones precalculadas) se insertan directamente `completado`. El QSVC de un registro manual o de lote se inserta `pendiente`. El `idModelo` fija la versión al encolar: si el administrador cambia el modelo activo mientras la tarea espera, el trabajador usa la versión con la que se pidió. Una falla del trabajador solo toca su fila (RNF-04).
- **3FN:** todos los atributos dependen de `idClasificacion` (y de la clave candidata `idSolicitud` + `idModelo`). Quién, cuándo y qué tarea están en `solicitud`, no repetidos por modelo. El rótulo del puntaje no se guarda (depende del tipo de modelo).

### 3.10 `registroEvento`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idRegistroEvento` | bigint | ✓ | **PK** |
| `idUsuario` | bigint |  | **FK** → `usuario` `ON DELETE RESTRICT` — quien actúa; `NULL` en un inicio de sesión fallido con un usuario inexistente o en un evento del sistema (escaneo al arrancar) |
| `tipoRegistroEvento` | enumTipoEvento | ✓ | |
| `fechaRegistroEvento` | timestamptz | ✓ | `now()` |
| `ipRegistroEvento` | inet |  | `X-Real-IP` que pone nginx |
| `detalleRegistroEvento` | jsonb | ✓ | `'{}'`; `ck`: `jsonb_typeof = 'object'` |

- Índices: `ix_registroEvento_fecha` (`fechaRegistroEvento` DESC); `ix_registroEvento_idUsuario_fecha`; `ix_registroEvento_tipo_fecha`.
- **Solo se agrega:** un disparador rechaza `UPDATE` y `DELETE` sobre esta tabla.
- `detalleRegistroEvento` lleva el objeto afectado y, en las modificaciones, antes/después. Ejemplo de un cambio de permisos: `{"idPerfil": 2, "nombrePerfil": "Analista", "agregados": ["ver_auditoria"], "quitados": []}`. En un fallo de inicio de sesión guarda el nombre intentado (nunca la contraseña).
- **3FN:** todos los atributos dependen de `idRegistroEvento`. `detalleRegistroEvento` es una excepción a la 1FN (sección 3.12).

### 3.11 `configuracion`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idConfiguracion` | bigint | ✓ | **PK** |
| `claveConfiguracion` | enumClaveConfiguracion | ✓ | **UQ** |
| `valorConfiguracion` | jsonb | ✓ | Validado en el servicio por clave |
| `descripcionConfiguracion` | text | ✓ | |

- Siembra (valores aprobados el 23/11; son parámetros de la aplicación, no resultados): `lote_tamano_maximo_mb` = 5 y `lote_filas_maximas_qsvc` = 100.
- **Qué no va acá:** el modelo activo (es `modelo.activoModelo`, con integridad referencial) y los parámetros de seguridad fijados por la especificación (30 min, 5 fallos, 15 min, 60 s y 3 intentos del trabajador), que quedan como constantes en el código para que nadie los pueda relajar desde la interfaz.
- Quién y cuándo cambió un valor se ve en `registroEvento` (`cambio_configuracion`, con antes/después); no se repite acá.
- **3FN:** clave-valor; `valorConfiguracion` y la descripción dependen de la clave. `valorConfiguracion` es una excepción a la 1FN (sección 3.12).

### 3.12 Excepciones a la primera forma normal

El tribunal pidió una base normalizada. Las tablas cumplen 1FN, 2FN y 3FN salvo **cuatro columnas `jsonb`**, que son una decisión deliberada y no un atajo. Las cuatro cumplen las mismas tres condiciones, que son las que hacen que normalizarlas no aporte nada:

- **Son una foto inmutable o un documento opaco:** se escriben una vez y nunca se actualiza una parte (no hay anomalías de actualización posibles).
- **Se validan enteras**, contra un esquema que vive fuera de la base, antes de insertarlas.
- **Nunca se filtra, se ordena ni se hace un JOIN por un campo interno.** Todo lo que sí se consulta tiene su propia columna o su propia tabla.

| Columna | Qué guarda | Por qué no se normaliza | Validación |
|---|---|---|---|
| `solicitud.atributosSolicitud` | Los 68 atributos del flujo pegado o subido (solo `manual` y `lote`) | El esquema de atributos tiene dueño (`data/processed/schema.json`, contrato de los artefactos). 68 columnas lo duplicarían en la migración, quedarían nulas en todas las solicitudes de prueba y obligarían a migrar ante cualquier cambio del preprocesamiento. Una tabla de atributos (EAV) sería peor: 68 filas por solicitud sin ninguna consulta que la aproveche. Solo se lee entero (mostrarlo, o dárselo al modelo en el orden del esquema). | Validador contra `schema.json` (faltantes, sobrantes, no numéricos) antes de insertar; `ck` `jsonb_typeof = 'object'`. |
| `modelo.manifiestoModelo` | El manifiesto completo del artefacto | Es un documento producido por el módulo experimental, ligado a un artefacto con huella SHA-256, inmutable una vez registrado. Normalizarlo (hiperparámetros, pliegues, matriz de confusión, curva PR, importancia, versiones) agregaría muchas tablas que solo se leen para mostrar el documento entero. Lo que se filtra (tipo, tarea, tamaño, proporción) y las métricas que se comparan están extraídos a columnas y a `metricaModelo`. | El escaneo verifica las claves obligatorias y la huella del joblib antes de registrar; `ck` `jsonb_typeof = 'object'`. |
| `registroEvento.detalleRegistroEvento` | El objeto afectado por el evento y, en las modificaciones, antes/después | Es una foto: debe conservar lo que pasó aunque el usuario o el perfil cambien después, así que no puede referenciar el estado actual por FK. Su forma depende del tipo de evento. La auditoría se filtra por usuario, tipo y fecha, que son columnas. | Un esquema Pydantic por tipo de evento arma el detalle; `ck` `jsonb_typeof = 'object'`; la tabla solo admite inserciones. |
| `configuracion.valorConfiguracion` | El valor de cada parámetro | Cada clave tiene su propio tipo (hoy dos enteros); una columna por tipo dejaría columnas nulas. Es un valor atómico desde el punto de vista del dominio: se lee y se reemplaza entero por clave. | Esquema Pydantic por clave en el servicio antes de escribir. |

---

## 4. Salvaguarda: siempre un gestor de perfiles activo

**Gestor efectivo** = usuario con `activoUsuario`, cuyo perfil tiene `activoPerfil` y tiene asignado `gestionar_perfiles`. Nunca puede haber 0 (una vez que existe el primero).

Operaciones que pueden dejar 0: desactivar un usuario, cambiarle el perfil, desactivar un perfil, quitarle `gestionar_perfiles` a un perfil (borrar la fila de `perfilPermiso`). Los usuarios y perfiles no se borran, y el catálogo de permisos es fijo.

Dos capas:

1. **Servicio (mensaje claro):** cada una de esas rutas toma `pg_advisory_xact_lock(<constante>)`, cuenta los gestores efectivos que quedarían y, si es 0, responde **409** con "No se puede: quedaría sin ningún usuario activo que pueda gestionar perfiles." No se escribe nada y queda un evento `acceso_denegado` con el motivo.
2. **Base de datos (red de seguridad):** `CONSTRAINT TRIGGER … DEFERRABLE INITIALLY DEFERRED` después de `UPDATE` en `usuario` y `perfil` y de `UPDATE`/`DELETE` en `perfilPermiso`. La función solo actúa si la fila **vieja** aportaba gestores (usuario activo con permiso, perfil activo con permiso, o la asignación de `gestionar_perfiles`); en ese caso toma el mismo bloqueo consultivo, cuenta y lanza una excepción si el resultado es 0. Como se evalúa al confirmar, una transacción que cambia varias cosas solo falla si el estado final la deja sin gestores.

**Concurrencia:** dos administradores que se desactivan mutuamente al mismo tiempo. El bloqueo consultivo serializa los dos conteos; en `READ COMMITTED` cada sentencia ve lo confirmado antes, así que la segunda transacción ve la primera y es rechazada. La prueba del incremento 4 lo cubre con dos conexiones reales.

**Base vacía:** la regla no impide el arranque (con 0 gestores no hay fila vieja que aporte). El primer gestor lo crea `python -m app.cli create-admin` con el perfil Administrador.

---

## 5. Diagrama entidad-relación

```mermaid
erDiagram
    perfil ||--o{ usuario : "idPerfil"
    perfil ||--o{ perfilPermiso : "idPerfil"
    permiso ||--o{ perfilPermiso : "idPermiso"
    usuario ||--o{ sesion : "idUsuario"
    usuario |o--o{ registroEvento : "idUsuario (actor)"
    usuario ||--o{ solicitud : "idUsuario"
    solicitud ||--|{ clasificacion : "idSolicitud"
    modelo ||--o{ clasificacion : "idModelo"
    modelo ||--o{ metricaModelo : "idModelo"

    perfil {
        bigint idPerfil PK
        text nombrePerfil UK
        text descripcionPerfil
        boolean activoPerfil
        timestamptz fechaCreacionPerfil
    }
    permiso {
        bigint idPermiso PK
        text codigoPermiso UK
        text nombrePermiso UK
        text descripcionPermiso
    }
    perfilPermiso {
        bigint idPerfilPermiso PK
        bigint idPerfil FK
        bigint idPermiso FK
    }
    usuario {
        bigint idUsuario PK
        bigint idPerfil FK
        text nombreUsuario UK
        text nombresUsuario
        text apellidosUsuario
        text hashContrasenaUsuario
        boolean activoUsuario
        smallint intentosFallidosUsuario
        timestamptz fechaFinBloqueoUsuario
        timestamptz fechaAltaUsuario
    }
    sesion {
        bigint idSesion PK
        bigint idUsuario FK
        char hashTokenSesion UK
        timestamptz fechaInicioSesion
        timestamptz fechaUltimaActividadSesion
        timestamptz fechaRevocacionSesion
    }
    modelo {
        bigint idModelo PK
        text versionModelo UK
        enumTipoModelo tipoModelo
        enumTarea tareaModelo
        integer tamanoModelo
        numeric proporcionAtaqueModelo
        text rutaModelo UK
        char hashModelo
        char hashPrediccionesModelo
        jsonb manifiestoModelo
        boolean activoModelo
        timestamptz fechaRegistroModelo
    }
    metricaModelo {
        bigint idMetricaModelo PK
        bigint idModelo FK
        enumAlcanceMetrica alcanceMetricaModelo
        enumMetrica nombreMetricaModelo
        enumClase claseMetricaModelo
        double valorMetricaModelo
        double desvioMetricaModelo
        smallint cantidadMetricaModelo
    }
    solicitud {
        bigint idSolicitud PK
        bigint idUsuario FK
        enumOrigenFlujo origenSolicitud
        enumTarea tareaSolicitud
        timestamptz fechaSolicitud
        bigint codigoPruebaSolicitud
        enumClase etiquetaRealSolicitud
        jsonb atributosSolicitud
        uuid loteSolicitud
    }
    clasificacion {
        bigint idClasificacion PK
        bigint idSolicitud FK
        bigint idModelo FK
        enumEstadoClasificacion estadoClasificacion
        enumClase claseClasificacion
        double puntajeClasificacion
        double tiempoMsClasificacion
        smallint intentosClasificacion
        text errorClasificacion
        timestamptz fechaCreacionClasificacion
        timestamptz fechaInicioClasificacion
        timestamptz fechaFinClasificacion
    }
    registroEvento {
        bigint idRegistroEvento PK
        bigint idUsuario FK
        enumTipoEvento tipoRegistroEvento
        timestamptz fechaRegistroEvento
        inet ipRegistroEvento
        jsonb detalleRegistroEvento
    }
    configuracion {
        bigint idConfiguracion PK
        enumClaveConfiguracion claveConfiguracion UK
        jsonb valorConfiguracion
        text descripcionConfiguracion
    }
```

`solicitud ||--|{ clasificacion`: toda solicitud tiene al menos una clasificación, porque se crean en la misma transacción (lo garantiza el servicio, no una restricción). `configuracion` no se relaciona con nada.

---

## 6. Dónde quedaron las tablas de la especificación

| Especificación | Esta propuesta | Por qué |
|---|---|---|
| `usuarios` (con `rol`) | `usuario` + `perfil` + `permiso` + `perfilPermiso` | Perfiles configurables (P29). |
| `sesiones` | `sesion` | Igual. |
| `auditoria` | `registroEvento` | Igual, con más tipos de evento (perfiles, permisos, configuración). |
| `versiones_modelo` | `modelo` | Igual. |
| `modelo_activo` | `modelo.activoModelo` + índice único parcial | Una columna alcanza y conserva la integridad. |
| `metricas` | `metricaModelo` | Una fila por métrica en lugar de JSON, para filtrar; suma las 5 repeticiones. |
| `predicciones_prueba` | — (memoria, desde `test_predictions.parquet`) | Copia de archivos inmutables ya verificados por huella. |
| `lotes` | `solicitud.loteSolicitud` + evento `clasificacion_lote` | Un identificador de grupo alcanza. |
| `clasificaciones` | `solicitud` | Cabecera del pedido. |
| `resultados_clasificacion` (cola) | `clasificacion` | Igual: resultado por modelo + cola. |

---

## 7. Decisiones de la revisión (23/11)

1. **`clasificacion` es una fila por (solicitud, modelo)** y `solicitud` es la cabecera de cada pedido. Aprobado.
2. **El conjunto de prueba no se carga a la base:** `GET /api/test-flows` sale de `test_predictions.parquet` en memoria, y `etiquetaRealSolicitud` se copia en cada solicitud (desnormalización de la sección 3.8). Aprobado.
3. **SVM clásico (control):** se registra y aparece en el tablero como columna de control con su rótulo, pero **no clasifica** (la clasificación usa RF, XGBoost y QSVC). Aprobado.
4. **`./results` se monta de solo lectura en `api`** para cargar `prueba_repeticiones` (media ± desvío entre las 5 repeticiones). Aprobado.
5. **Modelo activo inicial** (en el primer escaneo, para cada algoritmo de la tarea que no tenga activo):
   - **Binaria: n = 4000, proporción 0,20.** Es la proporción más cercana a la del conjunto de prueba común (1.841 ataques de 10.000 = 18,4 %) y la mejor condición binaria de los cuatro modelos en F1 macro de prueba (`3-resultados.md`, sección 3.1).
   - **Multiclase: n = 4000, proporción 0,50.** Es la única condición con n = 4000 en esa tarea (eje de volumen).
   Después lo cambia quien tenga `modificar_configuracion`.
6. **`configuracion`:** `lote_tamano_maximo_mb` = 5 y `lote_filas_maximas_qsvc` = 100. Aprobado.


---
---

# Parte II — Ampliación 6B: laboratorio, alertas y monitoreo (**aprobada el 23/11**)

Todas las reglas de la parte I siguen vigentes: tablas mínimas, nombres en español y camelCase, PK `id` + tabla, FK con el mismo nombre que la PK, demás columnas terminadas en el nombre de la tabla, fechas con prefijo `fecha`, enums para conjuntos cerrados, 3FN con excepciones argumentadas.

**Resultado:** 11 → **20 tablas** (9 nuevas), 2 enums cambiados, 5 enums nuevos, 3 columnas de enums ampliadas, ninguna tabla existente rediseñada.

## 8. Decisiones de arquitectura que condicionan el esquema

1. **Datos del laboratorio fuera de la base, en archivos con huella.** Los conjuntos procesados, los modelos entrenados por usuarios y los resultados por fila de una clasificación de conjunto son archivos en un volumen nuevo `./lab` (ignorado por git), leído y escrito por `api` y por el servicio nuevo `trainer`. `./artifacts` sigue de solo lectura y nunca se toca. Cada archivo se registra con su SHA-256, que se verifica antes de leerlo, igual que los artefactos. Las rutas se arman **solo con ids enteros** (`lab/conjuntos/<idConjuntoDatos>.parquet`, `lab/modelos/<idModeloEntrenado>/model.joblib`, `lab/resultados/<idClasificacionConjunto>.parquet`), nunca con nombres que vengan del usuario. Eso evita el path traversal por construcción.
2. **Los resultados por fila no van a la base.** Una clasificación de conjunto puede tener 10.000 filas × 4 modelos. Las predicciones viven en un Parquet con huella; los conteos por clase, la matriz de confusión, las métricas, los desacuerdos y el tiempo por flujo se **calculan al leer** (≤ 40.000 valores, milisegundos). Así no se guarda ningún dato derivado: no hacen falta tablas de resultados ni de métricas del laboratorio.
3. **La severidad de una alerta no se guarda.** Depende de cuántos modelos completados predicen ataque, y cambia cuando llega el QSVC. Se calcula en la consulta (subconsulta sobre `clasificacion`); guardarla sería una dependencia transitiva.
4. **La simulación en vivo no tiene tabla.** Corre como tarea en segundo plano de la API (una sola a la vez, con un candado en memoria). Sus flujos son `solicitud` con origen `simulacion`, y el inicio y el fin quedan en `registroEvento`. Si la API se reinicia, la simulación se detiene. El feed consulta las solicitudes con origen `simulacion` posteriores a un id.
5. **El "dueño" de un conjunto es quien lo subió** (`idUsuario`). El linaje (qué entrenamientos y modelos lo usaron) sale de las FK; no se guarda aparte.

## 9. Cambios en lo existente

| Objeto | Cambio | Motivo |
|---|---|---|
| `enumEstadoClasificacion` | Se **renombra** a `enumEstadoTrabajo` (mismos valores) | Lo usan tres colas: `clasificacion`, `entrenamiento` y `clasificacionConjunto` (`ALTER TYPE … RENAME`, sin tocar datos). |
| `enumOrigenFlujo` | + `simulacion` | Origen nuevo de la simulación en vivo. |
| `solicitud` | El `ck_solicitud_origen` trata `simulacion` igual que `prueba` (código y etiqueta real, sin atributos) | Los flujos simulados son flujos del conjunto de prueba. |
| `enumTipoEvento` | + `carga_conjunto`, `eliminacion_conjunto`, `alta_entrenamiento`, `fin_entrenamiento`, `alta_clasificacion_conjunto`, `cambio_estado_alerta`, `asignacion_alerta`, `comentario_alerta`, `retroalimentacion`, `inicio_simulacion`, `fin_simulacion`, `exportacion` | Auditoría de todo lo nuevo. La purga diaria registra `eliminacion_conjunto` con `motivo: retencion`. |
| `enumClaveConfiguracion` | + las claves de la tabla de abajo | Límites configurables. |
| `permiso` / `perfilPermiso` | + 8 permisos y su asignación a los perfiles sembrados (sección 13) | Mínimo privilegio. |

Claves nuevas de `configuracion` (valores **propuestos**; son parámetros de la aplicación, no resultados):

| Clave | Valor | Origen |
|---|---:|---|
| `conjunto_tamano_maximo_mb` | 50 | Pedido |
| `conjunto_atributos_minimos` | 2 | Pedido |
| `conjunto_clases_maximas` | 10 | Pedido |
| `conjunto_filas_minimas_clase` | 10 | Pedido (igual que la viabilidad del experimento) |
| `conjunto_filas_maximas_entrenamiento` | 2.000 | Pedido |
| `conjunto_filas_maximas_clasificacion` | 10.000 | **Propuesta mía** (el pedido no fija tope; ≈ 45 s con el QSVC en caché) |
| `conjunto_retencion_dias` | 30 | Pedido |
| `entrenamiento_tiempo_maximo_min` | 120 | **Propuesta mía** (n = 2.000 tardó ≈ 14 min en el experimento) |
| `simulacion_tasa_maxima` | 20 | Pedido (flujos por segundo) |

Las 2 clases mínimas y el mínimo de 2 qubits son reglas fijas del código, no configuración.

## 10. Enums nuevos

| Tipo | Valores | Uso |
|---|---|---|
| `enumPropositoConjunto` | `entrenamiento`, `clasificacion` | `conjuntoDatos` |
| `enumMotivoEliminacion` | `retencion`, `pedido` | `conjuntoDatos` |
| `enumEstadoAlerta` | `nueva`, `en_revision`, `confirmada`, `falso_positivo` | `alerta` |
| `enumOrigenRetroalimentacion` | `alerta`, `historial` | `retroalimentacion` |
| `enumTipoTrabajador` | `cuantico`, `entrenamiento` | `trabajador` |

La severidad (`alta`, `media`, `baja`) es un enum **solo de la API**, porque no se guarda (decisión 3).

## 11. Tablas nuevas

### 11.1 `conjuntoDatos` — la ficha del conjunto

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idConjuntoDatos` | bigint | ✓ | **PK** |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `RESTRICT` (quien lo subió) |
| `nombreConjuntoDatos` | text | ✓ | 1–100 caracteres; lo escribe el usuario (no es el nombre del archivo) |
| `propositoConjuntoDatos` | enumPropositoConjunto | ✓ | |
| `columnaEtiquetaConjuntoDatos` | text |  | Columna elegida como etiqueta. Obligatoria en `entrenamiento`; opcional en `clasificacion` |
| `hashOrigenConjuntoDatos` | char(64) | ✓ | SHA-256 del archivo **subido** (solo la huella; el archivo crudo nunca se guarda) |
| `hashConjuntoDatos` | char(64) | ✓ | SHA-256 del Parquet procesado; se conserva después de eliminarlo (linaje) |
| `rutaConjuntoDatos` | text |  | `conjuntos/<id>.parquet`; `NULL` una vez eliminado |
| `filasOrigenConjuntoDatos` | integer | ✓ | > 0 |
| `columnasOrigenConjuntoDatos` | integer | ✓ | > 0 |
| `filasConjuntoDatos` | integer | ✓ | > 0; después de limpiar y submuestrear |
| `columnasConjuntoDatos` | integer | ✓ | ≥ 2; atributos usados |
| `informeConjuntoDatos` | jsonb | ✓ | El informe de la validación previa tal como se aprobó (sección 12) |
| `fechaCargaConjuntoDatos` | timestamptz | ✓ | `now()` |
| `fechaVencimientoConjuntoDatos` | timestamptz | ✓ | carga + días de retención **vigentes al cargar** (no se recalcula si la configuración cambia) |
| `fechaEliminacionConjuntoDatos` | timestamptz |  | |
| `motivoEliminacionConjuntoDatos` | enumMotivoEliminacion |  | |

- `ck`: `rutaConjuntoDatos IS NULL` ⇔ `fechaEliminacionConjuntoDatos IS NOT NULL` ⇔ `motivoEliminacionConjuntoDatos IS NOT NULL`; `entrenamiento` ⇒ `columnaEtiquetaConjuntoDatos IS NOT NULL`; ambos hashes con `^[0-9a-f]{64}$`.
- Índices: `ix_conjuntoDatos_idUsuario`; parcial `ix_conjuntoDatos_vencimiento` (`fechaVencimientoConjuntoDatos`) `WHERE "fechaEliminacionConjuntoDatos" IS NULL` (lo usa la purga diaria).
- **Eliminar** (por pedido o por retención) borra el archivo y, en un conjunto de entrenamiento, también los archivos de los modelos entrenados con él: el QSVC y el SVM guardan sus filas de entrenamiento transformadas. La fila queda (linaje) y se audita.
- **3FN, con una desnormalización deliberada:** en un conjunto etiquetado, `filasConjuntoDatos` es la suma de `claseConjunto.cantidadClaseConjunto`. Se guarda igual porque en un conjunto sin etiqueta no hay clases que sumar y la columna debe valer para los dos. El dato no cambia nunca: se escribe una vez, al confirmar. La tarea (binaria o multiclase) **no** se guarda: sale de contar las clases. `informeConjuntoDatos` es una excepción a la 1FN (sección 12).

### 11.2 `claseConjunto` — clases de un conjunto de usuario (opción recomendada en la sección 14)

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idClaseConjunto` | bigint | ✓ | **PK** |
| `idConjuntoDatos` | bigint | ✓ | **FK** → `conjuntoDatos` `RESTRICT` |
| `nombreClaseConjunto` | text | ✓ | 1–100 caracteres, tal como viene en el CSV |
| `cantidadClaseConjunto` | integer | ✓ | ≥ 1 (en entrenamiento, ≥ el mínimo por clase, controlado por el servicio) |

- **UQ** (`idConjuntoDatos`, `nombreClaseConjunto`).
- **3FN:** los dos atributos dependen de la clave; el nombre es único dentro del conjunto.

### 11.3 `entrenamiento` — cola de entrenamientos

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idEntrenamiento` | bigint | ✓ | **PK** (orden de la cola) |
| `idConjuntoDatos` | bigint | ✓ | **FK** → `conjuntoDatos` `RESTRICT` (de propósito `entrenamiento`, controlado por el servicio) |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `RESTRICT` (quien lo pidió) |
| `nombreEntrenamiento` | text | ✓ | 1 a 120 caracteres, sin espacios en los extremos; por defecto, el nombre del conjunto y la fecha (`0009`, sección 23) |
| `estadoEntrenamiento` | enumEstadoTrabajo | ✓ | `pendiente` |
| `intentosEntrenamiento` | smallint | ✓ | 0; `ck` entre 0 y 2 |
| `errorEntrenamiento` | text |  | |
| `fechaCreacionEntrenamiento` | timestamptz | ✓ | `now()` |
| `fechaInicioEntrenamiento` | timestamptz |  | |
| `fechaFinEntrenamiento` | timestamptz |  | |

- `ck` por estado: los mismos que `clasificacion` (en proceso ⇒ fecha de inicio; completado o fallido ⇒ fecha de fin; fallido ⇒ error).
- Índice de la cola: parcial `ix_entrenamiento_cola` (`estadoEntrenamiento`, `idEntrenamiento`) `WHERE` pendiente o en proceso. Se toma con el mismo `UPDATE … FOR UPDATE SKIP LOCKED` del QSVC.
- **3FN:** todo depende de `idEntrenamiento`. La cantidad de componentes y qubits (`min(8, atributos)`, mínimo 2) se deriva del conjunto y queda en el manifiesto de cada modelo, no en una columna.

### 11.4 `modeloEntrenado` — los 4 modelos de un entrenamiento

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idModeloEntrenado` | bigint | ✓ | **PK** |
| `idEntrenamiento` | bigint | ✓ | **FK** → `entrenamiento` `RESTRICT` |
| `tipoModeloEntrenado` | enumTipoModelo | ✓ | `rf`, `xgb`, `qsvc`, `svm` (el SVM con rótulo "control") |
| `rutaModeloEntrenado` | text |  | `modelos/<id>/model.joblib`; `NULL` si se eliminó |
| `hashModeloEntrenado` | char(64) | ✓ | SHA-256; se verifica antes de cada `joblib.load` |
| `manifiestoModeloEntrenado` | jsonb | ✓ | Mismo formato que el manifiesto del experimento: hiperparámetros elegidos, tabla de la CV, F1 de CV media ± desvío, tiempos, convergencia, flags, recorte, atributos, clases, `origen: "usuario"` |
| `fechaEliminacionModeloEntrenado` | timestamptz |  | |

- **UQ** (`idEntrenamiento`, `tipoModeloEntrenado`). `ck`: `ruta IS NULL` ⇔ `fechaEliminacion IS NOT NULL`.
- **Separada de `modelo` a propósito:** un modelo de usuario no tiene condición experimental (tamaño y proporción), no puede ser "activo" para el tráfico de red, sus clases no son `enumClase` y no tiene filas en `metricaModelo`. Ponerlos en `modelo` llenaría columnas de nulos y obligaría a filtrar en cada consulta para no mezclarlos. Separados, **no se pueden mezclar por construcción** (lo pedido).
- **3FN:** todo depende de `idModeloEntrenado`; el manifiesto es una excepción a la 1FN (sección 12). F1 y tiempos **no** se extraen a columnas: la comparación lee 4 manifiestos.

### 11.5 `clasificacionConjunto` — cola de clasificaciones de conjuntos

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idClasificacionConjunto` | bigint | ✓ | **PK** |
| `idEntrenamiento` | bigint | ✓ | **FK** → `entrenamiento` `RESTRICT` (sus 4 modelos) |
| `idConjuntoDatos` | bigint | ✓ | **FK** → `conjuntoDatos` `RESTRICT` (de propósito `clasificacion`, con los mismos atributos; controlado por el servicio) |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `RESTRICT` |
| `estadoClasificacionConjunto` | enumEstadoTrabajo | ✓ | `pendiente` |
| `intentosClasificacionConjunto` | smallint | ✓ | 0; `ck` entre 0 y 3 |
| `errorClasificacionConjunto` | text |  | |
| `rutaClasificacionConjunto` | text |  | `resultados/<id>.parquet`: por fila, la clase y el puntaje de cada modelo, el tiempo y la etiqueta real si la hay |
| `hashClasificacionConjunto` | char(64) |  | |
| `fechaCreacionClasificacionConjunto` | timestamptz | ✓ | `now()` |
| `fechaInicioClasificacionConjunto` | timestamptz |  | |
| `fechaFinClasificacionConjunto` | timestamptz |  | |
| `fechaEliminacionClasificacionConjunto` | timestamptz |  | El resultado se borra junto con su conjunto (retención) |

- `ck` por estado (como `entrenamiento`), más: `completado` ⇒ hash con valor; ruta con valor ⇔ completado y no eliminado.
- Índice de la cola: parcial, igual que `entrenamiento`.
- **3FN:** todo depende de la clave. Las métricas, los conteos y los desacuerdos se calculan desde el archivo (decisión 2 de la sección 8).

> **Secciones 11.6 a 11.8: tablas eliminadas por la migración `0008` (01/12/2026, sección 22).**
> Se conservan como registro de la ampliación 6B; ya no existen en la base.

### 11.6 `alerta` (eliminada en `0008`)

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idAlerta` | bigint | ✓ | **PK** |
| `idSolicitud` | bigint | ✓ | **FK** → `solicitud` `RESTRICT`; **UQ** (una alerta por solicitud) |
| `idUsuario` | bigint |  | **FK** → `usuario` `RESTRICT`: el analista asignado (`NULL` = sin asignar) |
| `estadoAlerta` | enumEstadoAlerta | ✓ | `nueva` |
| `fechaCreacionAlerta` | timestamptz | ✓ | `now()` |
| `fechaCierreAlerta` | timestamptz |  | `ck`: con valor ⇔ estado `confirmada` o `falso_positivo` |

- Índices: `ix_alerta_estado_fecha` (`estadoAlerta`, `fechaCreacionAlerta` DESC); parcial `ix_alerta_idUsuario` `WHERE "idUsuario" IS NOT NULL`.
- **Cuándo se crea:** en la misma transacción en que una `clasificacion` de la solicitud queda `completado` con una clase de ataque (≠ `Benigno`). Lo hace la API para RF, XGBoost y el QSVC precalculado, y el trabajador cuando el QSVC es el primero que predice ataque. Solo para solicitudes de tráfico de red (todas las de `solicitud`; los conjuntos de usuario no generan alertas).
- **Severidad (calculada):** sobre los modelos completados, `alta` si todos predicen ataque, `media` si la mayoría, `baja` si uno solo. "Ataque" es cualquier clase distinta de `Benigno`; en la multiclase no hace falta que coincida la familia.
- **Por qué es tabla y no columnas de `solicitud`:** el analista asignado es una segunda FK a `usuario`, y la regla de nombres no permite dos columnas `idUsuario` en una tabla. Además, solo una parte de las solicitudes tiene alerta.
- **3FN:** todo depende de `idAlerta` (y de `idSolicitud`, clave candidata). Quién cambió el estado y cuándo queda en `registroEvento`.

### 11.7 `comentarioAlerta` (eliminada en `0008`)

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idComentarioAlerta` | bigint | ✓ | **PK** |
| `idAlerta` | bigint | ✓ | **FK** → `alerta` `RESTRICT` |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `RESTRICT` |
| `textoComentarioAlerta` | text | ✓ | 1–2.000 caracteres |
| `fechaComentarioAlerta` | timestamptz | ✓ | `now()` |

- Índice: `ix_comentarioAlerta_idAlerta_fecha`. Los comentarios no se editan ni se borran (historial).
- **3FN:** todo depende de `idComentarioAlerta`.

### 11.8 `retroalimentacion` — veredicto del analista sobre la clase real (eliminada en `0008`)

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idRetroalimentacion` | bigint | ✓ | **PK** |
| `idSolicitud` | bigint | ✓ | **FK** → `solicitud` `RESTRICT`; **UQ** (el último veredicto; los cambios quedan auditados con antes/después) |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `RESTRICT` (quien dio el veredicto) |
| `claseRetroalimentacion` | enumClase | ✓ | La clase real según el analista (coherente con la tarea, controlado por el servicio) |
| `origenRetroalimentacion` | enumOrigenRetroalimentacion | ✓ | `alerta` (al cerrarla) o `historial` |
| `fechaRetroalimentacion` | timestamptz | ✓ | `now()` |

- Cerrar una alerta como `falso_positivo` registra `Benigno`; como `confirmada`, una clase de ataque que elige el analista.
- "Correcto o incorrecto" por modelo **no** se guarda: sale de comparar `claseRetroalimentacion` con la clase predicha de cada `clasificacion`.
- **Por qué es tabla y no columnas de `solicitud` (revisado el 23/11):** hay **a lo sumo un veredicto por solicitud** (UQ `idSolicitud`; los cambios quedan en `registroEvento` con antes/después), así que la tabla **no** se justifica por tener varios veredictos. Se justifica por la regla de nombres: quien da el veredicto es una segunda FK a `usuario`, y `solicitud` ya tiene `idUsuario` (quien pidió la clasificación). Dos columnas `idUsuario` en una tabla son imposibles, y renombrar una rompería la regla "la FK se llama igual que la PK". La alternativa de guardar el autor solo en la auditoría perdería la integridad referencial. Decidido con vos el 23/11: tabla 1:1 aparte, como `alerta`.
- **3FN:** todo depende de la clave.

### 11.9 `trabajador` — latido de los procesos de fondo

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idTrabajador` | bigint | ✓ | **PK** |
| `nombreTrabajador` | text | ✓ | **UQ** (p. ej., `cuantico`, `entrenamiento`) |
| `tipoTrabajador` | enumTipoTrabajador | ✓ | |
| `fechaInicioTrabajador` | timestamptz | ✓ | cuándo arrancó el proceso actual |
| `fechaLatidoTrabajador` | timestamptz | ✓ | último latido (cada ≈ 5 s) |

- Cada proceso hace un upsert por nombre. "Estado del sistema" considera caído a un trabajador sin latido en los últimos 30 s.
- **Por qué no va en `configuracion`:** es estado de ejecución que cambia cada pocos segundos, no un parámetro, y no se audita.
- **3FN:** todo depende de la clave.

**Qué no necesita tabla:** los tamaños de cola, los fallidos y los reintentos se cuentan sobre `clasificacion`, `entrenamiento` y `clasificacionConjunto`; los tiempos medios por modelo, sobre `clasificacion.tiempoMsClasificacion`; la retroalimentación exportable, sobre `retroalimentacion` + `solicitud`.

## 12. Excepciones a la 1FN agregadas (completan la sección 3.12)

| Columna | Qué guarda | Por qué no se normaliza | Validación |
|---|---|---|---|
| `conjuntoDatos.informeConjuntoDatos` | El informe de la validación previa tal como se aprobó: columnas usadas y excluidas con el motivo (no numérica, identificador o dato personal, constante), columnas seudonimizadas, filas eliminadas por regla de limpieza, submuestreo, lista de atributos en orden y checklist | Es la **foto inmutable** de lo que el usuario aprobó (la ficha). Su forma depende del CSV (cantidad y nombres de columnas arbitrarios); normalizarlo exigiría tablas de columnas y de reglas que solo se leen para mostrar la ficha entera. Lo que se consulta (dueño, propósito, huellas, conteos, fechas, clases) tiene columnas o tabla. | Esquema Pydantic del informe antes de insertar; `ck` `jsonb_typeof = 'object'`. |
| `modeloEntrenado.manifiestoModeloEntrenado` | El manifiesto del modelo entrenado | Mismo argumento que `modelo.manifiestoModelo`: documento inmutable, ligado a un archivo con huella, que se muestra entero. | Las mismas claves obligatorias que el escaneo de artefactos; `ck` de objeto. |

## 13. Permisos nuevos y perfiles

> **Reemplazada por la sección 22 (migración `0008`):** los cuatro permisos de alertas,
> retroalimentación y simulación ya no existen, Analista pasó a ser Investigador y Auditor pasó a
> ser Lector, con otros permisos.

| `codigoPermiso` | Qué habilita |
|---|---|
| `ver_alertas` | Ver alertas, sus comentarios y su severidad; exportarlas |
| `gestionar_alertas` | Asignar, cambiar el estado, comentar y cerrar (con veredicto) |
| `registrar_retroalimentacion` | Marcar clasificaciones del historial como correctas o incorrectas; exportar la retroalimentación |
| `ejecutar_simulacion` | Iniciar y detener la simulación en vivo y ver su feed |
| `ver_laboratorio` | Ver fichas de conjuntos, entrenamientos y comparaciones (solo lectura) |
| `gestionar_conjuntos_datos` | Validar, subir y eliminar conjuntos propios |
| `entrenar_modelos` | Lanzar entrenamientos y clasificaciones de conjuntos |
| `ver_estado_sistema` | Ver el estado del sistema |
| `ver_todos_los_conjuntos` | Ver los conjuntos de datos de todos los usuarios, con sus entrenamientos y clasificaciones (**agregado con el contrato 2.1.0, migración `0003`**, sección 17) |

| Perfil | Permisos agregados | Resultado |
|---|---|---|
| **Administrador** | los 8 (+ `ver_todos_los_conjuntos` en `0003`) | todos (16) |
| **Analista** | `ver_alertas`, `gestionar_alertas`, `registrar_retroalimentacion`, `ejecutar_simulacion`, `ver_laboratorio`, `gestionar_conjuntos_datos`, `entrenar_modelos` | trabajo operativo completo, sin administración ni estado del sistema |
| **Auditor** | `ver_alertas`, `ver_laboratorio`, `ver_estado_sistema` (+ `ver_todos_los_conjuntos` en `0003`) | sigue siendo **solo lectura** |

- Eliminar un conjunto ajeno exige `gestionar_conjuntos_datos` **y** `modificar_configuracion` (es decir, un administrador); el dueño puede eliminar el suyo.
- Las exportaciones CSV piden el permiso de ver lo que se exporta (`ver_historial`, `ver_alertas`, `ver_laboratorio`, `registrar_retroalimentacion`) y quedan auditadas (`exportacion`).
- La migración agrega los permisos a los perfiles **por nombre** si existen y siguen activos. Si alguien ya los editó, los nuevos se agregan sin tocar los que tienen.

## 14. Punto abierto: las clases de los conjuntos de usuario

`enumClase` es fijo (las 8 clases del tráfico de red); un CSV de usuario puede tener cualquier etiqueta.

**Opción A — tabla `claseConjunto` por conjunto (recomendada).** Cada conjunto tiene sus clases como filas (nombre tal como viene en el CSV + cantidad). Las predicciones por fila viven en archivos con huella y usan los mismos nombres. `enumClase` queda intacto y solo describe tráfico de red.
- A favor: normalizada; valida "2 a 10 clases" y "≥ 10 por clase" con datos de la base; las clases del laboratorio y las del tráfico **no se pueden mezclar**; ninguna tabla existente cambia.
- En contra: una tabla más; las clases de dos conjuntos distintos con el mismo nombre no se reconocen como "la misma" (no hace falta: cada entrenamiento es independiente).

**Opción B — catálogo único de clases (`clase`) que reemplaza a `enumClase`.** Una tabla `clase` con las 8 clases del tráfico sembradas más las de cada conjunto (con `idConjuntoDatos` nulo para las del tráfico). `clasificacion`, `solicitud`, `metricaModelo` y `retroalimentacion` pasan de `enumClase` a `idClase`.
- A favor: un solo modelo de "clase" para todo.
- En contra: migra cinco columnas ya en uso con datos reales (5.096 métricas); mezcla en una misma tabla las clases del experimento y las de los usuarios (lo que pediste evitar); las clases de tráfico pierden la garantía de conjunto cerrado del enum; más riesgo a 6 días de la entrega.

**Recomiendo A.** Descartada: guardar las etiquetas solo como texto dentro de `informeConjuntoDatos` (sin integridad ni validación en la base).

## 15. Diagrama entidad-relación completo (partes I y II, después de `0010`)

```mermaid
erDiagram
    perfil ||--o{ usuario : "idPerfil"
    perfil ||--o{ perfilPermiso : "idPerfil"
    permiso ||--o{ perfilPermiso : "idPermiso"
    usuario ||--o{ sesion : "idUsuario"
    usuario |o--o{ registroEvento : "idUsuario (actor)"
    usuario ||--o{ solicitud : "idUsuario"
    solicitud ||--|{ clasificacion : "idSolicitud"
    modelo ||--o{ clasificacion : "idModelo"
    modelo ||--o{ metricaModelo : "idModelo"
    usuario ||--o{ conjuntoDatos : "idUsuario (dueño)"
    conjuntoDatos ||--o{ claseConjunto : "idConjuntoDatos"
    conjuntoDatos ||--o{ entrenamiento : "idConjuntoDatos"
    usuario ||--o{ entrenamiento : "idUsuario"
    entrenamiento ||--o{ modeloEntrenado : "idEntrenamiento (4 al completar)"
    entrenamiento ||--o{ clasificacionConjunto : "idEntrenamiento"
    conjuntoDatos ||--o{ clasificacionConjunto : "idConjuntoDatos"
    usuario ||--o{ clasificacionConjunto : "idUsuario"

    conjuntoDatos {
        bigint idConjuntoDatos PK
        bigint idUsuario FK
        text nombreConjuntoDatos
        enumPropositoConjunto propositoConjuntoDatos
        text columnaEtiquetaConjuntoDatos
        char hashOrigenConjuntoDatos
        char hashConjuntoDatos
        text rutaConjuntoDatos
        integer filasOrigenConjuntoDatos
        integer columnasOrigenConjuntoDatos
        integer filasConjuntoDatos
        integer columnasConjuntoDatos
        jsonb informeConjuntoDatos
        timestamptz fechaCargaConjuntoDatos
        timestamptz fechaVencimientoConjuntoDatos
        timestamptz fechaEliminacionConjuntoDatos
        enumMotivoEliminacion motivoEliminacionConjuntoDatos
    }
    claseConjunto {
        bigint idClaseConjunto PK
        bigint idConjuntoDatos FK
        text nombreClaseConjunto
        integer cantidadClaseConjunto
    }
    entrenamiento {
        bigint idEntrenamiento PK
        bigint idConjuntoDatos FK
        bigint idUsuario FK
        text nombreEntrenamiento
        enumEstadoTrabajo estadoEntrenamiento
        smallint intentosEntrenamiento
        text errorEntrenamiento
        timestamptz fechaCreacionEntrenamiento
        timestamptz fechaInicioEntrenamiento
        timestamptz fechaFinEntrenamiento
    }
    modeloEntrenado {
        bigint idModeloEntrenado PK
        bigint idEntrenamiento FK
        enumTipoModelo tipoModeloEntrenado
        text rutaModeloEntrenado
        char hashModeloEntrenado
        jsonb manifiestoModeloEntrenado
        timestamptz fechaEliminacionModeloEntrenado
    }
    clasificacionConjunto {
        bigint idClasificacionConjunto PK
        bigint idEntrenamiento FK
        bigint idConjuntoDatos FK
        bigint idUsuario FK
        enumEstadoTrabajo estadoClasificacionConjunto
        smallint intentosClasificacionConjunto
        text errorClasificacionConjunto
        text rutaClasificacionConjunto
        char hashClasificacionConjunto
        timestamptz fechaCreacionClasificacionConjunto
        timestamptz fechaInicioClasificacionConjunto
        timestamptz fechaFinClasificacionConjunto
        timestamptz fechaEliminacionClasificacionConjunto
    }
    trabajador {
        bigint idTrabajador PK
        text nombreTrabajador UK
        enumTipoTrabajador tipoTrabajador
        timestamptz fechaInicioTrabajador
        timestamptz fechaLatidoTrabajador
    }
```

Las entidades de la parte I conservan los atributos del diagrama de la sección 5 (no se repiten), más las columnas que sumaron los contratos posteriores (secciones 18 a 21), `modelo.artefactoVerificadoModelo` (`0008`) y, en `usuario`, `estadoUsuario`, `motivoRegistroUsuario` y `motivoRechazoUsuario` (`0009`, sección 23) y `sujetoGoogleUsuario` y `fechaRecorridoUsuario` (`0010`, sección 24; desde `0010`, `hashContrasenaUsuario` admite NULL). `trabajador` no se relaciona con nada. Las figuras generadas desde la base real están en `docs/figuras-tesis/` (sección 22).

## 16. Decisiones de la revisión (23/11)

1. **Regla nueva (aprobada):** la aplicación nunca entrena con los datos del experimento ni escribe en `/artifacts`; el laboratorio entrena modelos de usuario aislados en `./lab`.
2. **Servicio `trainer` aparte** (misma imagen; ejecuta `risqit_exp`): aprobado.
3. **Grilla del laboratorio** sin las bandwidths podadas, como en el análisis de desbalance: aprobada.
4. **Dos subidas con la misma huella:** aprobado. El navegador reenvía el mismo archivo automáticamente al confirmar; el usuario lo elige una sola vez.
5. **Eliminar un conjunto borra los archivos de los modelos derivados:** aprobado; se conservan la ficha, el linaje y las métricas guardadas en los manifiestos.
6. **Exportación de la retroalimentación:** atributos de los registros manuales y de lote; solo `flow_id` para los de prueba y simulación (conjunto público). No se monta `data/`.
7. **Límites:** 10.000 filas para clasificar, 120 min por entrenamiento, 2 intentos: aprobados.
8. **`retroalimentacion`:** se mantiene como tabla 1:1 por la regla de nombres (sección 11.8).

## 17. Cambios aprobados con el contrato 2.1.0 (23/11)

Al aprobar el contrato v2 se pidieron dos cambios. Ninguno agrega tablas ni columnas.

1. **Columnas de puertos en los conjuntos del laboratorio.** Toda columna cuyo nombre parezca un puerto (`port`, `puerto`, `sport`, `dport`, `src_port`, `dst_port`, `Destination Port`, `puerto_origen`…) se excluye por defecto, y el informe previo la lista con el motivo "Atajo: identifica el servicio, no el comportamiento". **Desde el contrato 2.2.0 (23/11), el analista puede volver a incluirla, columna por columna** (`keep_ports` en el análisis y en la confirmación). La columna queda como atributo con una advertencia visible. La decisión se guarda en la ficha (`informeConjuntoDatos.ports_kept` y `columns[].port`) y en la auditoría (`carga_conjunto.puertosIncluidos`). Sin columnas nuevas: va dentro del informe aprobado, que es la foto inmutable de lo que se confirmó (sección 12). Es la misma razón por la que el experimento eliminó `Destination Port` (Engelen et al., 2021; Arp et al., 2022). La detección es por nombre (`app/lab/governance.py`, `is_port`). Reemplaza la decisión 4 del cierre de 6B, que conservaba los puertos como atributos.
2. **Visibilidad de los conjuntos (mínimo privilegio, Ley 25.326).** Sin el permiso nuevo `ver_todos_los_conjuntos`, cada usuario ve solo los conjuntos que subió (`conjuntoDatos.idUsuario`), con sus entrenamientos y clasificaciones. Una clasificación de conjunto se ve si se ven **los dos** conjuntos que involucra: el clasificado y el del entrenamiento. Lo que no se ve responde **404**, como si no existiera, también al pedir un entrenamiento, una clasificación o una eliminación sobre eso. La migración `0003` agrega el permiso y lo asigna a **Administrador** y **Auditor**, por nombre y solo si el perfil sigue activo, igual que `0002`. Sin cambios en la eliminación: la puede hacer el dueño o un administrador (`modificar_configuracion`). Reemplaza la decisión 9 del cierre de 6B. Resultado: Administrador 16 permisos, Analista 10, Auditor 7.

## 18. Cambios del contrato 2.3.0 (24/11)

Cambios aditivos: no se quita ni se renombra nada del contrato anterior.

1. **Nombre completo del usuario.** Columna opcional `usuario.nombreCompletoUsuario` (migración `0004`): texto de 1 a 100 caracteres, sin espacios en los extremos (`ck_usuario_nombre_completo`). Depende solo de `idUsuario`, así que la 3FN no cambia. `nombreUsuario` sigue siendo el identificador para iniciar sesión.
   - Lo edita un administrador en Usuarios (`POST`/`PATCH /api/users`, campo `full_name`) o el propio usuario en Mi cuenta (`PATCH /api/auth/me`, operación nueva).
   - Cada cambio queda en `registroEvento` como `modificacion_usuario`, con el antes y el después. Si lo cambió el propio usuario, se marca con `propio: true`.
   - El menú de usuario muestra el nombre completo si existe y, si no, el nombre de usuario.
2. **Historial.**
   - **Filtro de desacuerdos:** `disagreement=true|false` en `GET /api/history` y en `/api/history/export.csv`. Se resuelve en SQL: hay desacuerdo cuando los modelos que ya respondieron predijeron más de una clase distinta.
   - **Conteos exactos:** `GET /api/history/summary` (operación nueva) devuelve, para los mismos filtros, el total, los que tienen la etiqueta real conocida (flujos de prueba o simulación, o con veredicto), los desacuerdos y los QSVC pendientes o en proceso.
   - **QSVC pendientes:** se cuentan solo entre las solicitudes que esos filtros dejan ver en el historial. Así no hace falta el permiso de estado del sistema.
   - No hay tablas ni columnas nuevas: los conteos se calculan al consultar.

Resultado: 63 operaciones (eran 61).


## 19. Cambios del contrato 2.4.0 (24/11): correo y recuperación de contraseña

Migración `0005`. Cambios aditivos: no se quita ni se renombra nada.

1. **Correo del usuario** (`usuario.correoUsuario`): opcional, se guarda recortado y en
   minúsculas, así que la restricción única `uq_usuario_correoUsuario` no distingue mayúsculas.
   `ck_usuario_correo`: 3–254 caracteres y la forma `nombre@dominio.ext`. Lo edita un administrador
   (Usuarios) o el propio usuario (Mi cuenta); cada cambio queda en `modificacion_usuario`.
2. **Recuperación de contraseña, como columnas de `usuario` y sin tabla nueva.** Un usuario tiene
   como máximo una recuperación vigente (un pedido nuevo reemplaza la anterior), así que los cuatro
   datos dependen solo de `idUsuario` y la 3FN no cambia: `hashTokenRecuperacionUsuario` (SHA-256
   del enlace, único porque se busca por él), `hashCodigoRecuperacionUsuario` (HMAC-SHA256 del
   código con `SESSION_SECRET`: con la base sola no se pueden probar los 10⁶ códigos),
   `fechaVencimientoRecuperacionUsuario` e `intentosRecuperacionUsuario` (0–5; al quinto código
   incorrecto se borra la recuperación). `ck_usuario_recuperacion` exige que los tres primeros estén
   todos presentes o todos ausentes. Un restablecimiento correcto los borra, desbloquea la cuenta y
   revoca todas las sesiones. **Nunca se guardan el enlace ni el código en claro**: solo viajan en el
   correo, que se arma en memoria.
3. **Límites calculados, no guardados:** 3 pedidos por cuenta y 10 por dirección IP cada 15 minutos
   se cuentan en `registroEvento` (tipo `solicitud_recuperacion`, con `idUsuario` e
   `ipRegistroEvento`, ya indexados por tipo y fecha). Guardar contadores sería un dato derivado.
4. **Envío de correos sin tabla de cola:** el correo se envía en un hilo de fondo de la API, con
   3 intentos. Una tabla de cola obligaría a guardar el código en claro hasta enviarlo, que es
   justo lo que se evita. Si la API se reinicia en medio de un envío, el usuario pide otro.
5. **`enumTipoEvento`** suma `solicitud_recuperacion`, `restablecimiento_contrasena`, `envio_correo`
   y `fallo_envio_correo` (en bloque autocommit, como `0002`). El `downgrade` reconstruye el tipo y
   se niega si el registro ya usa los valores nuevos.

Resultado: 20 tablas (sin cambios), 78 operaciones en el contrato (eran 63).

## 20. Cambios del contrato 2.5.0 (24/11): cambio obligatorio de contraseña

Migración `0006`. Cambios aditivos, salvo que el correo pasa a ser **obligatorio al crear** un
usuario desde la API (los usuarios existentes sin correo siguen funcionando; Usuarios les muestra
«Sin correo»). La columna sigue admitiendo nulos por esos usuarios.

1. **`usuario.debeCambiarContrasenaUsuario`** (boolean, no nulo, por defecto `false`): la
   contraseña la puso un administrador. Depende solo de `idUsuario` (3FN sin cambios) y no hace
   falta una tabla: es un estado actual de la cuenta, no una historia (la historia está en
   `registroEvento`).
   - Se pone en `true` cuando un administrador **crea** el usuario o le **restablece** la
     contraseña desde Usuarios.
   - Se pone en `false` cuando el usuario cambia la contraseña (pantalla «Elegí tu contraseña» o
     Mi cuenta) o la restablece **por correo** (la eligió él mismo).
   - `make create-admin` lo deja en `false`: el primer administrador elige su propia contraseña.
2. Mientras está en `true`, toda ruta salvo `GET /api/auth/me`, `POST /api/auth/password` y
   `POST /api/auth/logout` responde **403** con `{"detail": …, "code":
   "cambio_contrasena_requerido"}` (la misma dependencia `require_session` de todas las rutas; cada
   rechazo queda en `acceso_denegado`). La contraseña nueva tiene que cumplir la política y ser
   distinta de la actual; al cambiarla se revocan las demás sesiones.
3. **`enumTipoEvento`** suma `cambio_contrasena_obligatorio` (en bloque autocommit). El
   `downgrade` reconstruye el tipo y se niega si el registro ya lo usa.

Resultado: 20 tablas (sin cambios), 78 operaciones (sin cambios; cambian `Me`, `UserOut`,
`UserCreate` y `ErrorOut`).

**2.5.1 (25/11):** un administrador puede **cambiar** el correo de un usuario existente, pero **no
borrarlo** (`PATCH /api/users/{id}` con `email` nulo o vacío responde 422 si el usuario ya tiene
uno). Los usuarios que nunca tuvieron correo siguen funcionando con «Sin correo» hasta que alguien
les cargue uno; desde ese momento tampoco se puede borrar. Solo cambia la descripción del campo
`UserUpdate.email`; sin migración.

## 21. Cambios del contrato 2.6.0 (25/11): desbloqueo y cambio pendiente de los usuarios viejos

Migración `0007`. Sin tablas ni columnas nuevas (20 tablas); 79 operaciones (una nueva).

1. **`enumTipoEvento`** suma `desbloqueo_usuario` (en bloque autocommit). Lo registra
   `POST /api/users/{id}/unlock` (permiso `gestionar_usuarios`): borra `fechaFinBloqueoUsuario` y
   pone `intentosFallidosUsuario` en 0; 409 si la cuenta no está bloqueada. El detalle guarda el
   usuario, hasta cuándo estaba bloqueado y los intentos. El `downgrade` reconstruye el tipo y se
   niega si el registro ya lo usa.
2. **Datos:** `debeCambiarContrasenaUsuario = true` para los usuarios que un administrador creó
   desde Usuarios (un `alta_usuario` con actor; el primer administrador, creado con
   `make create-admin`, no tiene actor y lleva `"origen": "cli"`) y que **nunca iniciaron sesión**
   (sin sesiones ni `inicio_sesion`). La `0006` los había dejado en `false`, así que seguían con la
   contraseña del administrador. Cada usuario marcado deja un `modificacion_usuario` con
   `"origen": "migracion 0007"`. El `downgrade` no quita las marcas: no se distinguen de las que la
   aplicación puso después.
3. **Contrato:** `SimulationStart.rate` documenta que el máximo es la configuración
   `simulacion_tasa_maxima` (20 por defecto, de 1 a 50), que la API ya aplicaba y que la pantalla
   muestra.

**2.6.1 (25/11):** la regla del correo vale también para el propio usuario: en Mi cuenta
(`PATCH /api/auth/me`) se puede cambiar, pero no borrar (422 si ya tiene uno). Solo cambia la
descripción de `MeUpdate.email`; sin migración.

## 22. Cambios del contrato 3.0.0 (01/12/2026): plataforma de experimentación

Migración `0008`. Tras la revisión de la defensa, RisQit deja de presentarse como un IDS operativo
y pasa a ser una plataforma de experimentación; el experimento de la tesis es el **experimento de
referencia**. Decisiones y motivos: `docs/decisiones-replanteo.md`. Resultado: **17 tablas**
(eran 20), **66 operaciones** (eran 79).

1. **Tablas eliminadas:** `comentarioAlerta`, `alerta` y `retroalimentacion` (con sus índices), y
   los tipos que solo ellas usaban: `enumEstadoAlerta` y `enumOrigenRetroalimentacion`. Las filas
   se pierden; el `downgrade` recrea las tablas vacías.
2. **Se conservan a propósito:** el valor `simulacion` de `enumOrigenFlujo` (las solicitudes que
   creó la simulación siguen en el historial, rotuladas «Simulación en vivo (retirada)», y la
   restricción `ck_solicitud_origen` no cambia) y los valores de alertas, retroalimentación y
   simulación de `enumTipoEvento` (la auditoría es de solo agregado). La aplicación ya no los
   escribe.
3. **`configuracion`:** sale `simulacion_tasa_maxima` y entra **`entrenamientos_maximos_usuario`**
   (2 por defecto, de 1 a 20): entrenamientos en cola o en curso por usuario. `enumClaveConfiguracion`
   se reconstruye con los valores nuevos (en la misma transacción: un tipo nuevo se puede usar
   enseguida, a diferencia de `ADD VALUE`).
4. **`enumTipoEvento`** suma `rechazo_entrenamiento` (bloque autocommit): un entrenamiento rechazado
   por el cupo, con el conjunto, el motivo (`cupo_por_usuario`), el límite y los que había en curso.
   El cupo se controla con un candado de transacción por usuario (`pg_advisory_xact_lock`).
5. **`modelo.artefactoVerificadoModelo`** (boolean, `true` por defecto). `false` = registrado desde
   `results/referencia/manifiestos.json.gz` (los 112 manifiestos de la repetición 0, versionados)
   porque falta la carpeta en `/artifacts`: el Panel lo muestra, pero no se carga ni se activa para
   clasificar. Cuando el artefacto aparece, el escaneo verifica sus dos SHA-256 contra
   `manifiestoModelo` (el ya registrado) y lo pasa a `true`; si no coinciden, `rechazo_artefacto`.
   El control de montajes vacíos cuenta solo los modelos con `true`.
6. **Permisos:** se eliminan `ver_alertas`, `gestionar_alertas`, `registrar_retroalimentacion` y
   `ejecutar_simulacion` (y sus asignaciones); se agrega **`ver_todos_los_experimentos`** (los
   resultados de los entrenamientos y clasificaciones de conjuntos de todos los usuarios, con su
   dueño; nunca los conjuntos ni los resultados fila por fila). Cambian el nombre o la descripción
   de `ver_panel`, `ver_laboratorio` («Ver experimentos») y `entrenar_modelos`. **Catálogo: 13.**
7. **Perfiles (datos):** Analista → **Investigador** y Auditor → **Lector**, por nombre y solo si el
   nombre destino está libre. Sus permisos se fijan a la definición nueva (nunca se quita
   `gestionar_perfiles`, por la salvaguarda de la sección 4). Si la base ya tiene usuarios, cada
   cambio queda en la auditoría con `"origen": "migracion 0008"`.

| Perfil | Permisos | Cantidad |
|---|---|:-:|
| **Administrador** | todos | 13 |
| **Investigador** | `ver_panel`, `clasificar_flujos`, `ver_historial`, `ver_laboratorio`, `gestionar_conjuntos_datos`, `entrenar_modelos` | 6 |
| **Lector** | `ver_panel`, `ver_laboratorio`, `ver_todos_los_experimentos` | 3 |

8. **Visibilidad que cambia sin cambiar el esquema:** el historial muestra las solicitudes propias
   (todas con `ver_todos_los_experimentos`); los entrenamientos son visibles para su dueño, para
   quien ve su conjunto y para quien tiene `ver_todos_los_experimentos`.

**Contrato 3.0.0:** se quitan `/api/alerts*` (7 operaciones), `/api/simulation*` (4),
`PUT /api/history/{id}/verdict` y `/api/feedback/export.{csv,pdf}`; se agrega
`GET /api/trainings/{training_id}/results` (Panel con selector de experimento). `ClassificationOut`
pierde `verdict` y `alert`; `SystemStatus` pierde `simulation_running`; `ModelOut` suma
`artifact_verified`; `ScanOut` suma `results_only` y `verified`.

## 23. Cambios del contrato 3.1.0 (02/12/2026): autorregistro con aprobación y nombre de los entrenamientos

Migración `0009`. Los usuarios se registran solos y un administrador solo aprueba; cada instalación
elige su modo de registro. Los entrenamientos tienen un nombre que su dueño puede cambiar, para
buscarlos en el Panel y en Entrenamientos. Decisiones y motivos: `docs/decisiones-replanteo.md`
(sección «Autorregistro», 02/12). Resultado: **17 tablas** (sin tablas nuevas), **71 operaciones**
(eran 66), **14 parámetros** de configuración. Requisitos: RF-AUT-04 y RF-LAB-04
(antes RF-LAB-06; `docs/TRAZABILIDAD.md`, sección 3g).

1. **`enumEstadoUsuario`** (nuevo): `pendiente`, `activo`, `rechazado`.
2. **`usuario`** suma tres columnas:

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `estadoUsuario` | enumEstadoUsuario | ✓ | `activo` (toda cuenta existente o creada por un administrador sigue igual) |
| `motivoRegistroUsuario` | text |  | «¿Para qué vas a usar la plataforma?»; 1 a 500 caracteres, sin espacios en los extremos; solo en cuentas autorregistradas |
| `motivoRechazoUsuario` | text |  | nota opcional de quien rechaza; 1 a 500 caracteres; solo si `estadoUsuario = 'rechazado'` |

   - `ck_usuario_estado`: `estadoUsuario = 'activo' OR NOT activoUsuario`. `activoUsuario` conserva su
     significado (el interruptor del administrador); una cuenta pendiente o rechazada nunca está
     activa, así que no inicia sesión, no recupera la contraseña y no cuenta para la salvaguarda del
     último gestor de perfiles (sección 4), sin tocar ninguna de esas consultas.
   - `ck_usuario_pendiente_motivo`: una cuenta pendiente tiene motivo de registro.
   - `ck_usuario_motivo_registro` y `ck_usuario_motivo_rechazo`: largos y espacios.
   - **Por qué una columna de estado y no reutilizar `activoUsuario`:** «pendiente», «rechazada» y
     «desactivada por un administrador» son situaciones distintas (mensajes distintos al iniciar
     sesión, pestañas distintas, la aprobación solo aplica a las dos primeras). Con un solo booleano
     no se distinguen. El perfil de una cuenta pendiente es provisorio (Investigador, o el perfil con
     menos permisos si no existe) y no da nada mientras la cuenta no esté activa; quien aprueba elige
     el definitivo.
   - **3FN:** todo depende de `idUsuario`. Quién aprobó o rechazó y cuándo está en la auditoría (no
     se duplica en columnas); la fecha de la solicitud es `fechaAltaUsuario`.
3. **`entrenamiento.nombreEntrenamiento`** (text, no nulo, `ck_entrenamiento_nombre`: 1 a 120
   caracteres, sin espacios en los extremos). La migración lo completa para los entrenamientos
   existentes con «nombre del conjunto (hasta 98 caracteres) · DD/MM/AAAA HH:MM» en hora de
   Argentina, la misma regla que usa el servicio para los nuevos. No es único: dos entrenamientos
   pueden llamarse igual (el número los distingue).
4. **`configuracion`:** **`registro_usuarios`** = `"con_aprobacion"` (también `"abierto"` o
   `"cerrado"`). Es el primer parámetro cuyo valor JSONB es un texto y no un número; el servicio lo
   valida contra los tres valores. `enumClaveConfiguracion` suma el valor con `ADD VALUE` en un bloque
   autocommit (antes de insertar la fila).
5. **`enumTipoEvento`** suma `solicitud_registro` (cada intento, con `exito`, `motivo` si falló y el
   `estado` de la cuenta si se creó), `aprobacion_registro` (perfil asignado y estado anterior),
   `rechazo_registro` (motivo, si lo hay) y `modificacion_entrenamiento` (nombre antes y después).
   El límite de 10 intentos por IP cada 15 minutos se calcula sobre `solicitud_registro`, como la
   recuperación de contraseña (sin columnas nuevas).
6. **`downgrade`:** se niega si la auditoría ya usa alguno de los 4 eventos o si hay cuentas
   pendientes o rechazadas; si no, quita las columnas, el parámetro y los valores de los enums.

**Contrato 3.1.0:** `GET /api/auth/registration` (público: el modo) y `POST /api/auth/register`
(público; 403 si está cerrado, 409 nombre o correo en uso, 422, 429); `POST /api/users/{id}/approve`
(perfil opcional, Investigador por defecto) y `POST /api/users/{id}/reject` (motivo opcional), con
`gestionar_usuarios`; `PATCH /api/trainings/{id}` (nombre, solo el dueño). `POST /api/auth/login`
responde **403** con `code` = `cuenta_pendiente` o `cuenta_rechazada` solo con la contraseña correcta
(con una incorrecta, el 401 genérico de siempre). `UserOut` suma `state`, `registration_reason` y
`rejection_reason`; `TrainingOut` suma `name` y `user_id`; `GET /api/trainings` acepta `q` (nombre,
sin distinguir mayúsculas) y `user_id`; `SettingChange.value` acepta un entero o un texto.

## 24. Cambios del contrato 3.2.0 (02/12/2026): «Continuar con Google» y recorrido guiado

Migración `0010`. Inicio de sesión opcional con Google (OpenID Connect) y un recorrido guiado en el
primer ingreso. Decisiones y motivos: `docs/decisiones-replanteo.md` (sección «Google y
recorrido», D21 a D32). Resultado: **17 tablas** (sin tablas nuevas), **76 operaciones** (eran 71),
14 parámetros. Requisitos: RF-AUT-05 y RF-AYU-01 (`docs/TRAZABILIDAD.md`, sección 3h).

1. **`usuario`** suma dos columnas y cambia una:

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `sujetoGoogleUsuario` | text |  | UNIQUE (`uq_usuario_sujetoGoogleUsuario`); el `sub` del token de identidad de Google (estable para la cuenta de Google; el correo puede cambiar); 1 a 255 caracteres (`ck_usuario_sujeto_google`) |
| `fechaRecorridoUsuario` | timestamptz |  | cuándo terminó (o salteó) el recorrido guiado; NULL: la interfaz ofrece la bienvenida al entrar. Las cuentas existentes empiezan en NULL |
| `hashContrasenaUsuario` | text | ~~✓~~ | **ahora admite NULL**: una cuenta creada con Google no tiene contraseña local |

   - `ck_usuario_credencial`: `hashContrasenaUsuario IS NOT NULL OR sujetoGoogleUsuario IS NOT
     NULL`. Toda cuenta tiene al menos una forma de entrar. Una cuenta vinculada tiene las dos.
   - **Por qué el `sub` y no el correo:** Google garantiza que `sub` no cambia ni se reasigna; el
     correo sí puede cambiar. El correo de la cuenta sigue en `correoUsuario` (verificado por Google
     al crearla).
   - **Lo que no se guarda:** los tokens de Google (no se llama a ninguna API de Google después del
     inicio de sesión), el `state`, el `nonce` y el verificador PKCE (viven 10 minutos en una cookie
     firmada del navegador), ni la identidad que espera la contraseña o el motivo (15 minutos, otra
     cookie firmada). Por eso no hace falta ninguna tabla nueva.
   - **3FN:** las dos columnas dependen solo de `idUsuario`. Cuándo se vinculó y desde dónde entra
     cada vez están en la auditoría.
2. **`enumTipoEvento`** suma `inicio_sesion_google` (sesión abierta con Google; detalle: correo) y
   `vinculacion_google` (cuenta existente vinculada después de iniciar sesión con su contraseña). Los
   fallidos van a `inicio_sesion_fallido` con `"metodo": "google"` y el motivo (`estado_invalido`,
   `id_token_invalido:…`, `correo_no_verificado`, `pendiente_aprobacion`, `vinculacion_pendiente`,
   …); las cuentas nuevas, a `solicitud_registro` con `"metodo": "google"`.
3. **`downgrade`:** se niega si la auditoría ya tiene alguno de los dos eventos o si hay cuentas sin
   contraseña local; si no, quita las columnas, vuelve `hashContrasenaUsuario` a NOT NULL y
   reconstruye `enumTipoEvento`.

**Contrato 3.2.0:** `GET /api/auth/google/start` (302 a Google; 404 si no está configurado),
`GET /api/auth/google/callback` (303 a la interfaz), `GET /api/auth/google/pending` (la identidad que
espera en este navegador) y `POST /api/auth/google/register` (solo el motivo), todas públicas;
`PUT /api/auth/me/tour` (`completed`). `RegistrationInfo` suma `google`; `Me` suma `has_password`,
`google` y `tour_completed`; `UserOut` suma `google` y `has_password`. Una cuenta sin contraseña
local recibe 400 en `POST /api/auth/password` y 422 en `POST /api/users/{id}/recovery`; la
recuperación pública no le envía nada (`motivo: sin_contrasena_local`).

## 25. Cambios del contrato 4.0.0 (03/12/2026): nombre y apellido, usuario asignado e inicio con el correo

Migración `0011`. El nombre de usuario ya no lo elige la persona: lo asigna RisQit a partir del
apellido y del nombre. Por eso hacen falta por separado. Decisiones y motivos:
`docs/decisiones-replanteo.md` (sección «Correcciones del 03/12», D33 a D44). Resultado:
**17 tablas** (sin tablas nuevas), **78 operaciones** (eran 76), 14 parámetros. Requisitos:
RF-AUT-01, RF-AUT-04, RF-AUT-05, RF-USR-01 y RF-USR-02 (`docs/TRAZABILIDAD.md`, sección 3i).

1. **`usuario`**: `nombresUsuario` y `apellidosUsuario` reemplazan a `nombreCompletoUsuario`.

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `nombresUsuario` | text |  | `ck_usuario_nombres`: 1 a 100 caracteres, sin espacios en los extremos |
| `apellidosUsuario` | text |  | `ck_usuario_apellidos`: ídem |
| ~~`nombreCompletoUsuario`~~ | | | **se elimina** junto con `ck_usuario_nombre_completo` |

   - **3FN:** el nombre completo («Nombres Apellidos») se deriva de las dos columnas y ya no se
     guarda. Las dos dependen solo de `idUsuario`.
   - **Por qué admiten NULL:** solo por las cuentas anteriores a `0011`. Toda cuenta nueva
     (formulario, Google o alta por un administrador) exige las dos y el servicio no deja
     borrarlas. Una restricción NOT NULL obligaría a inventar un nombre para las cuentas viejas.
   - **Migración de los datos:** el nombre completo se separa en el primer espacio. La primera
     palabra queda como nombre y el resto como apellido(s): «Ana Pérez» queda «Ana» / «Pérez». No
     hay forma segura de distinguir un segundo nombre de un primer apellido; se corrige en «Mi
     cuenta» o en «Usuarios». Un nombre de una sola palabra queda como nombre, sin apellido. Una
     cuenta sin nombre queda con las dos columnas vacías. En esos casos la interfaz pide lo que
     falta en el próximo ingreso, en un diálogo que no se puede cerrar sin completarlo
     (`Me.name_missing`).
   - **`nombreUsuario` no cambia:** las cuentas existentes conservan el suyo. La regla nueva se
     aplica a las cuentas que se crean desde ahora.
2. **`downgrade`:** reconstruye `nombreCompletoUsuario` con `concat_ws(' ', nombres, apellidos)`
   (NULL si las dos están vacías) y su restricción, y quita las dos columnas.

**Contrato 4.0.0** (mayor: cambia el cuerpo de `POST /api/auth/register`):

- `POST /api/auth/register` pide `given_names`, `surnames`, `email`, `password` y `reason`; ya
  **no** recibe `username`. RisQit lo asigna al registrar y lo reserva. En el modo «abierto» la
  respuesta lo trae en `username`.
- `POST /api/auth/login`: `username` acepta el **nombre de usuario o el correo** (hasta 320
  caracteres). El mensaje genérico, los 5 intentos y los 15 minutos de bloqueo son los mismos y se
  cuentan por cuenta, se entre con uno o con otro.
- `POST /api/auth/google/register` pide además `given_names` y `surnames`. Vienen de
  `given_name` / `family_name` del perfil de Google y se pueden corregir.
  `GET /api/auth/google/pending` los devuelve.
- `POST /api/users` pide `given_names` y `surnames`; `PATCH /api/users/{id}` y
  `PATCH /api/auth/me` los cambian uno por uno, sin poder borrarlos (422). `UserOut` y `Me` suman
  `given_names`, `surnames` y el derivado `full_name`; `Me` suma `name_missing`.
- `POST /api/users/{id}/approve` acepta `username` opcional: el que propone la regla, editado por
  quien aprueba. Si falta, queda el reservado. Devuelve 409 si está en uso y 422 si no cumple el
  formato. Se audita el anterior en `nombreUsuarioAnterior`.
- **Nuevas** (permiso `gestionar_usuarios`): `GET /api/users/username-suggestion` (`given_names`,
  `surnames`, `exclude_id`), con la propuesta de la regla, y `GET /api/users/username-check`
  (`username`, `exclude_id`), que devuelve `ok` y el motivo. Las usa el control en vivo de la
  interfaz.


## 26. Cambios del contrato 5.0.0 (09/12/2026): sistema de detección de intrusiones

Migración `0012` (`0012_intrusion_detection_system.py`). RisQit deja de ser una plataforma de
experimentación y pasa a ser un **IDS de red** según NIST SP 800-94: sensor (tráfico simulado),
motor de detección (los tres modelos multiclase activos), base de datos (alertas, veredictos,
auditoría) y consola. Las migraciones anteriores no se editan. Resultado: **21 tablas** (4 nuevas;
las del laboratorio y las columnas de Google y del autorregistro quedan **sin uso**, para no perder
datos de instalaciones existentes), **61 operaciones** (eran 78), **8 parámetros** (eran 14),
**11 permisos**.

1. **Tipos enumerados.**
   - `enumOrigenFlujo` suma `sensor` (los flujos del tráfico simulado).
   - Nuevos `enumSeveridad` (`critica`, `alta`, `media`, `baja`) y `enumEstadoAlerta` (`nueva`,
     `en_revision`, `confirmada`, `falso_positivo`, `cerrada`).
   - `enumClaveConfiguracion` se reconstruye: salen los siete `conjunto_*`,
     `entrenamientos_maximos_usuario` y `registro_usuarios` (y sus filas); entran
     `simulacion_tasa_maxima` (5), `alerta_ventana_agrupacion_min` (5),
     `notificacion_severidad_minima` (`alta`), `notificacion_ventana_min` (5) y
     `notificacion_correos_maximos_hora` (12). Quedan `lote_tamano_maximo_mb`,
     `lote_filas_maximas_qsvc` y `entrenamiento_tiempo_maximo_min`.
2. **Permisos y perfiles.** Salen `ver_laboratorio`, `gestionar_conjuntos_datos`,
   `entrenar_modelos`, `ver_todos_los_conjuntos` y `ver_todos_los_experimentos` (con sus filas de
   `perfilPermiso`); entran `ver_alertas`, `gestionar_alertas` y `controlar_simulacion`.
   Investigador → **Analista** {`ver_panel`, `ver_alertas`, `gestionar_alertas`,
   `clasificar_flujos`, `ver_historial`, `ver_estado_sistema`}; Lector → **Auditor** {`ver_panel`,
   `ver_alertas`, `ver_historial`, `ver_auditoria`, `ver_estado_sistema`}; **Administrador**, los 11.
   Si la instalación ya tiene usuarios, cada cambio queda en la auditoría con
   `"origen": "migracion 0012"`.
3. **`solicitud`** (cada flujo del sensor es una solicitud de origen `sensor`, multiclase):

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `codigoFlujoSolicitud` | bigint |  | `flow_id` del tráfico simulado; índice parcial `ix_solicitud_codigoFlujoSolicitud` |
| `ipOrigenSolicitud` | inet |  | IP sintética (198.51.100.0/24 o 203.0.113.0/24) |
| `ipDestinoSolicitud` | inet |  | IP sintética (192.0.2.0/24) |
| `puertoDestinoSolicitud` | integer |  | `ck_solicitud_puerto`: 0 a 65535; solo si la fuente lo trae |
| `protocoloSolicitud` | text |  | `ck_solicitud_protocolo`: 1 a 16 caracteres; solo si la fuente lo trae |

   `ck_solicitud_origen` suma la rama `sensor` (código de flujo e IPs obligatorios, sin flujo de
   prueba ni lote) y `ck_solicitud_red` exige que las columnas de red solo aparezcan en `sensor`.
   La etiqueta del conjunto de datos se guarda en `etiquetaRealSolicitud` solo para la evaluación
   en vivo (incremento 11); la API nunca la devuelve para los flujos del sensor y nunca decide una
   alerta.
4. **`usuario.notificacionesUsuario`** boolean NOT NULL, por defecto `false`: si recibe los
   resúmenes de alertas por correo (solo con `gestionar_alertas` y correo cargado; lo controla el
   servicio).
5. **`alerta`** (nueva):

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idAlerta` | serial | ✓ | PK |
| `idSolicitud` | integer | ✓ | FK `solicitud`, único, `ON DELETE CASCADE`: el flujo que la originó |
| `idUsuario` | integer |  | FK `usuario`: a quién está asignada |
| `ipOrigenAlerta` | inet | ✓ | origen simulado (clave de agrupación) |
| `familiaAlerta` | `enumClaseTrafico` | ✓ | `ck_alerta_familia`: una familia de ataque (nunca Benigno ni Ataque) |
| `severidadAlerta` | `enumSeveridad` | ✓ | la mayor de sus flujos |
| `estadoAlerta` | `enumEstadoAlerta` | ✓ | `nueva` |
| `ocurrenciasAlerta` | integer | ✓ | 1; `ck_alerta_ocurrencias` ≥ 1 |
| `fechaCreacionAlerta` | timestamptz | ✓ | `now()` |
| `fechaUltimaAlerta` | timestamptz | ✓ | `now()`; `ck_alerta_ultima` ≥ creación |
| `fechaCierreAlerta` | timestamptz |  | `ck_alerta_cierre`: solo y siempre con `cerrada` |
| `fechaNotificacionAlerta` | timestamptz |  | cuándo entró en un resumen por correo |

   Índices: `(estadoAlerta, fechaCreacionAlerta)`, agrupación `(ipOrigenAlerta, familiaAlerta,
   fechaUltimaAlerta)` parcial sobre `nueva`/`en_revision`, `idUsuario` y notificación pendiente.
6. **`alertaSolicitud`** (nueva): cada ocurrencia. `idAlertaSolicitud` PK, `idAlerta` FK
   (`CASCADE`), `idSolicitud` FK único (un flujo pertenece a una sola alerta),
   `severidadAlertaSolicitud`, `fechaAlertaSolicitud`.
7. **`veredicto`** (nuevo): `idVeredicto` PK, `idAlerta` FK único (`CASCADE`), `idUsuario` FK,
   `claseVeredicto` (`enumClaseTrafico`, distinta de `Ataque`), `comentarioVeredicto` (≤ 2000),
   `fechaVeredicto`. Es el ejemplo etiquetado que usará el reentrenamiento (incremento 9).
8. **`notificacion`** (nueva): cada resumen enviado, para el límite por hora.
   `idNotificacion` PK, `fechaNotificacion`, `alertasNotificacion`, `destinatariosNotificacion`,
   `enviadosNotificacion` (sin direcciones ni contenido).
9. **`downgrade`:** vuelve a `0011` completo; se niega si hay solicitudes de origen `sensor`.

**3FN.** La severidad y la familia de la alerta se derivan de sus flujos pero se guardan porque
cambian con la regla de agrupación y con la respuesta tardía del QSVC: son el estado del caso, no
una vista. Cada ocurrencia guarda su propia severidad. El historial de la alerta no se duplica: es
la auditoría (`cambio_estado_alerta`, `asignacion_alerta`, `retroalimentacion`, con `idAlerta`).

## 27. Contrato 5.0.0, fase 2 (09/12/2026): reentrenamiento con veredictos

Migración `0013` (`0013_retraining.py`). **22 tablas**, **63 operaciones** (`GET` y
`POST /api/retraining`; con el ítem 10, **64**: `GET /api/models/evolution`; con el ítem 11, **65**: `GET /api/live-evaluation`, sin cambios de esquema: usa `solicitud.etiquetaRealSolicitud`, que solo se lee ahí). El contrato sigue siendo 5.0.0 (decisión de la autora: las dos fases van
en la misma versión).

1. **Nueva tabla `reentrenamiento`** (cola del `trainer`, como `entrenamiento`):

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idReentrenamiento` | bigint | ✓ | identidad |
| `idUsuario` | bigint | ✓ | FK `usuario` (RESTRICT): el administrador que lo lanzó |
| `estadoReentrenamiento` | `enumEstadoTrabajo` | ✓ | `pendiente`; `ck_reentrenamiento_estado` (fechas y error según el estado) |
| `soloClasicosReentrenamiento` | boolean | ✓ | `false`; `true` = Random Forest y XGBoost, sin el QSVC |
| `veredictosReentrenamiento` | integer | ✓ | veredictos al lanzarlo (≥ 20, lo exige el servicio) |
| `flujosVeredictoReentrenamiento` | integer | ✓ | flujos de esas alertas (≥ veredictos) |
| `filasBaseReentrenamiento` | integer |  | filas de la submuestra de referencia |
| `condicionReentrenamiento` | text | ✓ | condición de los modelos activos, `multiclass_nNNNN_pNN` |
| `estimacionSegundosReentrenamiento` | double |  | estimación mostrada al lanzarlo (> 0) |
| `intentosReentrenamiento` | smallint | ✓ | 0 a 1 (un solo intento) |
| `errorReentrenamiento` | text |  | motivo del fallo |
| `fechaCreacionReentrenamiento` · `fechaInicioReentrenamiento` · `fechaFinReentrenamiento` | timestamptz |  | creación NN `now()` |

   Índice parcial `ix_reentrenamiento_cola` (pendientes y en proceso).

2. **`modelo`**:

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idReentrenamiento` | bigint |  | FK `reentrenamiento` (RESTRICT); NULL = experimento de referencia (versión 1) |
| `fechaActivacionModelo` | timestamptz |  | primera activación; NULL = «no activada». La migración la pone en los activos. `ck_modelo_activacion`: un modelo activo la tiene |

   La ruta de un modelo reentrenado empieza con `lab:` (`lab:reentrenamientos/<id>/<algoritmo>`):
   vive en el volumen `lab`, nunca en `/artifacts` (solo lectura). Se verifica el SHA-256 del
   joblib y de las predicciones antes de cargarlo, igual que los de referencia.

3. **Auditoría** (sin tipos nuevos): `alta_entrenamiento` y `fin_entrenamiento` (retirados con el
   laboratorio) registran el lanzamiento y el fin, con `idReentrenamiento` en el detalle;
   `cambio_modelo_activo` suma `"reversion": true` cuando se vuelve a activar una versión que ya
   estuvo activa.

## 28. Contrato 5.0.0, fase 2 (10/12/2026): retención de alertas

Migración `0014` (`0014_alert_retention.py`). Sin tablas ni operaciones nuevas (**22 tablas**,
**65 operaciones**, **10 parámetros**).

1. **`enumClaveConfiguracion`** suma `alerta_retencion_dias` (365; de 0 a 3650; 0 = sin límite) y
   `alerta_retencion_accion` (`anonimizar` por defecto, o `eliminar`), con sus filas en
   `configuracion`.
2. **`enumTipoEvento`** suma `retencion_alertas` (detalle: acción, días, alertas y flujos).
3. **`alerta`**:

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `fechaAnonimizacionAlerta` | timestamptz |  | cuándo la anonimizó la retención; `ck_alerta_anonimizacion`: solo en alertas `cerrada` |

   Anonimizar: `alerta.ipOrigenAlerta` y `solicitud.ipOrigenSolicitud` / `ipDestinoSolicitud`
   pasan a `0.0.0.0`, `alerta.idUsuario` y `veredicto.comentarioVeredicto` a NULL. Eliminar: se
   borran las `solicitud` de la alerta y, en cascada, la alerta, `alertaSolicitud`, `veredicto` y
   `clasificacion`. La bajada no puede quitar los valores agregados a los tipos enumerados
   (PostgreSQL no lo permite); quita las filas y la columna.

## 29. Contrato 5.0.0 (10/12/2026): eliminación de las tablas del laboratorio

Migración `0015` (`0015_drop_lab_tables.py`). El laboratorio se retiró en `0012`, que conservó sus
tablas sin uso para no perder filas. `0015` las elimina junto con lo que solo ellas usaban:

| Se elimina | Detalle |
|---|---|
| Tablas | `clasificacionConjunto`, `modeloEntrenado`, `entrenamiento`, `claseConjunto` y `conjuntoDatos` (51 columnas), con sus índices, restricciones y secuencias de identidad (secciones 11.1 a 11.5) |
| Tipos enumerados | `enumPropositoConjunto` y `enumMotivoEliminacion` |

**Se conservan:**
- `enumEstadoTrabajo`, porque lo usan `clasificacion` y `reentrenamiento`.
- `enumTipoModelo`, que usa `modelo`.
- Los valores de `enumTipoEvento` sobre conjuntos y entrenamientos, porque el registro de auditoría es de solo inserción y puede tener eventos viejos (PostgreSQL no permite quitar valores de un enum).
- El volumen `lab`, donde el reentrenamiento guarda sus modelos (rutas `lab:`). `0015` no toca sus archivos: los de conjuntos y modelos de usuario del laboratorio quedan huérfanos en `/lab/conjuntos`, `/lab/modelos` y `/lab/resultados`.

**Las filas de esas tablas se pierden.** La bajada a `0014` recrea las tablas vacías, con exactamente las columnas, restricciones e índices que tenían (lo verifica `test_0015_…`).

Código que se quitó con las tablas:
- Las clases ORM `Dataset`, `DatasetClass`, `Training`, `TrainedModel` y `DatasetClassification`.
- Las colas `entrenamiento` y `clasificacion_conjunto` del trainer.
- Las mismas colas en `GET /api/system/status`, que ahora informa `clasificacion_qsvc` y `reentrenamiento`. El esquema de la respuesta es un diccionario, así que el contrato no cambia.
- El tramo del laboratorio de `make smoke-real`.

Resultado: **17 tablas, 147 columnas, 65 operaciones, 10 parámetros**. Diagrama: `docs/figuras-tesis/modelo-datos-*` (regenerado sobre `0015`).

