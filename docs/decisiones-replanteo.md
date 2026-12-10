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
  *(03/12: en el capítulo 5 de la tesis, el cupo es parte de RF-LAB-02 y los resultados sin
  artefactos, de RNF-05; ver `docs/TRAZABILIDAD.md`, sección 0.)*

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
- Los identificadores RF-TAB-04, RF-LAB-05 y RF-REF-01 eran una propuesta. *(03/12: RF-TAB-04 se
  mantiene; RF-LAB-05 quedó dentro de RF-LAB-02 y RF-REF-01 dentro de RNF-05.)*
- Verificaciones manuales: Panel con un entrenamiento propio y uno ajeno (Lector), cupo desde la
  interfaz, clon limpio sin `artifacts/` (`make up` → «modo solo resultados»).
- Se borraron las capturas de Alertas y Simulación de `docs/design-preview/`; las demás capturas
  son del 27/11 (sin el selector de experimento): `make preview` las regenera (no se corrió).

---

# Autorregistro con aprobación y nombre de los entrenamientos (02/12/2026)

Pedido: pantalla «Crear cuenta», modo de registro configurable, pestaña «Solicitudes» en
Usuarios, migración `0009`, búsqueda y filtro por usuario de los experimentos y nombre editable de
los entrenamientos. Se implementó de punta a punta sin pausas de revisión; cada decisión tomada
sin consultar queda abajo. Contrato **3.1.0** (cambio compatible: solo agrega).

## Decisiones

### D11. Estado de la cuenta en una columna propia

`usuario.estadoUsuario` (`enumEstadoUsuario`: `pendiente`, `activo`, `rechazado`, por defecto
`activo`) en lugar de reutilizar `activoUsuario`. «Desactivado» (decisión del administrador sobre
una cuenta aprobada) y «pendiente» (todavía nadie la aprobó) son cosas distintas y la interfaz las
muestra distinto. Una restricción `CHECK` impide que una cuenta no aprobada quede activa
(`estadoUsuario = 'activo' OR NOT activoUsuario`). Las cuentas existentes y las que crea un
administrador quedan `activo`: no cambia nada para ellas. `PATCH /api/users/{id}` con
`active=true` sobre una cuenta pendiente o rechazada devuelve 409 y remite a «Solicitudes».

### D12. Motivos

`motivoRegistroUsuario` (obligatorio en la solicitud, 1 a 500 caracteres, espacios colapsados) y
`motivoRechazoUsuario` (opcional, solo con `rechazado`), ambos con `CHECK`. Las cuentas pendientes
tienen perfil asignado (la FK es obligatoria): se les asigna Investigador, o el primer perfil
activo si no existe, y el perfil definitivo se elige al aprobar. No importa cuál: una cuenta
pendiente no puede iniciar sesión.

### D13. Modo de registro (`registro_usuarios`)

Nuevo valor de `enumClaveConfiguracion`, sembrado en `con_aprobacion`, editable desde
Configuración con un selector (Con aprobación / Abierto / Cerrado). Es el único ajuste de texto:
`PUT /api/config/settings` acepta `int | str` y valida cada clave (el modo, contra los tres
valores; los numéricos siguen exigiendo un entero, sin aceptar booleanos). En el modo **abierto**
la cuenta queda activa con Investigador; si ese perfil no existe o está inactivo, la solicitud
queda **pendiente** (no se inventa un perfil) y la auditoría lo indica (`motivoModo`). En el modo
**cerrado** el enlace no aparece y `POST /api/auth/register` responde 403; la pantalla
`/registro` lo explica. `GET /api/auth/registration` (público) informa el modo.

### D14. Inicio de sesión de una cuenta no activa

Solo después de verificar la contraseña: con la contraseña correcta, 403 con código
`cuenta_pendiente` («Tu cuenta está pendiente de aprobación.») o `cuenta_rechazada` («Tu
solicitud de cuenta fue rechazada.»; el motivo va solo por correo); con una incorrecta, el mensaje
genérico de siempre y el conteo de fallos de siempre. Así no se revela el estado a quien no sabe
la contraseña. Se audita como `inicio_sesion_fallido` con el motivo. Para estos códigos se agregó
una clase común (`CodedHTTPError`) que ya usaba el cambio obligatorio de contraseña.

### D15. Rechazo

La cuenta rechazada se conserva (no se borra): el nombre y el correo quedan reservados y se
puede aprobar más tarde desde Usuarios (acción «Aprobar la solicitud»). Rechazar revoca sesiones
(no debería haber) y envía un correo con el motivo si se escribió.

### D16. Aprobación y correos

`POST /api/users/{id}/approve` (perfil opcional, Investigador por defecto; la misma regla
contra la escalada que al crear usuarios) y `POST /api/users/{id}/reject` (motivo opcional), ambos
con `gestionar_usuarios`. Correo a cada usuario activo con `gestionar_usuarios` y correo cargado
cuando llega una solicitud **pendiente** (en el modo abierto no hay nada que aprobar), con enlace
a `/admin/usuarios?pestana=solicitudes`; correo al solicitante al aprobar o rechazar. Los envíos
van por la cola de correo existente (con su propia auditoría). Eventos nuevos:
`solicitud_registro`, `aprobacion_registro`, `rechazo_registro`.

### D17. Límite y lo que revela el registro

10 solicitudes por IP cada 15 minutos (la misma ventana que la recuperación), contadas desde la
auditoría; se cuentan **todos** los intentos, también los rechazados por validación. El registro
responde 409 si el usuario o el correo ya existen: revela su existencia, pero no hay forma
razonable de evitarlo sin un flujo de confirmación por correo, y el límite por IP lo acota. Las
cuentas autorregistradas **no** quedan marcadas para el cambio obligatorio de contraseña (la
eligieron ellas, con la misma política y la misma lista de requisitos en vivo).

