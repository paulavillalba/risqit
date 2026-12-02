# Replanteo del 01/12/2026: RisQit como plataforma de experimentación

Tras la revisión de la defensa, RisQit deja de presentarse como un IDS operativo: es una
**plataforma de experimentación de código abierto** para comparar clasificadores clásicos y
cuánticos simulados en la detección de intrusiones de red. El experimento de la tesis pasa a ser
el **experimento de referencia** y cada usuario corre sus propios experimentos en el laboratorio
(ahora «Experimentos» en la interfaz).

Este archivo registra las decisiones tomadas sin consulta (la autora no estaba disponible) y, al
final, el resumen de lo hecho y lo pendiente.

## Decisiones

### D1. Contrato OpenAPI 3.0.0 (cambio incompatible)

Quitar rutas es un cambio incompatible: el contrato pasa de 2.6.1 a **3.0.0**. Se regeneró
`docs/openapi.json` (`make openapi`) y los tipos del frontend. La pausa de revisión del contrato
(regla de trabajo) no se pudo hacer: queda para la revisión de la mañana.

- Quitadas (13 operaciones): `/api/alerts*` (7), `/api/simulation*` (4), `PUT
  /api/history/{id}/verdict` y `/api/feedback/export.{csv,pdf}` (2). Total: **79 → 66**.
- Agregada (1): `GET /api/trainings/{training_id}/results` (resultados de un entrenamiento para el
  Panel). Ver D9.
- `ClassificationOut` pierde `verdict` y `alert`; `SystemStatus` pierde `simulation_running`;
  `ModelOut` gana `artifact_verified`; `ScanOut` gana `results_only` y `verified`.

### D2. Qué se conserva de lo retirado (datos históricos)

- **`enumOrigenFlujo` conserva `simulacion`.** Las solicitudes que creó la simulación siguen en el
  historial; se muestran como «Simulación en vivo (retirada)» y el filtro de origen ya no la
  ofrece. Borrarlas habría destruido historial y resultados de clasificaciones reales.
- **`enumTipoEvento` conserva** `cambio_estado_alerta`, `asignacion_alerta`, `comentario_alerta`,
  `retroalimentacion`, `inicio_simulacion` y `fin_simulacion`: la auditoría es de solo agregado y
  puede tener eventos con esos tipos. La aplicación ya no los escribe (marcados como «legacy» en
  `app/db/enums.py`).
- Se borran sin vuelta atrás las filas de `alerta`, `comentarioAlerta` y `retroalimentacion`
  (lo pedido). La bajada de 0008 recrea las tablas **vacías**.
- `enumEstadoAlerta` y `enumOrigenRetroalimentacion` (usados solo por esas tablas) se eliminan.
- `simulacion_tasa_maxima` se elimina de `configuracion` y de `enumClaveConfiguracion` (el tipo se
  reconstruye).

### D3. Catálogo de permisos y perfiles

Se quitan `ver_alertas`, `gestionar_alertas`, `registrar_retroalimentacion` y
`ejecutar_simulacion`; se agrega **`ver_todos_los_experimentos`** (resultados de los
entrenamientos de todos los usuarios, con su dueño; nunca los conjuntos). Los códigos existentes no
se renombran (son identificadores estables); sí cambian nombre/descripción visibles de
`ver_panel`, `ver_laboratorio` («Ver experimentos») y `entrenar_modelos`.

Catálogo final (**13 permisos**):

| Código | Administrador | Investigador | Lector |
|---|:-:|:-:|:-:|
| `ver_panel` | ✓ | ✓ | ✓ |
| `clasificar_flujos` | ✓ | ✓ | |
| `ver_historial` | ✓ | ✓ | |
| `ver_laboratorio` | ✓ | ✓ | ✓ |
| `gestionar_conjuntos_datos` | ✓ | ✓ | |
| `entrenar_modelos` | ✓ | ✓ | |
| `ver_todos_los_experimentos` | ✓ | | ✓ |
| `ver_todos_los_conjuntos` | ✓ | | |
| `gestionar_usuarios` | ✓ | | |
| `gestionar_perfiles` | ✓ | | |
| `ver_auditoria` | ✓ | | |
| `modificar_configuracion` | ✓ | | |
| `ver_estado_sistema` | ✓ | | |
| **Total** | **13** | **6** | **3** |

