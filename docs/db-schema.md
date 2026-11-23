# Esquema de la base de datos — propuesta (incrementos 4–6)

**Fecha:** 23/11/2026 · **Estado:** propuesta, **pendiente de revisión**. No hay migración escrita; nada de esto está implementado.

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
| Fechas | `timestamptz` (UTC). |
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
| `enumTarea` | `binaria`, `multiclase` | `modelo`, `flujo`. El registro traduce `binary`/`multiclass` de los manifiestos. |
| `enumTipoModelo` | `rf`, `xgb`, `qsvc`, `svm` | `modelo`. Son los mismos códigos del campo `algorithm` de los manifiestos; los rótulos ("QSVC (simulado)", "SVM clásico (control)") salen de `display_name`. |
| `enumClase` | `Benigno`, `Ataque`, `DoS`, `DDoS`, `PortScan`, `FuerzaBruta`, `Web`, `Botnet` | Clase real y clase predicha. Incluye las 6 familias de ataque y las 2 clases binarias, escritas igual que en `schema.json` y los artefactos (sin traducción). Es la "familia de ataque" pedida; va en un solo tipo porque la misma columna guarda la clase de las dos tareas. Infiltración y Heartbleed quedan afuera: ninguna tarea las usa. |
| `enumOrigenFlujo` | `prueba`, `manual`, `lote` | `flujo`. |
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
| `creadoPerfil` | timestamptz | ✓ | `now()` |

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
| `hashContrasenaUsuario` | text | ✓ | Cadena PHC de Argon2id (incluye sal y parámetros) |
| `activoUsuario` | boolean | ✓ | `true` |
| `intentosFallidosUsuario` | smallint | ✓ | `0`; `ck`: ≥ 0 |
| `bloqueadoHastaUsuario` | timestamptz |  | `NULL` = sin bloqueo |
| `creadoUsuario` | timestamptz | ✓ | `now()` |

- Índice `ix_usuario_idPerfil`.
- **Un perfil por usuario.** Contador de fallos y bloqueo como columnas (no hay tabla de intentos): el 5.º fallo consecutivo pone `bloqueadoHastaUsuario = now() + 15 min` y el contador en 0; un inicio correcto lo vuelve a 0.
- **No se borran:** se desactivan (las FK de `sesion`, `flujo` y `registroEvento` lo impiden igual). Desactivar revoca sus sesiones en la misma transacción.
- **3FN:** todo depende de `idUsuario`; `nombreUsuario` es clave candidata. Los permisos no se copian acá: se obtienen por `idPerfil`.

### 3.5 `sesion`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idSesion` | bigint | ✓ | **PK** |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `ON DELETE CASCADE` |
| `hashTokenSesion` | char(64) | ✓ | **UQ**; `ck`: `^[0-9a-f]{64}$` — SHA-256 del token aleatorio de 32 bytes. El token viaja solo en la cookie firmada. |
| `creadaSesion` | timestamptz | ✓ | `now()` |
| `ultimaActividadSesion` | timestamptz | ✓ | `now()`; `ck`: ≥ `creadaSesion` |
| `revocadaSesion` | timestamptz |  | `NULL` = vigente (salvo inactividad) |

- Índice parcial `ix_sesion_idUsuario_vigente` sobre (`idUsuario`) `WHERE "revocadaSesion" IS NULL` (revocar todas al desactivar un usuario o cambiar la contraseña).
- **El vencimiento no se guarda:** es `ultimaActividadSesion + 30 min`, se calcula en cada pedido. Guardarlo sería un dato derivado.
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
| `registradoModelo` | timestamptz | ✓ | `now()` |