### D18. Nombre de los entrenamientos

`entrenamiento.nombreEntrenamiento` (obligatorio, 1 a 120 caracteres, sin espacios en los
extremos; **no único**). Por defecto «conjunto · DD/MM/AAAA HH:MM» (hora de Argentina); la
migración completa los existentes igual. Solo el dueño lo cambia (`PATCH /api/trainings/{id}`:
403 para el administrador, 404 para quien no lo ve); se audita `modificacion_entrenamiento`
con el antes y el después, y no se audita un cambio que no cambia nada. El informe PDF usa el
nombre.

### D19. Búsqueda y filtro por usuario

Visibilidad sin cambios (cada uno ve lo suyo; `ver_todos_los_conjuntos` ve todo). La interfaz
filtra en el cliente (la lista ya está cargada): búsqueda por nombre en el selector del Panel y
en Entrenamientos, y filtro «Usuario» solo para quien ve todos. La API ofrece lo mismo
(`GET /api/trainings?q=&user_id=`; `%` y `_` literales) y nunca amplía lo visible. El experimento
de referencia no es un entrenamiento: va siempre primero en el selector y como fila fija en
Entrenamientos, sin importar los filtros.

### D20. Identificadores y documentación

**RF-AUT-04** (autorregistro) y **RF-LAB-04** (nombre y filtros de los entrenamientos; propuesto
como RF-LAB-06 y renombrado el 03/12), en
`docs/TRAZABILIDAD.md`, sección 3g (propuesta). `docs/db-schema.md`, sección 23; figuras de
`docs/figuras-tesis/` regeneradas desde una base descartable migrada a `0009`. README: sección
«Instalar tu propia RisQit» (el primer administrador se sigue creando con `make create-admin`).

## Resumen (02/12/2026, autorregistro)

### Qué se hizo

1. **Servicio:** migración `0009` (`enumEstadoUsuario`; `usuario.estadoUsuario`,
   `motivoRegistroUsuario`, `motivoRechazoUsuario`; `entrenamiento.nombreEntrenamiento` con los
   existentes completados; 4 eventos y la clave `registro_usuarios`, sembrada en
   `con_aprobacion`). `app/services/registration.py` (registro, aprobación, rechazo, correos,
   límite por IP); `GET /api/auth/registration`, `POST /api/auth/register`,
   `POST /api/users/{id}/approve`, `POST /api/users/{id}/reject`, `PATCH /api/trainings/{id}`;
   filtros `q` y `user_id` en `GET /api/trainings`; códigos `cuenta_pendiente` y
   `cuenta_rechazada` en el inicio de sesión.
2. **Interfaz:** «Crear cuenta» (`/registro`), aviso de cuenta pendiente o rechazada, pestaña
   «Solicitudes» con conteo en Usuarios (aprobar con perfil, rechazar con motivo), modo de
   registro en Configuración, búsqueda y filtro «Usuario» en el Panel y en Entrenamientos (la
   referencia siempre primero), nombre del entrenamiento y «Cambiar el nombre» para el dueño.
3. **Documentación:** `docs/db-schema.md` (sección 23), `docs/TRAZABILIDAD.md` (sección 3g),
   `README.md` («Instalar tu propia RisQit»), `CLAUDE.md`, `docs/openapi.json` y figuras de
   `docs/figuras-tesis/` regeneradas sobre `0009`. La base de la aplicación **no** se migró:
   `0009` se aplica en el próximo `make up`.

### Cifras

- **Tablas:** **17** (sin cambios). Columnas 140 → **144** (`usuario` +3, `entrenamiento` +1);
  enums 12 → **13** (95 → 103 valores); FK 17.
- **Contrato:** 3.0.0 → **3.1.0**; operaciones 66 → **71**.
- **Requisitos nuevos:** **RF-AUT-04** (autorregistro) y **RF-LAB-04** (antes RF-LAB-06; nombre y
  filtros de los entrenamientos).

| Suite | Antes (01/12) | Ahora |
|---|---|---|
| Experimental (pytest) | 150 | **150** ✓ |
| Servicio (pytest) | 283 | **305** ✓ |
| Vitest | 68 | **78** ✓ |
| Playwright (Chromium, Firefox, Edge) | 124 (+6 omitidas) | **133** ✓ (+6 omitidas: capturas) |

En la corrida completa de Playwright falló una prueba nueva en los tres navegadores (el
selector del filtro «Usuario» se buscaba por etiqueta y la etiqueta envuelve el `<select>`); se
cambió a la búsqueda por rol y se volvió a correr solo ese archivo (7 de 7).

### Pendiente (para la autora)

- Revisar el contrato 3.1.0 y la migración `0009` (además de los pendientes de 3.0.0).
- Los identificadores RF-AUT-04 y RF-LAB-06 eran una propuesta. *(03/12: RF-AUT-04 se mantiene;
  RF-LAB-06 pasó a ser RF-LAB-04.)*
- Verificación manual: correo de aviso a quienes aprueban con la configuración SMTP real (en las
  pruebas se usa Mailpit).

---

# «Continuar con Google» y recorrido guiado (02/12/2026)

Pedido: un recorrido guiado en el primer ingreso (con botón y página «Ayuda») y el inicio de sesión
opcional con Google (OpenID Connect). Se implementó de punta a punta sin pausas de revisión; cada
decisión tomada sin consultar queda abajo. Contrato **3.2.0** (compatible: solo agrega), migración
`0010`.

## Decisiones

### D21. Biblioteca para OpenID Connect

