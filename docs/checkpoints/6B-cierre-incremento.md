# Punto de control — cierre del incremento 6B (laboratorio, alertas y monitoreo)

**Fecha:** 23/11/2026 · **Estado:** cerrado. **Contrato v2 congelado en `docs/openapi.json` (2.0.0, 61 operaciones), pendiente de tu revisión** antes del incremento 7.

## Qué quedó

- **Esquema** (`db-schema.md`, parte II, aprobada): migración `0002` con las 9 tablas nuevas, el enum de estado renombrado a `enumEstadoTrabajo`, los valores nuevos (origen `simulacion`, 12 eventos, 9 claves de configuración), 5 enums nuevos, 8 permisos y su asignación (Administrador 15, Analista 10, Auditor 6). Ida y vuelta probada; la bajada conserva los datos de `0001` y se niega si ya se usan valores nuevos. `retroalimentacion` quedó como tabla 1:1 (decidido con vos: regla de nombres).
- **Conjuntos de datos:**
  - límites publicados antes de elegir el archivo;
  - análisis previo **sin persistir nada**: separador, codificación, encabezado obligatorio, columnas usadas y excluidas con el motivo, opciones de etiqueta, limpieza con las reglas del experimento y conteos por regla y por clase, tarea inferida, qubits, submuestreo estratificado (semilla 42), estimación del tiempo de entrenamiento y checklist;
  - confirmación con la misma huella SHA-256 del archivo crudo;
  - solo se guarda el Parquet procesado, con su huella.
- **Gobierno de datos (Ley 25.326):** detección por nombre y por patrones de valores (IPv4/IPv6, MAC, correo, host/URL, usuario, identificadores y marcas de tiempo), exclusión por defecto o seudonimización HMAC-SHA256 a pedido (`PSEUDONYM_SECRET`). Ficha con linaje, retención de 30 días con purga diaria en el trabajador, eliminación a pedido. Todo auditado.
- **Entrenamientos:** servicio `trainer` aparte, con una cola de un trabajo a la vez (SKIP LOCKED, 120 min, 2 intentos, recuperación, latido). Ejecuta las funciones del experimento (`risqit_exp`): mismos pliegues, pipeline, grillas (sin las bandwidths podadas) y regla de selección. Modelos de usuario en `lab/modelos/<id>/`, separados de los del experimento por tabla.
- **Clasificación de conjuntos y comparación:**
  - Vista partida: clásicos (RF, XGBoost, SVM de control) contra cuántico (QSVC).
  - En el entrenamiento: F1 de CV, tiempos e hiperparámetros.
  - En la clasificación: conteos por clase, tiempo por flujo y desacuerdos; con etiqueta, además F1, precisión, recall y matriz de confusión, calculados al leer el resultado.
- **Alertas:** se crean cuando algún modelo predice ataque (en la API y, para el QSVC que llega después, en el trabajador). La severidad se calcula al leer. Estados con transiciones válidas, reapertura, asignación (solo a quien puede gestionar alertas), comentarios. Cerrar una alerta registra el veredicto.
- **Retroalimentación:** veredicto desde el historial o al cerrar una alerta (uno por solicitud, cambios auditados). Exportación CSV para reentrenar: los atributos de manual y lote, y solo el `flow_id` de prueba y simulación. **Se puede volver a subir como conjunto de datos** (probado).
- **Simulación en vivo:** reproduce el conjunto de prueba a 1–20 flujos/s por el camino normal (origen `simulacion`), genera alertas; una a la vez; inicio y fin auditados; feed por consulta periódica (`after_id`).
- **Estado del sistema:** colas (pendientes, en proceso, fallidas, con reintentos), latido de `cuantico` y `entrenamiento` (vivo si latió en 30 s), modelos cargados y tiempos medios de las últimas 24 h.
- **Reportes CSV** (historial, alertas, retroalimentación, entrenamiento, clasificación de conjunto) con protección contra inyección de fórmulas, BOM para Excel y auditoría.

## Seguridad de las subidas (probada)