- **Índice único parcial** `uq_modelo_activo` sobre (`tipoModelo`, `tareaModelo`) `WHERE "activoModelo"`: a lo sumo un modelo activo por algoritmo y tarea. Reemplaza a la tabla `modelo_activo` sin perder la integridad referencial (el "activo" es una fila real de `modelo`). El cambio es una transacción: primero se apaga el anterior, después se prende el nuevo, después se cambia la memoria (si la transacción falla, la memoria no se toca).
- Índice `ix_modelo_condicion` (`tareaModelo`, `tamanoModelo`, `proporcionAtaqueModelo`) para los filtros del tablero.
- `hashModelo` es la **referencia de confianza** desde el registro: cada carga posterior del joblib (API o trabajador) verifica contra este valor, no contra el manifiesto, antes de `joblib.load`. Un artefacto cuya huella no coincide con su manifiesto en el escaneo no se registra: queda un evento `rechazo_artefacto`.
- **No se borran** (los `clasificacion` los referencian).
- **3FN, con una desnormalización deliberada:** `tipoModelo`, `tareaModelo`, `tamanoModelo` y `proporcionAtaqueModelo` también están dentro de `manifiestoModelo`. Se extraen para tener restricciones (el índice único parcial), índices y filtros sin abrir el JSON. No hay anomalía de actualización posible: el manifiesto es inmutable una vez registrado y las columnas se escriben una sola vez, en la misma inserción. La condición (`binary_n0250_p05`) **no** se guarda: se deriva de tarea + tamaño + proporción.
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
- **De dónde sale:** `validacion_cruzada` y `prueba` del manifiesto (r = 0, el modelo que la aplicación usa); `prueba_repeticiones` de `results/resumen_grilla_f1.csv` y `results/resumen_grilla_tiempos.csv` (media ± desvío entre las 5 repeticiones, las cifras de la tesis). **Esto requiere montar `./results` de solo lectura en `api`** (pregunta 4).
- **3FN, con una desnormalización deliberada:** las filas `validacion_cruzada` y `prueba` repiten valores que ya están en `manifiestoModelo`. Es una copia derivada, escrita una sola vez en el escaneo (en la misma transacción que el `modelo`), para que el tablero filtre, ordene y arme las curvas con SQL. Dentro de la tabla no hay dependencias transitivas: valor, desvío y cantidad dependen de la clave completa.

### 3.8 `flujo`

Un flujo **enviado a clasificar**: cada pedido crea una fila (un flujo de prueba clasificado dos veces genera dos filas). Es la cabecera del pedido: quién, cuándo, qué tarea y con qué datos.

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idFlujo` | bigint | ✓ | **PK** |
| `idUsuario` | bigint | ✓ | **FK** → `usuario` `ON DELETE RESTRICT` |
| `origenFlujo` | enumOrigenFlujo | ✓ | |
| `tareaFlujo` | enumTarea | ✓ | |
| `recibidoFlujo` | timestamptz | ✓ | `now()` |
| `codigoPruebaFlujo` | bigint |  | `flow_id` del conjunto de prueba común (solo `prueba`) |
| `etiquetaRealFlujo` | enumClase |  | Clase real del flujo de prueba en esa tarea (solo `prueba`) |
| `atributosFlujo` | jsonb |  | Los 68 atributos (solo `manual` y `lote`); `ck`: `jsonb_typeof = 'object'` |
| `loteFlujo` | uuid |  | Agrupa las filas de un mismo archivo (solo `lote`) |

- `ck` por origen: `prueba` ⇒ `codigoPruebaFlujo` y `etiquetaRealFlujo` con valor, `atributosFlujo` y `loteFlujo` nulos; `manual` ⇒ `atributosFlujo` con valor, los otros tres nulos; `lote` ⇒ `atributosFlujo` y `loteFlujo` con valor, los otros dos nulos.
- `ck` de coherencia: en `binaria`, `etiquetaRealFlujo` ∈ {`Benigno`, `Ataque`}; en `multiclase`, ≠ `Ataque`.
- Índices del historial: `ix_flujo_recibidoFlujo` (`recibidoFlujo` DESC) para el período; `ix_flujo_origen_recibido` (`origenFlujo`, `recibidoFlujo` DESC) para origen + período; `ix_flujo_idUsuario`; parcial `ix_flujo_loteFlujo` `WHERE "loteFlujo" IS NOT NULL`.
- **Atributos como `jsonb`, no como 68 columnas:**
  1. El esquema de atributos ya tiene dueño: `data/processed/schema.json` (nombres, orden y tipos), que el validador usa antes de insertar. 68 columnas lo duplicarían en la migración y cualquier cambio del preprocesamiento obligaría a migrar.
  2. Nunca se filtra ni se agrega por un atributo; se guarda para mostrar lo que se clasificó y para que el trabajador lo lea.
  3. Los flujos de prueba no guardan atributos (la aplicación no tiene las características de la prueba: no se monta `data/`), así que 68 columnas quedarían nulas en todas esas filas.
  4. `jsonb` guarda los números como `numeric` exacto: se conserva lo que pegó el usuario, sin redondeo de float.
- **Por qué no se carga el conjunto de prueba como filas de `flujo`:** la aplicación no tiene sus atributos y lo que necesita de él (`flow_id`, familia, clase real, predicción y puntaje de cada modelo) ya está en `test_predictions.parquet`, verificado por `hashPrediccionesModelo` y en memoria. `GET /api/test-flows` se sirve desde ahí. Por eso también desaparece `predicciones_prueba` (serían 10.000 × 112 ≈ 1,1 millones de filas copiadas de archivos inmutables).
- **Lotes sin tabla:** `loteFlujo` agrupa; el nombre del archivo, la cantidad de filas y las filas rechazadas van en el `detalleRegistroEvento` del evento `clasificacion_lote`; el resumen estadístico se calcula con un `GROUP BY "loteFlujo"`.
- **3FN, con una desnormalización deliberada:** `etiquetaRealFlujo` depende de (`codigoPruebaFlujo`, `tareaFlujo`), que no es clave de `flujo` (dependencia transitiva). Se guarda igual porque el conjunto de prueba es inmutable (su huella está fija desde el incremento 1), así que la copia no puede quedar desactualizada, y porque permite mostrar y filtrar el historial por clase real con SQL. El resto depende solo de `idFlujo`.

### 3.9 `clasificacion`

Una fila por **(flujo, modelo)**: el resultado de un modelo para un pedido. Es **también la cola del trabajador cuántico** (no hay tabla de cola).

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idClasificacion` | bigint | ✓ | **PK** (orden de la cola) |
| `idFlujo` | bigint | ✓ | **FK** → `flujo` `ON DELETE CASCADE` |
| `idModelo` | bigint | ✓ | **FK** → `modelo` `ON DELETE RESTRICT` |
| `estadoClasificacion` | enumEstadoClasificacion | ✓ | `pendiente` |
| `claseClasificacion` | enumClase |  | Clase predicha |
| `puntajeClasificacion` | double precision |  | Probabilidad (RF/XGB) o margen (QSVC); el rótulo sale del tipo de modelo |
| `tiempoMsClasificacion` | double precision |  | Tiempo de inferencia; `ck`: ≥ 0 |
| `intentosClasificacion` | smallint | ✓ | `0`; `ck`: entre 0 y 3 |
| `errorClasificacion` | text |  | Último error |
| `creadaClasificacion` | timestamptz | ✓ | `now()` |
| `tomadaClasificacion` | timestamptz |  | Cuándo la tomó el trabajador (`tomado_en`) |
| `terminadaClasificacion` | timestamptz |  | |