**Authlib** 1.9.11 (PKCE S256, generación de `state`/`nonce`/verificador y armado de la URL) y
**joserfc** 1.8.0 (del mismo autor) para validar el token de identidad contra las claves publicadas
por Google (RS256, emisor `https://accounts.google.com` o `accounts.google.com`, audiencia = nuestro
cliente, vencimiento con 60 s de tolerancia, `nonce`, `sub`). El canje del código se hace con
`httpx` (dependencia directa, misma versión que ya usaban las pruebas) y no con el cliente httpx de
Authlib, que en esta versión emite un aviso de obsolescencia. Las claves de Google se guardan en
memoria una hora. Las URL de Google están fijas en el código (no se consulta el documento de
descubrimiento): son estables y así hay una llamada menos.

### D22. Dónde viven `state`, `nonce` y el verificador

En una cookie **firmada** (HMAC derivada de `SESSION_SECRET` y del propósito), HttpOnly, Secure,
**SameSite=Lax** (Google devuelve al navegador con una navegación entre sitios: con Strict la
cookie no llegaría), ruta `/api/auth/google`, 10 minutos. No hace falta una tabla nueva ni guardar
nada en el servidor. Está firmada, no cifrada: solo tiene lo que el propio navegador ya mandó.

### D23. Cuenta nueva con Google

Se crea según `registro_usuarios` (con aprobación: pendiente; abierto: activa con Investigador y la
sesión ya iniciada; cerrado: **no se crea**, «rechazada» en el pedido se interpretó como rechazar
el intento, igual que el formulario con 403). Solo se pide «¿Para qué vas a usar la plataforma?»;
mientras tanto la identidad verificada espera 15 minutos en otra cookie firmada (SameSite=Strict).
El **nombre de usuario** sale de la parte local del correo (minúsculas, solo los caracteres
permitidos, `-2`, `-3`… si ya existe); el nombre completo, del `name` de Google si pasa la
validación (si no, queda vacío). Sin contraseña local y sin cambio obligatorio. Mismo límite por IP
(10 cada 15 minutos) y mismo evento `solicitud_registro`, con `"metodo": "google"`.

### D24. Vinculación con una cuenta existente

Si ya hay una cuenta con el mismo correo **verificado**, Google solo no inicia sesión: la vuelta
lleva a «Iniciar sesión» con el aviso «Ya hay una cuenta con el correo X. Iniciá sesión con tu
contraseña para vincularla». Si en ese navegador se inicia sesión con la contraseña de **esa**
cuenta (mismo correo) dentro de los 15 minutos, se vincula (`vinculacion_google`). Iniciar sesión
con otra cuenta descarta la identidad sin vincular nada. Una cuenta ya vinculada a otro Google no se
toma (`otra_cuenta`). La cuenta se identifica por el `sub` de Google, no por el correo (D25).

### D25. `sub` en lugar del correo; correo de la cuenta

`usuario.sujetoGoogleUsuario` guarda el `sub` (Google garantiza que no cambia ni se reasigna). Si el
usuario cambia su correo en Google, sigue entrando; el correo de RisQit no se actualiza solo (lo
cambia en «Mi cuenta», como cualquiera).

### D26. Sin contraseña local

`hashContrasenaUsuario` admite NULL, con la restricción de que toda cuenta tenga contraseña o
Google. Con NULL, el inicio con usuario y contraseña falla con el mensaje genérico (mismo costo de
Argon2), «Cambiar contraseña» no aparece en «Mi cuenta» (400 en la API), la recuperación pública no
envía nada (`sin_contrasena_local`) y «Enviar correo de recuperación» en Usuarios está deshabilitado
(422 en la API). **Un administrador sí puede ponerle una contraseña** con «Restablecer contraseña»
(con cambio obligatorio): es la salida si la persona pierde el acceso a su cuenta de Google. Las
cuentas locales vinculadas conservan su contraseña y su recuperación.

### D27. Resultados de la vuelta de Google

Siempre redirección 303: a `/` con la sesión iniciada, a `/registro/google`, o a
`/login?google=<código>` (`pendiente`, `rechazada`, `vincular`, `cerrado`, `cancelado`,
`correo_no_verificado`, `otra_cuenta`, `error`). El motivo técnico (por ejemplo,
`id_token_invalido:ExpiredTokenError` o `estado_invalido`) queda solo en la auditoría; la pantalla
muestra un mensaje en castellano. Una cuenta pendiente o rechazada recibe el mismo mensaje que con
contraseña (Google ya probó quién es). Las cuentas con Google no pasan por el bloqueo de 5
intentos (no hay contraseña que adivinar), pero una cuenta desactivada no entra.

### D28. URI de redirección y orígenes

`<origen>/api/auth/google/callback`, con el origen tomado del encabezado `Host` si está en
`PUBLIC_ORIGIN` (si no, el primero). Hay que registrar uno por cada origen en Google Cloud (README,
«Iniciar sesión con Google»). El botón es un enlace común a `/api/auth/google/start`: es una
navegación, así que la CSP estricta no cambia y la página no carga nada de Google.

### D29. Pruebas de Google

El servicio no llama a Google en las pruebas: `exchange_code` y `fetch_jwks` se reemplazan por un
proveedor simulado con una clave RSA sintética que firma tokens reales, así que la validación es la
de producción. Playwright solo comprueba el botón (oculto sin configuración; visible simulando en el
navegador la respuesta de `/api/auth/registration`).

### D30. Recorrido guiado: implementación

Sin biblioteca externa (no hay nada que empaquetar): una capa fija con un «agujero» hecho con
`box-shadow` sobre el elemento real, un anillo que late, y la explicación al lado (derecha, abajo o
arriba, según el espacio; centrada si el elemento no está a la vista, por ejemplo con el menú
plegado en pantallas angostas). Los elementos se marcan con `data-tour`. Las posiciones se fijan por
CSSOM (la CSP prohíbe estilos en línea en el HTML, no por script). Animaciones de entrada (fundido y
deslizamiento), pulso y transición del resaltado; con `prefers-reduced-motion` quedan anuladas por
la regla global existente. Teclado: flechas, Escape (= Saltar) y Tab dentro de la explicación.

