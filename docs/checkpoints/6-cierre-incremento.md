# Punto de control — cierre del incremento 6 (clasificación, trabajador cuántico e historial)

**Fecha:** 23/11/2026 · **Estado:** cerrado. **Contrato OpenAPI congelado en `docs/openapi.json`, pendiente de tu revisión** antes del incremento 7.

## Qué quedó

- **Flujo de prueba** (`GET /api/test-flows`, `POST /api/classify/test-flow`): los 3 modelos activos responden al instante con la predicción y el puntaje que guardó el experimento para ese flujo (`test_predictions.parquet`, verificado por SHA-256), más la etiqueta real.
- **Registro propio** (`POST /api/classify/manual`): una fila CSV, con o sin encabezado. El validador lista cada atributo con problemas (falta, desconocido, repetido, no numérico, infinito/NaN, cantidad de valores). RF y XGBoost responden en la misma solicitud; el QSVC queda `pendiente`.
- **Lote** (`POST /api/classify/batch`, del incremento 8, adelantado para el contrato): CSV con encabezado, límite de tamaño configurable (413), filas inválidas informadas con su número de línea, QSVC encolado hasta el tope configurable, resumen por modelo y clase, evento `clasificacion_lote`.
- **Consulta del resultado** (`GET /api/classifications/{id}`): la interfaz consultará aquí el estado del QSVC.
- **Historial** (`GET /api/history`): filtros por período, modelo, origen y clase (`model` + `label` = "solicitudes en que ese modelo predijo esa clase"), paginado, más reciente primero, con `disagreement` cuando los modelos completados no coinciden.
- **Trabajador cuántico** (`python -m app.worker`, misma imagen que la API):
  - toma una tarea con **una sola sentencia** `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING`, generada por SQLAlchemy;
  - corre la inferencia en un **subproceso con límite de 60 s** (forkserver: cada hijo nace de un servidor limpio que ya importó Qiskit);
  - el hijo verifica el SHA-256 antes de `joblib.load`;
  - **3 intentos** y después `fallido` con el error;
  - al arrancar, **recupera** las tareas que quedaron `en_proceso`.
- **RNF-04:** el trabajador solo escribe la fila del QSVC que tomó. La prueba induce una falla del trabajador 3 veces y comprueba que el QSVC queda `fallido` y que las filas de RF y XGBoost no cambian ni en la base ni en la respuesta de la API.

## Verificado con los artefactos reales (`make smoke-real`, base descartable)

| Paso | Resultado |
|---|---|
| Arranque + registro de los 112 artefactos | 2,0 s; 5.096 métricas; los 6 activos iniciales |
| Clasificación de un flujo de prueba | 45 ms |
| Registro manual (RNF-03, RF y XGBoost) | 38 ms (< 2 s) |
| Trabajador, QSVC de 8 qubits, un flujo | 9,8 s (límite: 60 s) |
| QSVC del trabajador vs. el guardado por el experimento para el mismo flujo | misma clase; diferencia de puntaje 7·10⁻¹³ |
| RF y XGBoost calculados en vivo vs. guardados | iguales |

El registro manual usó un flujo real de la prueba pegado como fila CSV, así que el resultado del trabajador se pudo comparar con la predicción que guardó el experimento para ese mismo flujo.

**Por qué el QSVC tarda ≈ 10 s por flujo en el trabajador:** el kernel de un flujo nuevo contra las 4.000 muestras de entrenamiento simula 4.001 vectores de estado (caché de Qiskit apagada, igual que en el experimento). El experimento midió ≈ 14 ms por flujo porque clasificaba 10.000 flujos juntos y simulaba los 4.000 estados de entrenamiento una sola vez. Un lote de 100 filas encoladas tardaría ≈ 16 min.

## Decisiones tomadas (avisame si querés otra cosa)