- **UQ** (`idFlujo`, `idModelo`): también es el índice para traer los resultados de un pedido (`GET /api/classifications/{id}`, historial).
- `ck` por estado: `completado` ⇒ clase, puntaje, tiempo y `terminadaClasificacion` con valor; `fallido` ⇒ `errorClasificacion` y `terminadaClasificacion` con valor; `en_proceso` ⇒ `tomadaClasificacion` con valor; `pendiente` ⇒ clase y puntaje nulos.
- **Índice de la cola** (parcial): `ix_clasificacion_cola` sobre (`estadoClasificacion`, `idClasificacion`) `WHERE "estadoClasificacion" IN ('pendiente', 'en_proceso')`. Solo contiene las filas vivas de la cola (unas pocas), así que la toma y la recuperación no recorren el historial:
  ```sql
  UPDATE "clasificacion"
     SET "estadoClasificacion" = 'en_proceso', "tomadaClasificacion" = now(),
         "intentosClasificacion" = "intentosClasificacion" + 1
   WHERE "idClasificacion" = (SELECT "idClasificacion" FROM "clasificacion"
                               WHERE "estadoClasificacion" = 'pendiente'
                               ORDER BY "idClasificacion"
                               FOR UPDATE SKIP LOCKED LIMIT 1)
  RETURNING *;
  ```
  (Lo genera SQLAlchemy, sección 1.1; está escrito para la revisión.) Recuperación al arrancar: `en_proceso` → `pendiente` si quedan intentos, si no → `fallido`.
- Índice `ix_clasificacion_modelo_clase` (`idModelo`, `claseClasificacion`) para los filtros del historial por modelo y clase.
- **Cómo se llena:** en la misma transacción que crea el `flujo`, una fila por modelo activo de la tarea. RF y XGBoost (y los tres modelos en un flujo de prueba, desde las predicciones precalculadas) se insertan directamente `completado`. El QSVC de un registro manual o de lote se inserta `pendiente`. El `idModelo` fija la versión al encolar: si el administrador cambia el modelo activo mientras la tarea espera, el trabajador usa la versión con la que se pidió. Una falla del trabajador solo toca su fila (RNF-04).
- **3FN:** todos los atributos dependen de `idClasificacion` (y de la clave candidata `idFlujo` + `idModelo`). Quién, cuándo y qué tarea están en `flujo`, no repetidos por modelo. El rótulo del puntaje no se guarda (depende del tipo de modelo).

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
- **3FN:** todos los atributos dependen de `idRegistroEvento`. `detalleRegistroEvento` es un documento opaco (una foto del evento): no se normaliza a propósito, porque debe conservar lo que pasó aunque el perfil o el usuario cambien después.

### 3.11 `configuracion`

| Columna | Tipo | NN | Por defecto / restricción |
|---|---|:---:|---|
| `idConfiguracion` | bigint | ✓ | **PK** |
| `claveConfiguracion` | enumClaveConfiguracion | ✓ | **UQ** |
| `valorConfiguracion` | jsonb | ✓ | Validado en el servicio por clave |
| `descripcionConfiguracion` | text | ✓ | |