### D31. Contenido por perfil y marca

Los pasos se filtran por **permisos**, no por nombre de perfil (los perfiles son editables): un
perfil editado ve lo que puede usar. El Lector, además de Panel, selector y métricas, ve los pasos
de Entrenamientos y Comparación en su versión de lectura, porque esas pantallas le están
permitidas. La marca es `usuario.fechaRecorridoUsuario`: **«Terminar» y «Saltar» la ponen** (saltar
es una decisión explícita y la guía queda a mano en «Ayuda»); **«Más tarde» no**: la bienvenida no
vuelve en esa sesión del navegador y se ofrece de nuevo en el próximo ingreso. «Ver recorrido de
nuevo» la borra y arranca el recorrido; recorrer **una sección** no cambia la marca. Las cuentas que
ya existían empiezan sin marca: la bienvenida se ofrece una vez a todos (la guía también es nueva
para ellos). La bienvenida aparece después del cambio obligatorio de contraseña, nunca antes.

### D32. Ayuda

Botón «Ayuda» en el encabezado (menú: «Ver recorrido de nuevo», una sección por grupo, «Abrir la
guía») y página `/ayuda` con el mismo contenido como texto (las mismas definiciones que el
recorrido, así no se desincronizan) y una ilustración SVG animada por sección. En Playwright, las
cuentas sintéticas de siempre tienen el recorrido hecho (lo marca `global.setup.ts`) y los usuarios
nuevos de otras pruebas responden «Más tarde»; `tour.spec.ts` usa su propio Lector.

## Resumen (02/12/2026, Google y recorrido)

### Qué se hizo

1. **Servicio:** migración `0010` (`usuario.sujetoGoogleUsuario`, `usuario.fechaRecorridoUsuario`,
   `hashContrasenaUsuario` opcional con `ck_usuario_credencial`; eventos `inicio_sesion_google` y
   `vinculacion_google`). `app/services/google.py` (flujo y validación), `app/security/sealed.py`
   (cookies firmadas con vencimiento), creación de cuentas compartida entre el formulario y Google
   (`registration._create`), `auth.start_session`. Rutas nuevas: `GET /api/auth/google/start`,
   `/callback`, `/pending`, `POST /api/auth/google/register`, `PUT /api/auth/me/tour`.
   `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` en `.env.example` (vacías) y en la configuración.
2. **Interfaz:** botón «Continuar con Google» y mensajes de la vuelta en «Iniciar sesión»,
   `/registro/google`, «Mi cuenta» (forma de inicio de sesión; sin «Cambiar contraseña» para
   cuentas de Google), insignia «Google» en Usuarios. Recorrido (`src/tour/`), bienvenida, botón y
   página «Ayuda».
3. **Documentación:** `README.md` («Iniciar sesión con Google», paso a paso en Google Cloud),
   `docs/db-schema.md` (sección 24), `docs/TRAZABILIDAD.md` (sección 3h), `docs/openapi.json`,
   `CLAUDE.md` y figuras de `docs/figuras-tesis/` regeneradas sobre `0010`. La base de la
   aplicación **no** se migró: `0010` se aplica en el próximo `make up`.

### Verificación (03/12/2026)

| Suite | Resultado |
|---|---|
| Servicio (`make test-backend`) | **325 pasaron** (incluye `test_google.py`, 18 casos, y `test_0010_…`) |
| Módulo experimental (`make test-exp`) | **150 pasaron** (sin cambios) |
| Interfaz (Vitest, `npm test`) | **91 pasaron** (13 nuevos en `tour.test.tsx`) |
| `make lint` | sin errores (ruff, formato, `tsc`, tipos al día con `openapi.json`) |
| Playwright (`make e2e`, Chromium, Firefox y Edge) | **139 pasaron**, 6 omitidas (capturas de vista previa, solo con `make preview`). En la corrida completa falló una vez `must.spec.ts` «panel: tabla de modelos…» en Chromium (la matriz multiclase tardó más de 15 s justo después del entrenamiento de `investigador.spec.ts`); repetida sola, pasó. En Firefox y Edge pasó en la corrida completa. No está relacionada con estos cambios |

Pendiente de la autora: revisar el contrato 3.2.0 y los identificadores propuestos (RF-AUT-05,
RF-AYU-01). Para probar Google hace falta crear el cliente en Google Cloud y completar las dos
variables en `.env` (README); sin ellas el botón no aparece.

---

# Identificadores de requisitos alineados con la tesis (03/12/2026)

`docs/TRAZABILIDAD.md` usa ahora los **24 requisitos funcionales del capítulo 5** (tabla en su
sección 0) y cada fila dice a cuál pertenece. RF-LAB-05 (cupo) quedó dentro de RF-LAB-02;
RF-REF-01 (resultados de referencia sin artefactos) dentro de RNF-05; RF-LAB-06 (nombre y filtros
de los entrenamientos) pasó a ser RF-LAB-04. Se mantienen RF-TAB-04, RF-AUT-04, RF-AUT-05 y
RF-AYU-01. La fila de RF-AUT-02 se separó en RF-AUT-02 (perfiles), RF-USR-01 (usuarios) y RF-AUD-01
(auditoría); la de RF-CFG-01, en RF-CFG-01 (modelo activo) y RF-CFG-02 (parámetros); el mapa de
calor pasó de RF-TAB-03 a RF-TAB-02. RF-ALE-01, RF-ALE-02 y RF-SIM-01 siguen tachados como
retirados. Las filas que no son requisitos funcionales dicen «Soporte», «Interfaz» o el RNF que
verifican; RF-EXP-01 a RF-EXP-03 quedan como requisitos del módulo experimental, fuera de los 24.
Solo cambió documentación y comentarios: ningún nombre de prueba incluía estos identificadores.