- **Lector no tiene auditoría, estado del sistema ni historial.** El antiguo Auditor los tenía,
  pero el pedido define al Lector como «solo lectura del experimento de referencia y de los
  resultados de los experimentos»; la auditoría y el estado del sistema quedan en el grupo
  Administración. El historial de clasificaciones contiene atributos de flujos (datos), no
  métricas, así que tampoco.
- **Lector no tiene `ver_todos_los_conjuntos`** (lo tenía el Auditor desde 0003): «nunca los
  conjuntos de datos». En la API, un Lector ve entrenamientos y clasificaciones de conjuntos de
  todos (métricas, tiempos, hiperparámetros, dueño) pero recibe 404 en las fichas de conjuntos, en
  los desacuerdos fila por fila y en el CSV por fila de una clasificación. El nombre del conjunto
  sí aparece en el entrenamiento (identifica el experimento; no es un dato del conjunto).
- **«Límites de cómputo por usuario» del Administrador** = el parámetro de configuración del cupo
  (D7), que solo modifica quien tiene `modificar_configuracion`. No se creó un permiso aparte.
- **Migración de datos (0008):** Analista → Investigador y Auditor → Lector por nombre (solo si
  el nombre destino está libre; un perfil renombrado o borrado por un administrador se deja como
  está). A los tres perfiles sembrados se les fijan los permisos de la tabla, aunque un
  administrador los hubiera editado: el significado de los perfiles cambió. Excepción de
  seguridad: la migración nunca quita `gestionar_perfiles` (el disparador exige que siempre haya un
  usuario activo con ese permiso). Los usuarios existentes conservan su perfil (renombrado).
- **Auditoría de la migración:** si la base ya tiene usuarios, cada cambio de perfil queda como
  `modificacion_perfil` / `cambio_permisos_perfil` con `"origen": "migracion 0008"` (como 0007).
  En una instalación nueva no se audita (igual que las semillas de las migraciones anteriores).

### D4. Historial: cada uno ve lo suyo

«Investigador: … historial, ve sus experimentos»: el historial muestra las solicitudes propias;
con `ver_todos_los_experimentos` (Administrador) se ven las de todos. Antes todos veían todo.
`known_label` ahora cuenta solo los flujos del conjunto de prueba (ya no hay veredictos).

### D5. Rutas de la interfaz sin cambios

El grupo «Laboratorio» se llama «Experimentos» solo en textos de la interfaz (pedido: «UI text
only»): las rutas siguen bajo `/laboratorio/...` y el código de permiso sigue siendo
`ver_laboratorio`. Los títulos de los PDF/CSV del laboratorio pasaron de «Laboratorio: …» a
«Experimentos: …». «Conjuntos de datos» se muestra solo a quien sube conjuntos o ve todos (un
Lector no lo ve).

### D6. Resultados del experimento de referencia sin los artefactos (clon limpio)

- El Panel se alimenta de la base (`modelo`, `metricaModelo`), que se llenaba solo escaneando
  `./artifacts` (no versionado). Para que un clon limpio muestre el experimento de referencia se
  versiona **`results/referencia/manifiestos.json.gz`**: los 112 manifiestos de la repetición 0,
  tal cual los escribió el módulo experimental, comprimidos de forma determinista
  (**542 KiB**). `make reference-snapshot` lo regenera desde `./artifacts`.
- Al escanear, cada manifiesto sin carpeta de artefacto se registra con la nueva columna
  **`modelo.artefactoVerificadoModelo = false`** («solo resultados»). El Panel funciona igual; esos
  modelos no clasifican (motivo visible en Modelos y Estado del sistema). Cuando el artefacto
  aparece en `./artifacts`, el siguiente escaneo verifica sus dos SHA-256 **contra el manifiesto
  registrado** y marca el modelo como verificado; un artefacto alterado se rechaza y se audita.
- La comprobación de montajes vacíos (Docker Desktop + WSL) cuenta solo modelos con artefacto
  verificado, para que un clon limpio no entre en un bucle de reinicios.