- Siembra con valores **propuestos** (son parámetros de la aplicación, no resultados): `lote_tamano_maximo_mb` = 5 y `lote_filas_maximas_qsvc` = 100.
- **Qué no va acá:** el modelo activo (es `modelo.activoModelo`, con integridad referencial) y los parámetros de seguridad fijados por la especificación (30 min, 5 fallos, 15 min, 60 s y 3 intentos del trabajador), que quedan como constantes en el código para que nadie los pueda relajar desde la interfaz.
- Quién y cuándo cambió un valor se ve en `registroEvento` (`cambio_configuracion`, con antes/después); no se repite acá.
- **3FN:** clave-valor; `valorConfiguracion` y la descripción dependen de la clave.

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
    usuario ||--o{ flujo : "idUsuario"
    flujo ||--|{ clasificacion : "idFlujo"
    modelo ||--o{ clasificacion : "idModelo"
    modelo ||--o{ metricaModelo : "idModelo"

    perfil {
        bigint idPerfil PK
        text nombrePerfil UK
        text descripcionPerfil
        boolean activoPerfil
        timestamptz creadoPerfil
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
        text hashContrasenaUsuario
        boolean activoUsuario
        smallint intentosFallidosUsuario
        timestamptz bloqueadoHastaUsuario
        timestamptz creadoUsuario
    }
    sesion {
        bigint idSesion PK
        bigint idUsuario FK
        char hashTokenSesion UK
        timestamptz creadaSesion
        timestamptz ultimaActividadSesion
        timestamptz revocadaSesion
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
        timestamptz registradoModelo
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
    flujo {
        bigint idFlujo PK
        bigint idUsuario FK
        enumOrigenFlujo origenFlujo
        enumTarea tareaFlujo
        timestamptz recibidoFlujo
        bigint codigoPruebaFlujo
        enumClase etiquetaRealFlujo
        jsonb atributosFlujo
        uuid loteFlujo
    }
    clasificacion {
        bigint idClasificacion PK
        bigint idFlujo FK
        bigint idModelo FK
        enumEstadoClasificacion estadoClasificacion
        enumClase claseClasificacion
        double puntajeClasificacion
        double tiempoMsClasificacion
        smallint intentosClasificacion
        text errorClasificacion
        timestamptz creadaClasificacion
        timestamptz tomadaClasificacion
        timestamptz terminadaClasificacion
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

`flujo ||--|{ clasificacion`: todo flujo tiene al menos una clasificación, porque se crean en la misma transacción (lo garantiza el servicio, no una restricción). `configuracion` no se relaciona con nada.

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
| `lotes` | `flujo.loteFlujo` + evento `clasificacion_lote` | Un identificador de grupo alcanza. |
| `clasificaciones` | `flujo` | Cabecera del pedido. |
| `resultados_clasificacion` (cola) | `clasificacion` | Igual: resultado por modelo + cola. |

---

## 7. Preguntas para la revisión

1. **`clasificacion` es una fila por (flujo, modelo)**, y `flujo` es la cabecera de cada pedido. Leí "una fila por pedido y su resultado" así porque un pedido tiene un resultado por modelo y solo el del QSVC pasa por la cola. La alternativa (una fila por pedido con columnas por modelo) repite grupos de columnas y deja los campos de la cola sin sentido para RF y XGBoost. **Propuesta: esta.**
2. **El conjunto de prueba no se carga a la base** (`GET /api/test-flows` sale de `test_predictions.parquet` en memoria) y `etiquetaRealFlujo` se copia en cada pedido (desnormalización de la sección 3.8). **Propuesta: esta.**
3. **SVM clásico (control) en la aplicación:** los 28 artefactos existen. Propuesta: se registra y aparece en el tablero como columna de control con su rótulo, pero **no clasifica** (la especificación dice 3 modelos y así RNF-03 no cambia). La otra opción es que también clasifique (al instante, es rápido).
4. **Montar `./results` de solo lectura en `api`** para cargar `prueba_repeticiones` (media ± desvío entre las 5 repeticiones, las cifras de la tesis). Sin ese montaje, el tablero muestra solo r = 0, que puede diferir de lo que dice el capítulo 7. **Propuesta: montarlo.**
5. **Modelo activo inicial:** propuesta: en el primer escaneo, si un (algoritmo, tarea) no tiene activo, se activa la condición n = 4000, proporción 0,50 (la más grande y balanceada, existe en las dos tareas); después lo cambia quien tenga `modificar_configuracion`.
6. **Valores iniciales de `configuracion`** (5 MB por lote, 100 filas para el QSVC): son propuestas; confirmalos o cambialos.