---

# Correcciones del 03/12/2026: usuario asignado, nombre y apellido, inicio con el correo, fondo y guía

Contrato **4.0.0** (78 operaciones), migración `0011`; esquema en `docs/db-schema.md`, sección 25;
trazabilidad en `docs/TRAZABILIDAD.md`, sección 3i.

## Decisiones

### D33. Cuentas existentes sin nombre o con el nombre en un solo campo

`nombreCompletoUsuario` se reemplaza por `nombresUsuario` y `apellidosUsuario` (3FN: el nombre
completo se deriva). La migración separa el nombre en el **primer espacio**: la primera palabra es
el nombre y el resto, el apellido. «Ana María Pérez» queda «Ana» / «María Pérez», porque no hay
regla segura para distinguir un segundo nombre de un primer apellido. Se corrige en «Mi cuenta» o
en «Usuarios». Un nombre de una palabra queda sin apellido; una cuenta sin nombre, sin los dos.
**No se inventa nada:** a esas cuentas la interfaz les pide lo que falta en el próximo ingreso,
con un diálogo que no se cierra sin guardar. Va antes de la bienvenida del recorrido y después del
cambio obligatorio de contraseña. Las columnas admiten NULL solo por ellas. Toda cuenta nueva
exige las dos y el servicio no deja borrarlas (422). Los nombres de usuario existentes **no
cambian**.

### D34. Regla del nombre de usuario

`apellido + inicial del primer nombre` («villalbap»). Si está en uso y hay un segundo nombre, se
agrega su inicial («villalbapd»). Si sigue en uso, o no hay segundo nombre, se agrega 2, 3, … al
último candidato probado («villalbapd2», o «villalbap2»). Todo en minúsculas, sin tildes ni
espacios (`ñ` → `n`), dentro de la regla de siempre (3 a 50 caracteres: minúsculas, números,
punto, guion y guion bajo). Casos que la consigna no fija:

- **Apellido compuesto:** cuenta el primero. Las partículas que lo inician quedan con él («de la
  Fuente Pérez» → «delafuente»). De un apellido con guion se toma la parte anterior
  («Pérez-Reverte» → «perez»).
- **Nombres con partícula** («María del Carmen»): las partículas no aportan inicial (m, c).
- **Sin nada utilizable** (un apellido sin letras latinas): se usa «usuario» como base. Los
  candidatos de menos de 3 caracteres se saltean.
- La base se corta a 46 caracteres para dejar lugar al sufijo.

Implementación: `backend/app/services/usernames.py`; pruebas con nombres sintéticos en
`tests/test_usernames.py`.

### D35. Cuándo se asigna

El nombre de usuario se genera y se **reserva al registrarse**: la columna sigue NOT NULL y
UNIQUE, y dos solicitudes simultáneas no pueden quedar con el mismo. Al aprobar, el diálogo muestra
la propuesta de la regla en ese momento (`username-suggestion` con `exclude_id`, para que el
reservado de la misma persona no cuente como ocupado). Quien aprueba la puede editar con control
en vivo de formato y unicidad. El botón «Aprobar» se habilita recién cuando el servicio la
confirma. El servicio vuelve a validar al aprobar: 409 si está en uso, 422 si no cumple el
formato. El cambio queda en la auditoría (`nombreUsuarioAnterior`). En el modo «abierto» el
reservado es el definitivo: lo muestran la pantalla de éxito y el correo de bienvenida.

### D36. Alta por un administrador

El panel «Nuevo usuario» pide nombre(s) y apellido(s) y **propone** el nombre de usuario con la
misma regla. El administrador lo puede cambiar, con el mismo control en vivo. Se mantiene el campo
editable para no quitarle a quien administra una facultad que ya tenía. El CLI `create-admin` suma
`--nombres` y `--apellidos`; en modo interactivo los pregunta. Si se automatiza con `stdin` sin
pasarlos, la cuenta queda sin nombre y se lo pide la interfaz (D33).

### D37. Inicio de sesión con usuario o correo

El campo se llama «Usuario o correo». Si el texto tiene «@» se busca por correo (que es único);
si no, por nombre de usuario. En el contrato el campo sigue llamándose `username`, para no romper
clientes; solo crece hasta 320 caracteres. Mismo mensaje genérico. Los 5 intentos y los 15
minutos de bloqueo se cuentan **en la fila de la cuenta**, así que alternar entre usuario y correo
no da intentos extra. Un identificador que no existe no bloquea nada, como antes. La recuperación
ya aceptaba los dos.

### D38. Correos de aprobación y de bienvenida

El correo de aprobación se envía después de aprobar. Dice el usuario asignado («Tu usuario es:
villalbap») y que se puede entrar con ese usuario o con el correo. A las cuentas solo de Google
se les dice que usen «Continuar con Google». En el modo «abierto» se envía un correo de bienvenida
con el mismo contenido. El aviso a quienes aprueban muestra el usuario propuesto y aclara que se
puede cambiar al aprobar.

### D39. Google

El nombre y el apellido salen de `given_name` y `family_name` del token de identidad. El
formulario del motivo los muestra precargados y editables, y el nombre de usuario se arma con la
misma regla. Reemplaza a la regla anterior, que lo tomaba del correo («maria.lopez», D23).

### D40. Formulario de registro