- La autocomprobación (`make check`) pasa en «modo solo resultados» cuando no hay ningún
  artefacto, y lo dice; si hay artefactos, sigue exigiendo los 6 modelos activos cargados.
- Las tablas y figuras de `results/` ya estaban versionadas (4,7 MB). El tamaño agregado ahora es
  solo el del archivo de manifiestos (ver el resumen al final).
- **No se publicó nada** (ni Releases ni artefactos): el README explica cómo obtener los modelos
  (regenerarlos con `make grid` o copiarlos a `./artifacts`) y deja la distribución como decisión
  pendiente.

### D7. Cupo de entrenamientos por usuario

Nuevo parámetro `entrenamientos_maximos_usuario` (por defecto **2**, rango 1–20): entrenamientos en
cola o en curso por usuario. El que lo supera responde **409** con «Ya tenés N en cola o en curso y
el máximo por usuario es M entrenamientos. Esperá a que termine alguno para lanzar otro.» y queda
auditado con el nuevo evento **`rechazo_entrenamiento`** (detalle: conjunto, motivo, límite y en
curso). Se serializa por usuario con un candado de transacción de PostgreSQL. Se aplica a todos los
perfiles (también al Administrador). Las clasificaciones de conjuntos no tienen cupo (no se pidió).

### D8. Lo demás que se quitó

Pantallas Alertas y Simulación en vivo, la campana de alertas del encabezado, el formulario de
veredicto del historial, la columna «Veredicto» y «Severidad de la alerta» del CSV/PDF del
historial, la exportación de retroalimentación, el estado «Simulación en vivo» de Estado del
sistema, los ganchos que creaban alertas (clasificación y trabajador cuántico) y el servicio de
simulación.

### D9. Panel con selector de experimento

`GET /api/trainings/{id}/results` arma, solo con datos ya guardados (manifiestos de los modelos y
la clasificación terminada), lo que el Panel necesita: por modelo, métricas de la CV (media ±
desvío entre pliegues, también por clase), tiempos, hiperparámetros elegidos e indicadores; y, si
se clasificó con ese entrenamiento un conjunto **etiquetado**, las métricas sobre la clasificación
etiquetada **más reciente** con su matriz de confusión. Nunca incluye filas de los conjuntos.
Visibilidad: la de los entrenamientos (propios; todos con `ver_todos_los_experimentos`). La
lista de entrenamientos y este detalle aceptan también `ver_panel`, para que el selector funcione
desde el Panel.

### D10. Pruebas de punta a punta ajustadas

- Un selector de la prueba e2e del historial (`PDF de Historial`) dependía del grupo
  «Retroalimentación» del menú Exportar, que ya no existe: ahora es «PDF».
- En Firefox, el recorrido del Lector (pocas pantallas y rápidas) mostraba como error de consola
  las fuentes web cuya descarga cortaba la navegación (`NS_BINDING_ABORTED`, estado 2152398850).
  Es el mismo aborto que la prueba ya ignoraba en los pedidos fallidos: se ignora también en la
  consola, y se espera a `document.fonts.ready` en cada pantalla. Verificado 3 veces seguidas.
- `make e2e` con 2 entrenamientos por usuario: los tres navegadores corren en serie
  (`workers: 1`) y cada prueba espera a que su entrenamiento termine, así que el cupo no interfiere.

## Resumen (02/12/2026)

### Qué se hizo

1. **Alertas, veredictos y simulación en vivo, eliminados:** pantallas, entradas de la barra,
   campana, rutas de la API (13 operaciones), servicios (`services/alerts.py`,
   `services/simulation.py`), ganchos de la clasificación y del trabajador cuántico, exportaciones,
   permisos, parámetro `simulacion_tasa_maxima`, pruebas y documentación. **Migración `0008`**:
   elimina `alerta`, `comentarioAlerta`, `retroalimentacion`, `enumEstadoAlerta` y
   `enumOrigenRetroalimentacion` (con bajada que recrea las tablas vacías).
2. **Perfiles:** Analista → Investigador, Auditor → Lector (migración de datos, auditada si hay
   usuarios). Catálogo de **13 permisos**; Administrador **13**, Investigador **6**, Lector **3**
   (tabla en D3).