1. **Tiempo de un flujo de prueba = el `inference_per_sample_ms` del manifiesto** (medido en la corrida r = 0), porque no se calcula nada en vivo. En el registro manual y el lote, el tiempo es el medido en la solicitud.
2. **Filas clásicas** se escriben directamente `completado` con `intentosClasificacion = 1`. Si RF o XGBoost fallan en la solicitud, su fila queda `fallido` y las demás siguen.
3. **Lote:** encabezado obligatorio; las filas inválidas no se guardan (solo se informan y se auditan como cantidad); las filas válidas que superan el tope del QSVC no tienen fila de QSVC (`qsvc_skipped` en la respuesta).
4. **Historial:** cualquier usuario con "ver historial" ve las solicitudes de todos (con el nombre de usuario).
5. **Sin ninguno de los 3 modelos activos de la tarea cargado → 503** con el modelo faltante; no se clasifica a medias.
6. **No agregué caché de los vectores de estado de entrenamiento en el trabajador**, que bajaría el QSVC a milisegundos por flujo. Cambiaría la forma de medir su costo respecto del experimento, así que lo dejo a tu criterio.

## Contrato OpenAPI congelado

- `docs/openapi.json` (versión 1.0.0): 32 operaciones, de los incrementos 4, 5 y 6 más el lote del 8. `make openapi` lo regenera; `tests/test_contract.py` falla si el código se aparta de él.
- Rutas: auth (4), users (3), profiles/permissions (4), audit (1), models (3), config (4), metrics (6), test-flows/classify/classifications (5), history (1), health (1).
- **Pausa: revisalo antes del incremento 7.** Una vez aprobado, el frontend genera sus tipos desde ahí.

## Suite

Experimental 150 ✓ (se agregó la prueba de permisos de los artefactos), servicio **100** ✓ dentro de Docker, interfaz 1 ✓. Lint del servicio limpio.

## Actualización 23/11 — Caché del kernel del QSVC (fase 0 del alcance ampliado)

- **Qué cambió:** el trabajador mantiene un proceso de inferencia de larga duración que, al cargar un artefacto del QSVC (verificado por SHA-256), simula **una sola vez** los vectores de estado de sus vectores de soporte y los guarda en memoria. Se arma al iniciar el trabajador para los QSVC activos y otra vez solo cuando cambia el modelo activo. Si una tarea supera los 60 s o el proceso falla, se lo mata y se reinicia, y la caché se reconstruye. Es lo mismo que hacía el experimento, que simulaba una vez los estados de entrenamiento para los 10.000 flujos de prueba.
- **Predicciones idénticas:**
  - El kernel con caché repite entrada por entrada las operaciones de `FidelityStatevectorKernel` (diferencia 0,0).
  - Las columnas que no son vectores de soporte quedan en 0 sin cambiar nada, porque libsvm no las lee.
  - Transformar un solo flujo daba diferencias de 10⁻¹⁵ en el pipeline: OpenBLAS suma distinto las matrices chicas. Ahora la inferencia rellena las entradas hasta un bloque de 256 filas, con lo que reproduce exactamente la aritmética del experimento.
- **Verificación con los artefactos reales:**
  - `backend/scripts/check_qsvc_cache.py --all`: los 28 QSVC × 200 flujos reales, uno por uno, con **las mismas clases y una diferencia de puntaje exactamente 0**.
  - `check_inference_parity.py` sigue en 0 para los 4 algoritmos.
- **Latencia:**

| Medición | Antes | Ahora |
|---|---:|---:|
| QSVC por flujo (28 artefactos, 200 flujos c/u) | ≈ 9,8 s | **3,3 ms** de media (p95 4,5 ms) |
| Armado de la caché por modelo | — | 0,1–1,0 s (649 vectores de soporte como máximo) |
| Primer flujo con el trabajador recién iniciado (proceso + caché) | ≈ 9,8 s | 2,6 s |
| Lote de 100 filas reales, QSVC en el trabajador (`make smoke-real`) | ≈ 16 min (estimado) | **1,17 s** en total (4,5 ms de inferencia por flujo); 100/100 idénticos al experimento |

- **Suite:** servicio 102 ✓ en Docker. El contrato no cambió.