Tarjeta de 840 px en dos columnas: nombre(s), apellido(s) y correo a la izquierda; contraseña,
confirmación y la lista de requisitos a la derecha; el motivo a lo ancho. Entra sin desplazarse en
1920 × 1080 (lo verifica Playwright). Por debajo de 760 px se apila en una columna. El orden del
DOM es el de lectura, así que el orden de tabulación no cambia. Las etiquetas y los errores siguen
junto a cada campo. La lista no incluye «no es igual a tu nombre de usuario», porque la persona no
elige su usuario (ver D46).

### D41. Fondo animado de las pantallas públicas

> **Reemplazada por D45:** la malla en perspectiva se quitó.

`components/AuthBackground.tsx` dibuja en un `<canvas>` propio, sin bibliotecas (CSP estricta):

- una malla curva en perspectiva, como un espacio-tiempo deformado, con un «pozo» que deriva
  despacio;
- nodos luminosos que orbitan el pozo, unidos por líneas tenues cuando están cerca (un guiño a
  los qubits entrelazados);
- la paleta de la marca: azul marino, violeta y un toque de cian.

**Reacción al mouse:** paralaje suave de toda la malla y una deformación local que la junta
debajo del puntero.

**Presupuesto:**

- hasta 30 cuadros por segundo;
- resolución de dibujo topada en 1,5× la del dispositivo;
- nada mientras la pestaña está oculta (`visibilitychange`);
- con `prefers-reduced-motion`, un único cuadro quieto, siempre el mismo: generador
  pseudoaleatorio con semilla 42 e instante fijo.

**Maquetación:** el canvas es `position: fixed`, `aria-hidden` y `pointer-events: none`, así que no
desplaza nada. La tarjeta queda al 90 % de opacidad con `backdrop-filter: blur(6px)` y conserva
el contraste AA que ya verificaba la suite. Con el tema claro, la escena usa una variante clara;
la tarjeta sigue oscura, como antes.

### D42. Identidad visual de la guía

El recorrido, la bienvenida y la cabecera de Ayuda comparten un lenguaje propio:

- **Borde:** degradé violeta → cian que gira despacio (`@property --guide-angle`; donde no se
  soporta, queda quieto).
- **Insignia:** «Guía» con brújula.
- **Progreso:** acento cian en lugar del violeta de la aplicación.
- **Ilustración:** una pequeña animación por paso, la de su sección, la misma que en Ayuda.
- **Tooltip:** más grande (380 px), con halo, sobre un atenuado más oscuro (74 %).

`prefers-reduced-motion` detiene todo por la regla global ya existente. Las ilustraciones del
paso son `aria-hidden`: el texto del paso ya dice lo mismo.

### D43. Lema

«Plataforma de experimentación para comparar clasificadores clásicos y cuánticos simulados en la
detección de intrusiones de red» reemplaza al subtítulo «híbrida». Se buscó «híbrid» en la
interfaz, los correos, los PDF y el README. Quedaba en el subtítulo del inicio de sesión y en el
pie de los correos de recuperación (corregidos). `docs/PROMPT_CLAUDE_CODE.md` lo conserva porque es
la especificación histórica.

### D44. Contrato 4.0.0

Versión mayor porque el cuerpo de `POST /api/auth/register` cambia de forma incompatible: ya no
recibe `username` y pide los nombres. Suma 2 operaciones (`username-suggestion`,
`username-check`): 78 en total. **Pendiente de revisión por la autora**, como 3.0.0 a 3.2.0.

## Verificación (03/12/2026)

| Comprobación | Resultado |
|---|---|
| Servicio (`make test-backend`) | **347 pasaron** (eran 325): `test_usernames.py` nuevo, `test_0011_…`, aprobación con el usuario editado y contenido del correo |
| Módulo experimental (`make test-exp`) | **150 pasaron** (sin cambios) |
| Interfaz (Vitest) | **97 pasaron** (eran 91; `identity.test.tsx` nuevo) |
| `make lint` | sin errores |
| Playwright (`make e2e`, Chromium, Firefox y Edge) | **145 pasaron**, 12 omitidas (capturas, solo a pedido) |
| `make up` | `0011` aplicada sobre la base real (`Running upgrade 0010 -> 0011`); autocomprobación correcta, los 6 modelos activos cargados |
| Ítem 7 a: tiempos totales | El Panel y la tabla de comparación muestran el total (búsqueda en CV + ajuste final + kernel final). Binaria 4000/20 %: RF **27,8 s** (27,0 + 0,8), XGBoost 6,7 s, QSVC **47 min 43 s** (2747,2 + 0,2 + 115,3 s = 2862,7 s ≈ 47,7 min). Ya estaba bien; lo afirma `capturas.spec.ts` (`docs/capturas/panel-tiempos.png`) |
| Ítem 7 b: campana | No aparece en el encabezado (ni en Vitest, `nav.test`, ni en la captura) |
| Google | El registro de la API dice «Inicio de sesión con Google: configurado». La autocomprobación informa `PUBLIC_ORIGIN = https://localhost, https://risqit.tail238367.ts.net`. La URI de redirección que arma la aplicación, pedida con cada `Host`, es exactamente `https://localhost/api/auth/google/callback` y `https://risqit.tail238367.ts.net/api/auth/google/callback`: coinciden con las registradas. No se abrió `.env`. Botón visible en inicio de sesión y registro (`docs/capturas/google-*.png`, tomadas contra la instalación real, sin iniciar sesión) |

**Corrección encontrada al verificar:** el botón «Continuar con Google» se veía en blanco. La
regla posterior `.login-card a.button { color: #fff }` pintaba el texto blanco sobre el fondo
blanco. Venía de la versión 3.2.0 y no se había visto porque, sin Google configurado, el botón no
aparece. Ahora el selector es más específico y `tour.spec.ts` comprueba el color. Además, la pila
de e2e vacía `GOOGLE_CLIENT_ID` y `GOOGLE_CLIENT_SECRET` (`docker-compose.e2e.yml`) para no usar
nunca el cliente real.