- **Tamaño:** se corta con 413 tanto por `Content-Length` como leyendo el flujo sin esa cabecera. El límite es configurable, con tope de 50 MB; nginx ahora acepta hasta 51 MB.
- **CSV malformado:** filas de largo distinto (con número de línea), comillas sin cerrar, encabezado repetido o ausente, bytes nulos, archivo vacío, más de 500 columnas.
- **Inyección de fórmulas:** celdas que empiezan con `=`, `+`, `-`, `@`, tab o CR salen con apóstrofo, incluso si vienen de una etiqueta de clase del CSV del usuario.
- **Path traversal:** las rutas del laboratorio se arman solo con ids enteros, y `resolve` rechaza cualquier ruta fuera del volumen. Un nombre de conjunto como `../../../etc/passwd` no toca el disco.
- **El crudo nunca llega a disco:** la subida es el cuerpo crudo de la solicitud. Multipart volcaría a un archivo temporal los archivos de más de 1 MB, y por eso no se usa. Una prueba comprueba que el análisis no deja nada en el volumen ni en la base, y otra que las IP de un CSV no aparecen en el Parquet guardado.

## Verificado

- **Suite:** experimental 150 ✓, servicio **183** ✓ en Docker (eran 102), interfaz 1 ✓. Lint limpio.
- **`make smoke-real`** (artefactos reales, base descartable):
  - el QSVC del trabajador sigue idéntico al experimento (100/100);
  - un entrenamiento de 300 filas **sintéticas** con 6 atributos (6 qubits) tardó 33,6 s; la estimación previa decía 66 s (es una cota superior);
  - la clasificación de 200 filas: 4,1 ms por flujo para el QSVC;
  - la simulación: 16 flujos en ≈ 3 s a 5/s, con alertas.
  - Las métricas de esa prueba salen de datos aleatorios: no son resultados del experimento.
- **Aplicación levantada:** la migración `0002` se aplicó a tu base; los dos trabajadores laten; el contrato servido es el 2.0.0.

## Decisiones tomadas en la implementación (avisame si querés otra cosa)

1. **Subida = cuerpo crudo `text/csv`, con las opciones en la URL** (no multipart), por la regla de no persistir el crudo. El navegador reenvía el mismo archivo al confirmar.
2. **Un conjunto para clasificar solo pierde filas no clasificables** (±inf/NaN y etiqueta vacía). No se le quitan duplicados ni columnas constantes, porque cambiaría lo que el usuario pidió clasificar y podría sacar atributos que el modelo necesita. Si supera las 10.000 filas, se submuestrea (estratificado si tiene etiqueta).
3. **Clases de usuario en orden alfabético** (el experimento usaba un orden fijo propio); las etiquetas de la clasificación que no existían en el entrenamiento se cuentan aparte y no entran en las métricas.
4. **Columnas de fecha y hora, y las que se llaman id, se excluyen como identificadores**, aunque sean numéricas. Los puertos **no**: son un atributo válido en general.
5. **Límites configurables con topes:** filas de entrenamiento hasta 4.000 (el tamaño máximo del experimento), clasificación hasta 50.000, tamaño hasta 50 MB, tasa de simulación hasta 50/s.
6. **Simulación en orden mezclado fijo** (semilla 42) para que se intercalen ataques y benignos; vuelve a empezar al terminar el conjunto. Corre dentro de la API: si se reinicia, se detiene (queda auditado al pararse).
7. **Severidad sobre los modelos que ya respondieron:** con el QSVC pendiente, 1 de 2 es `baja` y 2 de 2 es `alta`; se recalcula sola cuando llega el QSVC.
8. **Asignar alertas** solo a usuarios activos con "gestionar alertas" (`GET /api/alerts/assignees`).
9. **Los permisos de lectura del laboratorio** (`ver_laboratorio`) también se cumplen con "gestionar conjuntos" o "entrenar modelos", para que quien sube o entrena vea lo suyo.
10. **`PSEUDONYM_SECRET`:** lo agregué a tu `.env` local con un valor aleatorio (no se versiona) y a `.env.example`.

## Qué tenés que correr vos

Nada obligatorio. Opcional: `make smoke-real` (no toca tu base) y revisar `docs/openapi.json`.