3. **Panel con selector de experimento** (D9): «Experimento de referencia (tesis)» por defecto y
   cada entrenamiento terminado visible; nuevo `GET /api/trainings/{id}/results`.
4. **«Laboratorio» → «Experimentos»** en la interfaz; barra: Experimentos (Panel, Conjuntos de
   datos, Entrenamientos, Comparación), Análisis (Clasificar, Historial), Administración (Usuarios,
   Perfiles, Auditoría, Modelos, Configuración, Estado del sistema).
5. **Cupo por usuario** `entrenamientos_maximos_usuario` = 2 (D7), con evento
   `rechazo_entrenamiento`.
6. **Clon limpio:** `results/referencia/manifiestos.json.gz` (**554.722 bytes ≈ 0,53 MiB**, lo único
   agregado a `results/`), columna `modelo.artefactoVerificadoModelo`, modo «solo resultados» (D6).
   `results/` completo versionado: 4.771.670 bytes antes + 554.722 = **5.326.392 bytes (≈ 5,1 MiB)**;
   lo nuevo está muy por debajo de 5 MB, pero el directorio entero lo supera apenas por las tablas y
   figuras que ya estaban versionadas. README: primer párrafo nuevo y sección «Obtener los modelos
   del experimento de referencia» (sin publicar nada).
7. **Documentación:** `docs/db-schema.md` (encabezado, `modelo`, sección 22, diagrama de la 15),
   `docs/TRAZABILIDAD.md` (sección 3f), `README.md`, `CLAUDE.md`, figuras de `docs/figuras-tesis/`
   regeneradas desde una base PostgreSQL 16 descartable migrada a `0008` (ER oscuro y claro y
   diagrama de clases: completo + Acceso, Modelos, Laboratorio y Sistema; la vista «Alertas» se
   eliminó). La base de la aplicación **no** se migró: `0008` se aplica en el próximo `make up`.

### Cifras

- **Tablas:** 20 → **17**. Columnas 156 → 140; FK 23 → 17; enums 14 → 12 (95 valores).
- **Contrato:** 2.6.1 → **3.0.0**; operaciones 79 → **66**.
- **Requisitos retirados:** RF-ALE-01 (alertas), RF-ALE-02 (retroalimentación / veredictos),
  RF-SIM-01 (simulación en vivo) y lo que dependía de ellos (campana, exportación de alertas y de
  retroalimentación, estado de la simulación, tasa máxima de la ronda del 25/11). **Modificados:**
  RF-AUT-02, RF-HIS-01, RF-TAB-01. **Nuevos (propuesta de identificador):** RF-TAB-04 (selector de
  experimento), RF-LAB-05 (cupo), RF-REF-01 (resultados de referencia sin artefactos).

| Suite | Antes (25/11) | Ahora |
|---|---|---|
| Experimental (pytest) | 150 | **150** ✓ |
| Servicio (pytest) | 271 | **283** ✓ |
| Vitest | 63 | **68** ✓ |
| Playwright (Chromium, Firefox, Edge) | 124 (+6 omitidas) | **124** ✓ (+6 omitidas: capturas, solo con `make preview`) |

### Pendiente (para la autora)

- **Revisar y aprobar el contrato 3.0.0 y la migración `0008`** (las pausas de revisión no se
  pudieron hacer). Ojo: `0008` borra las alertas, comentarios y veredictos existentes al correr
  `make up`; si se quieren conservar, exportarlos antes con la versión anterior.
- Decidir cómo distribuir los artefactos (GitHub Releases u otro); el README lo deja indicado.
- Los identificadores RF-TAB-04, RF-LAB-05 y RF-REF-01 son una propuesta.
- Verificaciones manuales: Panel con un entrenamiento propio y uno ajeno (Lector), cupo desde la
  interfaz, clon limpio sin `artifacts/` (`make up` → «modo solo resultados»).
- Se borraron las capturas de Alertas y Simulación de `docs/design-preview/`; las demás capturas
  son del 27/11 (sin el selector de experimento): `make preview` las regenera (no se corrió).