Capturas en `docs/capturas/`: `inicio-sesion.png`, `crear-cuenta.png` (1920 × 1080),
`recorrido-paso.png`, `panel-tiempos.png` (pila de e2e, usuarios sintéticos; `make capturas`),
`google-inicio-sesion.png` y `google-crear-cuenta.png` (instalación real, solo pantallas públicas).
Pendiente de la autora: revisar el contrato 4.0.0 y probar el inicio con Google.

## Pantallas públicas: formulario y esfera de Bloch (03/12/2026)

### D45. Diseño partido con una esfera de Bloch

Reemplaza a la malla de D41 (`AuthBackground.tsx`, eliminado) en todas las pantallas que usan la
tarjeta pública, incluida «Elegí tu contraseña».

- **Desde 1024 px:** formulario a la izquierda (42 %) y esfera a la derecha (58 %). «Crear cuenta»
  usa 55/45 y conserva sus dos columnas.
- **Menos de 1024 px:** solo el formulario. La esfera se oculta y no consume CPU.
- **Pantallas bajas (hasta 860 px de alto):** espaciado más compacto, con el mismo contenido. Así
  «Crear cuenta» y «Restablecer contraseña» entran en 1366 × 768 sin desplazarse.
- **Tema claro:** el degradé de fondo es lavanda, como antes, con la esfera en tonos más oscuros;
  el azul marino es el del tema oscuro. La tarjeta es siempre oscura, ahora opaca.

**Animación** (`components/BlochSphere.tsx`, dibujo en `lib/bloch.ts`): canvas 2D propio, sin
bibliotecas, con la CSP sin cambios.

- Una vuelta cada 50 s; el vector de estado precesa alrededor de z con una nutación lenta. Es
  decorativa: no representa ningún resultado ni el circuito del QSVC.
- El puntero inclina la esfera hasta 15° y atrae apenas la punta del vector.
- Hasta 60 cuadros por segundo y resolución topada en 2×. Se detiene con la pestaña oculta, y su
  reloj también, así que al volver no salta.
- `prefers-reduced-motion`: un único cuadro quieto, siempre el mismo.
- El signo «⟩» se dibuja con trazos en las etiquetas y en «ris|q⟩it», porque las tipografías
  incluidas no lo traen.

**Verificación:** Vitest 99 pasaron; `npm run lint` sin errores; Playwright completo (Chromium,
Firefox y Edge) 154 pasaron y 12 omitidas (capturas, solo a pedido). Capturas en `docs/capturas/`:
`inicio-sesion.png` y `crear-cuenta.png` (oscuro), `inicio-sesion-claro.png` y
`crear-cuenta-claro.png`. Las `google-*.png` son anteriores y muestran todavía la malla de D41.

### D46. Textos de la lista de requisitos de la contraseña

La interfaz no menciona detalles internos («lo comprueba el servidor al guardar» se quitó).

- **Crear cuenta:** sin el requisito del nombre de usuario. El servicio sigue comparando con el
  usuario reservado; si coinciden, el error aparece junto al campo de la contraseña. El registro
  con Google no pide contraseña.
- **Mi cuenta, cambio obligatorio y restablecer:** «No es igual a tu nombre de usuario», con ✓ o ✗
  en vivo. En los formularios del administrador dice «al nombre de usuario».
- **Restablecer con el enlace o escribiendo el correo:** la pantalla no conoce el usuario, y
  mostrarlo revelaría datos de la cuenta. El requisito no aparece y el servicio lo controla, con el
  mismo error junto al campo.
- **Lista de contraseñas comunes que no se pudo cargar:** el requisito no aparece y el servicio lo
  controla.
- **Límite conocido:** si quien aprueba cambia el usuario propuesto, no se lo compara con la
  contraseña, porque avisarle la revelaría.

## Sistema de detección de intrusiones (09/12/2026, contrato 5.0.0)

RisQit pasa a ser un IDS de red según NIST SP 800-94 (sensor, motor de detección, base de datos y
consola). Esquema en `docs/db-schema.md` §26; requisitos en `docs/TRAZABILIDAD.md` §3j. Decisiones
tomadas al implementarlo (a revisar por la autora):

### D47. Tablas retiradas sin borrar

Las tablas del laboratorio y las columnas del autorregistro y de Google quedan en la base **sin
uso**: borrarlas destruiría datos de instalaciones existentes y no aporta nada a la tesis. Las rutas,
pantallas, permisos y parámetros sí se quitan. El servicio `trainer` se conserva para el
reentrenamiento.

### D48. Tráfico del sensor

`make stream` toma 100.000 flujos (orden fijo, semilla 42) del pool depurado sin el conjunto de
prueba común (por `flow_id` y por filas idénticas en float32) ni ninguna submuestra de
`splits/*.parquet`; Infiltración y Heartbleed quedan afuera (no tienen etiqueta de tarea). La
exclusión se comprueba otra vez al cargarlo en la API. Las IPs se derivan solo del `flow_id` (24
orígenes en 198.51.100.0/24 y 203.0.113.0/24, 16 destinos en 192.0.2.0/24): la etiqueta nunca las
decide. Los datos depurados no tienen puerto ni protocolo, así que la consola los muestra como «no
disponible».

### D49. Familia mayoritaria y desempates

La familia de una alerta es la más votada entre los modelos que dicen ataque; ante un empate gana
la de Random Forest, después la de XGBoost y después la del QSVC (la alerta nace antes de que
responda el QSVC y no debe cambiar de familia sin motivo).

### D50. Notificaciones sin destinatarios

Si nadie activó las notificaciones, las alertas pendientes se marcan como notificadas sin enviar
nada: activarlas después no manda un correo con alertas viejas.

### D51. Pruebas de punta a punta con tráfico sintético

La pila desechable de `make e2e` no monta `data/stream` ni copia el conjunto de prueba
(`make testset` ya no se corre ahí): `python -m app.cli synthetic-stream` escribe un tráfico
**sintético** (valores alrededor de la media del StandardScaler de los modelos, etiquetas al azar,
`synthetic: true`) dentro del contenedor. La consola lo rotula «Tráfico SINTÉTICO de prueba».

### D52. Colores de severidad

Paleta ordinal propia (Baja ámbar → Media naranja → Alta magenta → Crítica índigo), validada con el
verificador de daltonismo en los dos temas; la severidad siempre va con su nombre (insignias,
leyenda y tabla), nunca solo con el color.

### D53. Reentrenamiento con los veredictos (fase 2, ítem 9)

- **Datos:** la submuestra de entrenamiento multiclase de la repetición 0 de la condición de los
  modelos activos (exactamente lo que vieron los modelos de referencia), exportada por
  `make retrain-base` a `data/retrain/`, más cada flujo de cada alerta con veredicto (la clase del
  veredicto es su etiqueta; si un flujo está en las dos, gana el veredicto). El conjunto de prueba
  común nunca entra: el `trainer` lo rechaza por `flow_id` y por contenido float32 idéntico.
- **Qué se entrena:** Random Forest y XGBoost, más el QSVC salvo «solo clásicos». El SVM de control
  no se reentrena (no clasifica). Misma búsqueda y pipeline que el laboratorio (`app.lab.training`).
- **Evaluación:** una sola vez sobre el conjunto de prueba común (`/testset`, verificado contra la
  huella de los modelos activos), con las mismas métricas que el experimento.
- **Estimación:** tiempos reales del experimento (`results/resumen_grilla_tiempos.csv`), suma de
  los modelos elegidos + 10 % por la evaluación. Límite: el mayor entre
  `entrenamiento_tiempo_maximo_min` y 3 × la estimación. Un solo intento.
- **Registro:** cada modelo se guarda en el volumen `lab` (`lab:reentrenamientos/<id>/…`) con
  manifiesto y SHA-256, y queda **sin activar**. Se activa con el mismo cambio de modelo activo de
  siempre (verificación antes de cargar, auditado).
- **Auditoría sin tipos nuevos:** se reutilizan `alta_entrenamiento` / `fin_entrenamiento`, que
  quedaron sin uso al retirar el laboratorio (evita otra reconstrucción de `enumTipoEvento`).

### D54. Evolución de los modelos y reversión (fase 2, ítem 10)

- **Versiones:** para cada algoritmo multiclase activo, la versión 1 es el modelo del experimento
  de referencia de la condición activa y las siguientes, sus reentrenamientos en orden.
  «No activada» = `modelo.fechaActivacionModelo` vacía (nunca fue el modelo activo).
- **Reversión:** es el mismo cambio de modelo activo (verificación SHA-256 antes de cargar, una
  transacción, auditado); el evento lleva `"reversion": true` cuando la versión ya estuvo activa.
  No hace falta otra operación.
- **Pantalla:** «Evaluación de modelos» pasa a tener dos pestañas: «Experimento de referencia»
  (como antes) y «Evolución y evaluación en vivo» (`?vista=evolucion`). Además del orden, evita
  una página única muy pesada. Las tarjetas nuevas son `<section>` con su `h2`, sin
  `aria-labelledby`: con ese atributo, axe hacía caer Firefox en las pruebas de contraste.

### D55. Evaluación en vivo precuencial (fase 2, ítem 11)

- **Método:** Gama, Žliobaitė, Bifet, Pechenizkiy y Bouchachia (2014), *A survey on concept drift
  adaptation*, ACM Computing Surveys 46(4): cada flujo se evalúa cuando el modelo lo responde y el
  error se sigue en una ventana deslizante de los últimos *n* flujos (1.000 por defecto; la
  pantalla ofrece 500, 2.000 y 5.000; la API acepta de 100 a 10.000). Los modelos no aprenden del
  flujo: el «entrenar» es el reentrenamiento con veredictos (ítem 9).
- **F1 macro de la ventana:** sobre las clases presentes en la ventana (reales o predichas), con
  `zero_division = 0`. Se calculan hasta 200 puntos sobre los últimos 50.000 flujos del sensor.
- **Etiqueta:** `solicitud.etiquetaRealSolicitud` de los flujos del sensor se lee solo en
  `app.services.live_eval`; las alertas, la severidad, los veredictos y los correos nunca la usan.
- **Marcas:** los eventos `cambio_modelo_activo` de la tarea multiclase desde el primer flujo,
  ubicados en el último flujo respondido antes de cada cambio. No se agregó un parámetro del
  sistema para la ventana (habría que reconstruir `enumClaveConfiguracion`): se elige en la
  pantalla.

### D56. Retención de alertas (fase 2, ítem 12)

- Solo alertas **cerradas**, contando desde el cierre; las abiertas nunca vencen.
- **Anonimizar** (por defecto) en lugar de borrar: las IPs (sintéticas, pero son el dato de red
  que identificaría a un equipo real) pasan a 0.0.0.0, y se quitan el responsable y el comentario
  libre del veredicto. La clase del veredicto y los atributos del flujo quedan: no son datos
  personales y siguen sirviendo al reentrenamiento y a la evaluación en vivo.
- **Eliminar** borra los flujos de la alerta y todo lo que cuelga de ellos. Los modelos ya
  reentrenados no cambian (su manifiesto guarda cuántos veredictos usaron).
- La auditoría guarda solo conteos y tiene su propia historia: la retención no la modifica.
- El trabajador la corre al arrancar y cada 24 h (sin cola ni tabla nuevas).

