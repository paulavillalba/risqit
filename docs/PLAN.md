# Plan de trabajo — RisQit

Un incremento por vez. Cada tarea termina con un commit chico. Al cerrar cada incremento: suite completa, resumen (qué quedó, cómo probarlo, decisiones) y **pausa hasta tu confirmación**.

Estado: ☐ pendiente · ◐ en curso · ☑ terminado

---

## Decisiones confirmadas (14/11)

Salieron de revisar los 8 CSV de `data/raw/` y la especificación. **Todas aprobadas el 14/11** tal como se propusieron, salvo P1 y P10, que se ajustaron (ver la fila).

| # | Tema | Qué encontré | Propuesta |
|---|---|---|---|
| P1 | Columnas a quitar | Los CSV son la versión **MachineLearningCVE** (79 columnas). **No tienen** Flow ID, Source IP, Destination IP, Source Port ni Timestamp; sí tienen `Destination Port`. | **Decidido:** la regla de identificadores se implementa igual (quita esas columnas *si existen*; `depuracion.csv` registra que no se encontraron). **`Destination Port` se elimina** con una **regla propia** en `depuracion.csv`, por ser un atajo documentado (Engelen et al., 2021; Arp et al., 2022). |
| P2 | Id estable por flujo | Al no haber Flow ID, hace falta un id propio. | `flow_id` = entero asignado en orden determinista (archivo ordenado por nombre + número de fila) **antes** de depurar. Es el id que usan las particiones, las huellas y la API. |
| P3 | Duplicados | "Duplicados" admite dos lecturas. | Regla 1: duplicados exactos (atributos + etiqueta) → se deja la primera aparición. Regla 2 (aparte en `depuracion.csv`): filas con atributos idénticos y **etiquetas distintas** → se eliminan todas, porque son contradictorias. |
| P4 | Composición del ataque en la binaria | La especificación fija la proporción de ataque, pero no cómo se reparte entre las familias. | ~~Muestreo proporcional a la distribución natural.~~ **Reemplazada el 17/11:** con la asignación natural la binaria entrenaba casi solo con DoS + DDoS, pero la prueba evalúa 100 flujos de cada familia. Ahora el ataque se reparte **en partes iguales entre las 6 familias**, igual que en la multiclase, e Infiltración y Heartbleed no se usan en ninguna tarea. |
| P5 | Redondeo de cuotas | 2000 × 0,05 / 6 = 16,67 por familia; 250 × 0,05 = 12,5 ataques. | Método del **mayor resto** con desempate determinista (orden fijo de familias). Las cantidades reales por clase se guardan en el manifiesto. Mínimo resultante: 12 ataques en binaria 250/0,05 y 16 por familia en multiclase 2000/0,05 → todas las condiciones viables (≥ 10). |
| P6 | Conjunto de prueba | Con 10.000 flujos proporcionales, Botnet y Web quedarían por debajo de 100 y Heartbleed en 0. | Asignación proporcional + piso de 100 para las 6 familias multiclase, descontado del benigno. Infiltración y Heartbleed entran con su cuota proporcional (pueden quedar en 0–1), así que el test binario no es "natural" (≈ 20 % de ataque). En la evaluación **multiclase**, las filas de Infiltración y Heartbleed se **excluyen** del test. **Actualización 17/11:** ninguna tarea usa Infiltración ni Heartbleed; su cuota de prueba (que era 0) pasa al benigno, así que la prueba aprobada no cambió. |
| P7 | Criterio de estabilización de RF | Me pediste definirlo. | Con los hiperparámetros elegidos, en cada pliegue se agregan árboles de a 25 hasta n_estimators (mín. 200 para tener una curva). Árboles de convergencia = menor *t* tal que para todo *t' ≥ t* se cumple \|err(t') − err(final)\| ≤ 0,005 (configurable). Se informa media ± desvío entre pliegues y como fracción de n_estimators. |
| P8 | `max_iter` del QSVC | Con un `max_iter` finito el SVC puede cortar antes de converger. En multiclase, `n_iter_` es un vector (uno por par OvO). | `max_iter` = 100.000 (configurable). Convergencia = `max(n_iter_) / max_iter`. Si se alcanza el tope: `flag_no_convergio=true` + se registra el warning. |
| P9 | Margen en multiclase | Con `decision_function_shape="ovr"`, sklearn deriva el valor a partir de los votos OvO más una confianza: no es un margen geométrico. | Mantenerlo (es lo decidido), pero el tooltip lo aclara: "en multiclase es un puntaje de votos + confianza". |
| P10 | Hilos y paralelismo | "Mismos hilos por modelo" + paralelismo entre pliegues y condiciones. | **Decidido:** cada ajuste corre con **1 hilo** (RF `n_jobs=1`, XGB `nthread=1`, BLAS/OpenMP = 1 por variables de entorno). El paralelismo es **externo**, entre condiciones (procesos joblib), con **`n_jobs = 4` por defecto**, configurable y registrado en el manifiesto, para limitar la competencia por CPU en las mediciones de tiempo. **Actualización (17/11):** la grilla corre con **`n_jobs = 7`**, un proceso por núcleo físico expuesto a WSL (el i7-11700F tiene 8 núcleos, pero `.wslconfig` asigna 14 hilos = 7 núcleos × 2; con 8 procesos dos compartirían un núcleo por hyperthreading y se distorsionarían los tiempos). Memoria medida en la unidad más grande (n = 4000): proceso padre 1,9 GB (tiene el pool completo) y cada trabajador ≤ 1,9 GB (cota superior: la medición quedó dominada por la carga del pool) → 7 × 1,9 + 1,9 ≈ 15 GB, dentro del límite de 24 GB de WSL. El valor queda en la configuración y en cada manifiesto (`timing.n_jobs`). Los resultados de `grid-smoke` (medidos con `n_jobs = 4`) se archivaron en `runs_archive/2.8-grid-smoke/` y la grilla vuelve a correr esas 4 unidades, para que las 140 se midan igual. |
| P11 | Modelo final por condición | Está implícito. | Después de la CV: se reajusta pipeline + modelo con los mejores hiperparámetros sobre **toda** la submuestra de la condición y se evalúa una vez en el test común. |
| P12 | Early stopping de XGB | Usar el pliegue de validación tanto para el early stopping como para elegir hiperparámetros introduce un sesgo optimista leve. | Aceptarlo (práctica estándar y protocolo idéntico para todas las condiciones) y mencionarlo como limitación en el capítulo. |
| P13 | Edge en Playwright | En WSL/Linux, `channel: "msedge"` requiere instalar Microsoft Edge para Linux (`npx playwright install msedge`, pide `sudo`). | Lo instalo en el incremento 7. Si no se puede, Edge corre desde Windows como contingencia. |
| P14 | Orden de la deduplicación | Si `Destination Port` se quita **antes** de deduplicar, PortScan pasa de 90.130 a 1.850 filas (sus flujos solo difieren en el puerto) y el benigno pierde ~198 mil. | **Decidido (17/11):** primero se quitan las columnas y después se deduplica, sobre los atributos que el modelo realmente ve. |
| P15 | Precisión de la deduplicación | 30 columnas superan 2^24: en float32 el redondeo fusiona ~34 mil flujos distintos en duplicados falsos. | **Decidido (17/11):** lectura y depuración en float64; almacenamiento y modelos en float32. Consecuencia medida en el cierre: algunos flujos de prueba pueden tener un gemelo idéntico en float32 en el pool. |
| P16 | Columnas constantes | 8 columnas son constantes en todo el dataset (Bwd PSH Flags, Bwd URG Flags y las 6 *Bulk*). | **Decidido (17/11):** se eliminan como regla propia en `depuracion.csv` (se evalúan después de las reglas de filas). |
| P17 | Recorte a [0, π] | En condiciones chicas, la validación cae muy fuera del rango (p. ej., [−2,97; 9,60] en `binary_n0250_p05`), lo que distorsiona los ángulos del mapa ZZ. | **Decidido (17/11):** `MinMaxScaler(clip=True)` para los tres modelos. Se registra el % recortado por condición y partición (`results/recorte_pipeline.csv` y manifiesto). Tolerancia de 1e-9 para no contar el ruido de punto flotante en los extremos. |
| P18 | Recall por familia en la binaria | La prueba conoce la familia de cada flujo. | **Decidido (17/11):** en el incremento 2 se registra el recall de ataque por familia en la binaria y se guarda en el manifiesto. |
| P19 | SVM clásico (control) | Hace falta separar "método de kernel vs. árboles" de "cuántico vs. clásico". | **Decidido (17/11):** `SVC(kernel="rbf")` sobre la misma salida del pipeline, mismos pliegues, C ∈ {1, 10}, gamma ∈ {"scale", 0.1, 1, 10}, mismo `max_iter`, mismas métricas y manifiesto. Rótulo "SVM clásico (control)". No es un cuarto paradigma. |
| P20 | Línea de base trivial | Hace falta un piso de referencia. | **Decidido (17/11):** `DummyClassifier` `most_frequent` y `stratified` por condición, evaluado en la prueba; solo en los resultados (sin artefacto, fuera de la aplicación). |
| P21 | Métrica de selección | La especificación no dice con qué métrica se eligen los hiperparámetros en la CV. | **Aprobada (18/11):** F1 macro medio de validación; empate → primero de la grilla. |
| P22 | Tope de tamaño | El piloto estimó ≈ 0,6 h (actual), ≈ 1,2 h (+4000 factorial) y ≈ 0,8 h (+4000 solo al 50 %) con 4 procesos. | **Decidido (18/11):** escenario B: 4000 se suma al factorial binario (4000 × 4 proporciones) y al eje de volumen multiclase (4000 al 50 %). **28 condiciones.** |
| P23 | Kernel del QSVC | El kernel de Qiskit simula cada estado (≈ 1,5–3 ms por flujo) y llena la matriz con un bucle de Python por par; un producto de matrices da lo mismo (dif. 8e-15) y es 1× a 4× más rápido. | **Decidido (18/11):** se usa `FidelityStatevectorKernel` tal cual. La variante vectorizada queda solo como medición en el piloto, para la discusión de costos. |
| P24 | Repeticiones | Una sola submuestra por condición no permite estimar la variabilidad del muestreo. | **Decidido (18/11):** 5 repeticiones; la repetición r usa la semilla 42 + r para la submuestra y los pliegues (prueba y semillas de modelos fijas). Todas registran resultados completos en `runs/`; solo r = 0 exporta artefactos para la app. El arnés se reanuda por (condición, repetición). **Las pruebas estadísticas del incremento 3 deben usar las repeticiones** (cómo, a definir entonces). `grid-smoke`: 2 repeticiones. |
| P25 | Grilla de los modelos de kernel | En la grilla original, la CV eligió el borde superior en la mayoría de las unidades: bandwidth 1,0 en 112/140 y C = 10 en 139/140 (QSVC); gamma = 10 en 129/140 y C = 10 en 137/140 (SVM). RF y XGBoost eligen valores interiores. | **Decidido (17/11):** la **grilla extendida es la comparación principal** de los dos modelos de kernel: QSVC bandwidth {0,1; 0,25; 0,5; 1,0; 1,5; 2,0; 3,0} × C {1; 10; 100; 1000}; SVM gamma {scale; 0,1; 1; 10; 30; 100} × la misma C. El diagnóstico sale de los hiperparámetros elegidos por CV, no de la prueba, y vale igual para los dos modelos de kernel. Los resultados originales se archivan (`runs_archive/grilla-original-kernel/`) y se informan en un anexo; el capítulo 6 cuenta la cronología tal como ocurrió. RF y XGBoost conservan sus resultados. Los artefactos de la aplicación de QSVC y SVM pasan a ser los de r = 0 de la grilla extendida. **Regla de frenado (fijada antes de la etapa A):** si después de la etapa A (r = 0) más del 25 % de las unidades de cualquiera de los dos modelos elige un valor de borde (bandwidth 3,0, C 1000, gamma 100), se frena y se informa antes de la etapa B; si después de la etapa B sigue arriba del 25 %, se informa como limitación, sin más extensiones. Caché de vectores de estado de Qiskit: **apagada**, para medir el costo del QSVC igual que en la grilla original. |
| P26 | Poda del bandwidth | Recalcular las 7 bandwidths cuesta ≈ 7/4 del kernel original. | **Decidido (17/11):** las bandwidths originales elegidas en menos del 5 % de las unidades (0,1: 3/140; 0,25: 5/140) no se recalculan; sus candidatos con C ∈ {1, 10} entran a la selección con el F1 de validación guardado en el archivo (misma submuestra y pliegues, verificados por huella; misma configuración de pipeline, CV, semilla y mapa). (0,1 \| 0,25) × C {100, 1000} no se evalúan. Los candidatos (0,5 \| 1,0) × C {1, 10} se recalculan y deben coincidir exactamente con lo guardado; si gana un candidato reutilizado, se recalcula su bandwidth y también se verifica. Cualquier diferencia frena la unidad. |
| P27 | Análisis complementario de desbalance | Previsto en el capítulo 3. | **Decidido (17/11):** binaria al 5 % en los 5 tamaños + multiclase 2000/5 %, 5 repeticiones, ponderación de clases en los 4 modelos (`class_weight="balanced"` en RF, SVM y el SVC del QSVC; `sample_weight` balanceado en XGBoost, también en el early stopping). En `runs_balanceado/`, sin artefactos ni líneas de base, fuera de la comparación principal; pareado con la grilla principal (mismas semillas). Los modelos de kernel usan la grilla extendida sin reutilizar puntajes (no hay puntajes ponderados): las bandwidths podadas simplemente se omiten. |
| P28 | Estadística del incremento 3 | Crítica de la propuesta del 17/11 (`docs/checkpoints/3-plan.md`). | **Decidido (17/11):** inferencia por pares primaria = Wilcoxon exacto + Holm (3 pares por tarea) con efectos (rango-biserial, mediana, Hodges–Lehmann); Friedman (+ Iman–Davenport) global; Nemenyi y diagrama de diferencia crítica descriptivos; McNemar exacto + Holm por repetición más **bootstrap pareado de la diferencia de F1 macro**, con el "en cuántas de 5" rotulado como descriptivo; equivalencia QSVC vs. SVM con el signed-rank bayesiano y sensibilidad al ROPE (±0,005, ±0,01, ±0,02), TOST solo en un anexo; interacción rotulada exploratoria (ANOVA de dos factores sobre brechas por repetición en la binaria, descriptiva en la multiclase). |
| P15b | Gemelos float32 entre prueba y pool | Tras convertir a float32, 320 flujos de prueba (todos benignos, misma etiqueta) tenían un vector idéntico en el pool. | **Decidido (17/11):** regla 8 `gemelos_float32_en_pool`: se eliminan del **pool** (la prueba queda intacta), con conteo por clase en `depuracion.csv`. Pool final: 2.222.304 filas. |
| P30 | Latencia del QSVC en la aplicación | Sin caché, cada flujo simulaba 4.001 vectores de estado (≈ 9,8 s). | **Hecho (23/11):** caché en memoria de los vectores de estado de los vectores de soporte, armada una vez por artefacto verificado, en un proceso de inferencia de larga duración del trabajador. Relleno a bloques de 256 filas en la inferencia para reproducir exactamente la aritmética del experimento. Equivalencia exacta en los 28 QSVC (`check_qsvc_cache.py`): 3,3 ms por flujo; lote de 100 filas en 1,17 s (`6-cierre-incremento.md`). |
| P31 | Alcance ampliado del 23/11 (laboratorio, alertas, retroalimentación, simulación, estado, reportes) | Pedido nuevo antes del incremento 7. | **Diseño propuesto, pendiente de revisión:** `docs/db-schema.md`, parte II. Incremento nuevo **6B** (abajo). Contradice la regla "la aplicación nunca entrena": propuesta de regla nueva en la sección 16 del esquema. |
| P29 | Perfiles configurables (pedido del tribunal, 23/11) | La especificación fija dos roles (`analista`, `admin`) con `require_role(...)`. | **Decidido (23/11):** los perfiles configurables **reemplazan** a los roles fijos. Catálogo fijo de permisos con código estable (sembrado por la migración): ver panel, clasificar flujos, ver historial, gestionar usuarios, gestionar perfiles, ver auditoría, modificar configuración. Perfiles sembrados: **Administrador** (todos), **Analista** (panel, clasificar, historial), **Auditor** (panel, historial, auditoría; solo lectura). Los administradores crean, editan y desactivan perfiles y les asignan permisos desde la interfaz; cada cambio queda en el registro de eventos. La autorización se aplica en el servicio, por ruta y por código de permiso (`require_permission(...)`, una sola dependencia); la interfaz solo oculta lo que el usuario no puede usar. **Salvaguarda:** nunca puede quedar sin ningún usuario activo con el permiso "gestionar perfiles". Esquema (nombres en español, camelCase): `docs/db-schema.md`, **aprobado el 23/11** con tres cambios (tabla `solicitud`, columnas de fecha con prefijo `fecha`, sección de excepciones a la 1FN). Decisiones de la revisión: SVM clásico (control) en el tablero pero sin clasificar; `./results` montado de solo lectura en `api`; modelo activo inicial binaria n = 4000 / 0,20 y multiclase n = 4000 / 0,50; lote de 5 MB y 100 filas para el QSVC. |

---

## Incremento 0 — Esqueleto y contenedores ☑ (14/11)

| Tarea | Criterio de finalización |
|---|---|
| 0.1 Verificar compatibilidad y fijar versiones (Py 3.12, Qiskit 2.x, qiskit-machine-learning 0.9.x, sklearn, XGBoost) → `constraints.txt` | Resolución con `uv` sin conflictos en ambos proyectos; versiones exactas anotadas con su justificación en `docs/VERSIONES.md` |
| 0.2 Monorepo: `.gitignore`, `.env.example`, `config/experiment.yaml` (esqueleto), carpetas | `git status` limpio; `data/`, `artifacts/`, `infra/certs/` y `.env` ignorados |
| 0.3 `experiment/` y `backend/` con pyproject + uv.lock + test de igualdad de lockfiles | `make test` corre ese test y pasa; si se cambia una versión en un solo lado, falla |
| 0.4 Backend mínimo: FastAPI con `/api/health`, `app.worker` placeholder, Alembic inicializado, Dockerfile no root | La imagen construye; `/api/health` responde 200 |
| 0.5 Frontend placeholder (Vite + React + TS) + Dockerfile multi-stage → nginx (SPA, proxy `/api`, TLS 443, 80→443) | `https://localhost` muestra el placeholder |
| 0.6 `docker-compose.yml`: db, migrate, api, worker, web; healthchecks; `depends_on` con condiciones; artifacts `:ro`; perfiles `test` y `experiment` | `docker compose config` válido; solo `web` publica puertos |
| 0.7 Makefile (`up, down, logs, certs, test, prepare, grid-smoke, grid, stats, report, fmt, lint`) + `make certs` con openssl | Los objetivos existen (los de incrementos futuros avisan "no implementado") |
| **Cierre** | `docker compose up -d --build` desde cero levanta todo; `https://localhost` muestra el placeholder y `/api/health` responde |

## Incremento 1 — Base experimental (RF-EXP-01) ☑ (17/11)

| Tarea | Criterio de finalización |
|---|---|
| 1.1 `config/experiment.yaml` completo (grillas `factorial`/`two_axes`, semillas, test, pipeline, hiperparámetros) + loader validado | Test: la grilla binaria expande a 16 condiciones y la multiclase a 7 (2000/0,50 una sola vez) |
| 1.2 `prepare` — carga: 8 CSV, numéricos en float32, encabezados normalizados, quitar `Fwd Header Length.1`, tabla explícita de etiquetas web, `flow_id` (P2) | Test con CSV sintético: encabezados con espacios, etiqueta `Web Attack � XSS` corregida, columna duplicada eliminada |
| 1.3 `prepare` — depuración (duplicados P3, ±inf/NaN, columnas identificadoras P1, `Destination Port` como regla propia P1) con conteo por regla y clase → `results/depuracion.csv` | Test sintético: conteos exactos por regla y clase |
| 1.4 Familias + etiquetas binaria/multiclase; separación del test común (P6) | Test: 10.000 filas, ≥ 100 por familia, disjunto del pool, determinista |
| 1.5 Persistencia: Parquet (test + pool), huellas SHA-256, `data/processed/schema.json` (atributos, tipos y orden) | `make prepare` sobre los datos reales termina y genera los archivos; la segunda corrida da las mismas huellas |
| 1.6 Generador de submuestras (P4, P5) + control de viabilidad + 5 particiones estratificadas con huellas | Test: dos corridas → mismas huellas; conteos por clase según cuotas; caso inviable forzado → `inviable` con motivo |
| 1.7 Pipeline común (`StandardScaler → PCA(8) → MinMaxScaler(0, π)`, con recorte P17 y `make clipping`) | Test sin filtración: ajustado solo con el train del pliegue (estadísticos ≠ los de train+val; rango [0, π] en train) |
| **Cierre** | Suite verde; `make prepare` real ejecutado; muestro `depuracion.csv` y los conteos por familia (cifras **de los datos**, no de modelos) |

## Incremento 2 — Modelos y arnés (RF-EXP-02, RF-EXP-03) ✅ (aprobado 17/11; `docs/checkpoints/2-cierre-incremento.md`)

Dos puntos de control con pausa: **piloto de escala** (después de 2.3) y **resultados de `grid-smoke`** (2.8). `make grid` no se lanza sin aprobación.

| Tarea | Criterio de finalización |
|---|---|
| 2.1 RF con grilla, CV y convergencia con `warm_start` (P7) | Test sintético: elige hiperparámetros, devuelve la curva de error y los árboles de convergencia |
| 2.2 XGB con grilla, early stopping, `best_iteration`, reentrenamiento con el promedio de rondas, LabelEncoder persistido, CPU | Test sintético con etiquetas string → decodifica bien después de cargar |
| 2.3 QSVC a mano: `zz_feature_map`, `FidelityStatevectorKernel`, bandwidth, kernel explícito cronometrado, `SVC(precomputed)`, `n_iter_`/`max_iter` (P8), flag de concentración, profundidad del circuito, artefacto sin objetos de Qiskit | Test QSVC mínimo (2 qubits, 20 muestras) de punta a punta: entrena, serializa, carga y predice; flag de concentración con un caso forzado |
| 2.3b SVM clásico (control) (P19) | Test sintético: misma salida del pipeline y mismos pliegues que el QSVC; grilla C × gamma; `n_iter_` |
| **Punto de control: piloto de escala ☑ (18/11)** | Con datos reales: tiempo de la matriz de kernel para n = 250, 500, 1000, 2000 y 4000 (un pliegue, un bandwidth) y ajuste completo de cada modelo con n = 2000 y 4000. Estimación de la duración de `make grid` con los tamaños actuales y agregando n = 4000 al eje de volumen de ambas tareas → `results/piloto_escala.csv`. **Pausa: decidís el tope de tamaño.** |
| 2.4 Puntajes (proba de la clase predicha / margen) y métricas: accuracy, P/R/F1 macro, micro y por clase, matriz de confusión, curva PR binaria, **recall de ataque por familia en la binaria (P18)**; CV como media ± desvío | Tests de forma y consistencia sobre predicciones sintéticas |
| 2.4b Líneas de base `DummyClassifier` (P20) | Resultados en prueba por condición, sin artefacto |
| 2.5 Arnés reanudable **por (condición, repetición)** (P24): recorre condiciones, saltea las hechas, registra fallidas y sigue, paralelismo entre condiciones con `n_jobs=4` por defecto (P10), tiempos (entrenamiento, kernel, inferencia por muestra) | Test: corrida interrumpida + reanudación no repite condiciones; una condición que falla no frena el resto |
| 2.6 Export: `artifacts/<version_id>/{model.joblib, manifest.json, test_predictions.parquet}` con huellas, versiones y **% recortado por pliegue de validación y prueba (P17)** | Tests: manifiesto completo (todas las claves); la huella cambia si se altera el joblib |
| 2.7 Importancia por permutación (RF y XGB, atributos originales a través del pipeline) | Test sintético: media y desvío por atributo en el manifiesto |
| 2.8 `make grid-smoke` (250/0,50, ambas tareas, **2 repeticiones**) y `make grid` (28 condiciones × 5 repeticiones) | `grid-smoke` real en pocos minutos. **Pausa:** por tarea y modelo (incluidos el control y las líneas de base): métricas de CV (media ± desvío), métricas de prueba (F1 macro, accuracy, recall por clase y por familia en la binaria), hiperparámetros elegidos, tiempos, convergencia, flags y % recortado. **`make grid` solo con aprobación** |
| 2.9 Script de referencia (RF + XGB, pool completo, todos los atributos), informado aparte — **corrida el 17/11** (`results/referencia_pool_completo.csv`) | Corre sobre los datos reales; su salida queda separada de la comparación |
| 2.10 `experiment/colab_runner.ipynb` (instala versiones fijadas e importa el paquete) — **listo** | El notebook no duplica código; instrucciones en el README |

## Incremento 3 — Estadística y exportación (capítulo 7) ☑ (23/11; `docs/checkpoints/3-cierre-incremento.md`)

Plan: `docs/checkpoints/3-plan.md`. Resultados: `docs/checkpoints/3-resultados.md` (comparación principal con la grilla extendida, 140/140 unidades, y análisis complementario de desbalance, 30/30 unidades, sección 9). Limitación principal: C en el borde (1000) en el 56 % (QSVC) y el 69 % (SVM) de las unidades, informada sin más extensiones según la regla fijada.

> **Nota (P24):** las pruebas estadísticas deben usar las 5 repeticiones por condición; el método concreto (p. ej., cómo combinar McNemar entre repeticiones y qué bloques usa Friedman) se define al empezar este incremento.

| Tarea | Criterio de finalización |
|---|---|
| 3.0 Grilla extendida de kernel (P25–P26): etapa A + regla de frenado, etapa B ☑ | 140/140 unidades, 0 fallas (`3.0-etapa-A.md`, `3-resultados.md` §1–2) |
| 3.1 `stats` (P28): Friedman + Iman–Davenport, Wilcoxon exacto + Holm, bayesiano, Nemenyi, McNemar + bootstrap, interacción, TOST ☑ | Tests con datos sintéticos de resultado conocido |
| 3.2 `report`: CSV + PNG 300 dpi (7.2–7.5, mapa de calor binario, brechas, equivalencia, costo, techo de referencia) + figuras de presentación ☑ | Las figuras existen y se abren; etiquetas en español |
| 3.3 Análisis complementario de desbalance (P27) ☑ | 30/30 unidades; pares, Wilcoxon por modelo y figura (`3-resultados.md` §9) |
| **Cierre** ☑ | Suite verde (149 + 5 + 1); `make grid-summary && make stats && make report` sobre los resultados definitivos |

## Incremento 4 — BD, autenticación, perfiles y seguridad (RF-AUT-01, RF-AUT-02, RNF-01, P29) ☑ (23/11; `docs/checkpoints/4-cierre-incremento.md`)

| Tarea | Criterio de finalización |
|---|---|
| 4.0 Propuesta de esquema `docs/db-schema.md` (P29) ☑ **aprobada el 23/11** | Aprobada por vos antes de escribir la migración |
| 4.1 Modelos SQLAlchemy + migración inicial según el esquema aprobado (tablas, enums, índices del historial y la cola, siembra de permisos, perfiles y configuración) ☑ | `alembic upgrade head` sobre una BD vacía; test de ida y vuelta (upgrade/downgrade); test de que la siembra coincide con P29 |
| 4.2 Contraseñas: Argon2id, ≥ 12, lista local de comunes ☑ | Tests de rechazo (corta, común) |
| 4.3 Sesiones: token aleatorio, hash en BD, cookie firmada `HttpOnly; Secure; SameSite=Strict`, 30 min de inactividad, logout revoca ☑ | Tests: sin cookie, cookie alterada, vencida, revocada |
| 4.4 Bloqueo: 5 fallos → 15 min, mensaje genérico ☑ | Test: 6.º intento bloqueado aun con la contraseña correcta; mismo mensaje que con usuario inexistente |
| 4.5 Verificación de `Origin` + `require_permission(...)` por código de permiso + test que recorre todas las rutas y exige la dependencia ☑ | Tests: Origin ajeno → 403; permiso faltante → 403; perfil desactivado → sin permisos |
| 4.5b Gestión de perfiles (alta, edición, desactivación, asignación de permisos) + salvaguarda del último usuario activo con "gestionar perfiles" ☑ | Tests: cada camino que podría dejar 0 (desactivar usuario, cambiarle el perfil, desactivar el perfil, quitarle el permiso) se rechaza, también con dos transacciones concurrentes; cada cambio queda en el registro de eventos |
| 4.6 Auditoría + CLI `python -m app.cli create-admin` (crea un usuario con el perfil Administrador) ☑ | Tests: cada evento queda auditado |
| **Cierre** ☑ | Suite verde (con el Postgres efímero del perfil `test`): 149 + 66 + 1 |

## Incremento 5 — Registro de modelos, métricas y contrato (RF-TAB-01, RF-CFG-01, RNF-02) ☑ (23/11; `docs/checkpoints/5-cierre-incremento.md`)

| Tarea | Criterio de finalización |
|---|---|
| 5.1 Escaneo de `/artifacts`: SHA-256 antes de `joblib.load`; rechazo + auditoría ☑ | Test: artefacto alterado → rechazado y auditado, sin deserializar |
| 5.2 Carga de métricas y predicciones a la BD; versiones activas en memoria; cambio atómico ☑ | Test: si la escritura en la BD falla, la memoria no cambia |
| 5.3 Todas las rutas del contrato con esquemas Pydantic y respuestas de ejemplo ☑ | Tests por ruta (OK + rechazos) |
| 5.4 Exportar `docs/openapi.json` — **exportado al final del 6 (23/11), con las rutas de 4, 5 y 6 y el lote del 8** | **Pausa para que revises el contrato.** Una vez aprobado, queda congelado |

## Incremento 6 — Clasificación y trabajador cuántico (RF-CLA-01, RF-HIS-01, RNF-03, RNF-04) ☑ (23/11; `docs/checkpoints/6-cierre-incremento.md`)

| Tarea | Criterio de finalización |
|---|---|
| 6.1 Flujo de prueba: predicciones precalculadas de los 3 modelos + etiqueta real ☑ | Test |
| 6.2 Registro manual: validador contra `schema.json` que lista faltantes/inválidos; RF y XGB al instante; QSVC `pendiente` ☑ | Tests: fila válida, faltantes, no numéricos; clásica < 2 s (RNF-03) |
| 6.3 Trabajador: `FOR UPDATE SKIP LOCKED` atómico, subproceso con 60 s, 3 intentos → `fallido`, recuperación de `en_proceso` ☑ | Tests: dos trabajadores no toman la misma tarea; timeout; recuperación |
| 6.4 Historial filtrable y paginado ☑ | Tests de filtros |
| **Cierre** ☑ | Integración de punta a punta con un QSVC mínimo (sintético) y con los artefactos reales (`make smoke-real`); falla inducida → los resultados clásicos siguen registrados (RNF-04). Suite: 150 + 100 + 1 |

## Incremento 6B — Laboratorio, alertas y monitoreo (alcance ampliado del 23/11) ☑ (23/11; `docs/checkpoints/6B-cierre-incremento.md`) — contrato v2 **aprobado el 23/11 con dos cambios → 2.1.0** (puertos excluidos; `ver_todos_los_conjuntos`, migración `0003`; `db-schema.md`, sección 17)

Diseño: `docs/db-schema.md`, parte II. Toda la interfaz y la documentación, en español. Los modelos entrenados por usuarios nunca se mezclan con los resultados del experimento ni con su tablero. Ley 25.326 (protección de datos personales): la detección y exclusión o seudonimización de datos personales, no guardar el archivo crudo, la ficha con el linaje, la retención y el borrado a pedido son las medidas que la apoyan; se documentan en el README y en la trazabilidad.

| Tarea | Criterio de finalización |
|---|---|
| 6B.0 Diseño del esquema ampliado (parte II), permisos y plan ☑ (aprobado 23/11) | **Pausa: lo aprobás antes de la migración** |
| 6B.1 Migración `0002`: 9 tablas, enums nuevos y cambiados, claves de configuración, 8 permisos y su asignación ☑ | Ida y vuelta (upgrade/downgrade desde `0001` con datos); paridad ORM/migración; prueba de la convención de nombres sobre las 20 tablas; siembra según la sección 13 |
| 6B.2 Análisis previo de un CSV (sin persistir nada): delimitador, columna de etiqueta, columnas usadas y excluidas con motivo, detección de datos personales e identificadores (nombre y patrones de valores: IPv4/IPv6, MAC, email, hostname/URL, usuario), limpieza con las reglas del experimento (NaN/inf, constantes, duplicados exactos y contradictorios) con conteos, tarea inferida, componentes y qubits, submuestreo estratificado, estimación del tiempo de entrenamiento (desde los tiempos reales de `results/`), checklist con el motivo de cada falla; límites visibles antes de subir (`GET` de límites) ☑ | Pruebas: cada regla con conteos exactos sobre CSV sintéticos; cada límite (tamaño 413, < 2 atributos, < 2 o > 10 clases, < 10 por clase, sin encabezado, delimitadores `,` `;` tab, codificación, CSV malformado, filas de largo distinto); detección de cada tipo de dato personal; **nada escrito en disco ni en la base** |
| 6B.3 Confirmación: segunda subida con la misma huella cruda → Parquet procesado en `lab/` (seudonimización HMAC-SHA256 opcional) + ficha + clases; eliminación a pedido; retención con purga diaria en el trabajador; linaje ☑ | Pruebas: huella distinta → rechazo; el crudo no queda en ningún lado; eliminar borra archivos (incluidos los modelos derivados) y conserva la ficha; purga de vencidos; todo auditado; rutas solo desde ids (path traversal imposible) |
| 6B.4 Servicio `trainer` + cola `entrenamiento` (SKIP LOCKED, tiempo máximo, intentos, recuperación, latido): pipeline y búsqueda **idénticos** al experimento (`risqit_exp`) sobre las mismas filas para RF, XGBoost, QSVC y SVM (control); modelos en `lab/modelos/` con huella ☑ | Pruebas: con un conjunto sintético chico, los hiperparámetros, las predicciones y el F1 de CV coinciden con correr `risqit_exp` directamente; falla inducida → `fallido` sin afectar nada más; una sola tarea a la vez |
| 6B.5 Clasificación de un conjunto (cola `clasificacionConjunto`) y comparación: CV (F1, tiempos, hiperparámetros), conteos por clase y modelo, desacuerdos, tiempo por flujo; con etiqueta: F1, precisión, recall y matriz de confusión por modelo; vista partida clásicos (RF, XGBoost, SVM rotulado control) vs. cuántico (QSVC) ☑ | Pruebas: métricas iguales a las de scikit-learn sobre el mismo resultado; atributos faltantes → rechazo antes de encolar; resultados nunca visibles en el tablero del experimento |
| 6B.6 Alertas: creación (API y trabajador), severidad calculada, estados, asignación, comentarios, auditoría ☑ | Pruebas: 3/2/1 modelos con ataque → alta/media/baja; el QSVC que llega después actualiza la severidad; una alerta por solicitud; transiciones válidas; todo auditado |
| 6B.7 Retroalimentación: veredicto al cerrar una alerta y desde el historial; exportación CSV para reentrenar ☑ | Pruebas: falso positivo ⇒ `Benigno`; clase coherente con la tarea; el CSV exportado se puede volver a subir como conjunto |
| 6B.8 Simulación en vivo: reproduce el conjunto de prueba a 1–20 flujos/s por el pipeline normal (origen `simulacion`), genera alertas; una a la vez; inicio y fin auditados; feed por consulta periódica (`after_id`) ☑ | Pruebas: tasa respetada (±10 %); una segunda simulación se rechaza; detener corta en ≤ 1 s |
| 6B.9 Estado del sistema: colas, fallidos y reintentos, latido de los trabajadores, modelos cargados y caché, tiempos medios por modelo ☑ | Prueba con datos sintéticos |
| 6B.10 Reportes CSV (comparación, historial, alertas, retroalimentación) con protección contra inyección de fórmulas (`=`, `+`, `-`, `@`, tab y CR al inicio) ☑ | Pruebas de inyección y de que cada exportación queda auditada |
| **Cierre** ☑ | Seguridad de las subidas (tamaño, CSV malformado, inyección de fórmulas, path traversal); suite completa en Docker (150 + 183 + 1); lint; `make smoke-real`; **contrato v2 congelado (`docs/openapi.json`, 2.0.0, 61 operaciones) → pausa para tu revisión** |

## Incremento 7 — Interfaz (RNF-06, RNF-07) ☑ (23/11; `docs/checkpoints/7-9-cierre.md`)

| Tarea | Criterio de finalización |
|---|---|
| 7.1 Tipos con `openapi-typescript`, cliente, TanStack Query, router, **barra lateral** agrupada — *Monitoreo:* Panel, Alertas, Simulación en vivo · *Análisis:* Clasificar, Historial · *Laboratorio:* Conjuntos de datos, Entrenamientos, Comparación · *Administración:* Usuarios, Perfiles, Auditoría, Modelos, Configuración, Estado del sistema —; los ítems sin permiso se ocultan (la autorización es del servicio) ☑ | Vitest: la barra muestra exactamente los ítems de cada perfil sembrado |
| 7.2 Inicio de sesión + Tablero (filtros, tabla de 3 modelos, matriz de confusión, métricas por clase) ☑ | Estados de carga y error visibles |
| 7.3 Clasificación (3 pestañas; polling del QSVC; etiqueta real en los flujos de prueba; rótulos y tooltip del puntaje) ☑ | Validación que indica qué atributo falla |
| 7.4 Historial (desacuerdos resaltados, veredicto), Configuración, Modelos, Usuarios, **Perfiles** (permisos por perfil), Auditoría ☑ | Cada pantalla y acción aparece solo con su permiso; el perfil Auditor no ve ningún control de modificación |
| 7.4b Alertas (lista, filtros, detalle con comentarios, asignación, cierre con veredicto), Simulación en vivo (tasa, inicio y fin, feed), Estado del sistema ☑ | Estados de carga y error visibles |
| 7.4c Laboratorio: Conjuntos de datos (límites visibles antes de elegir el archivo, informe previo con checklist, confirmación, ficha, eliminación), Entrenamientos (estado y progreso), Comparación en pantalla partida (clásicos vs. cuántico) ☑ | El botón de confirmar solo se habilita si el checklist pasa entero |
| 7.4d Reportes: botones de exportación CSV y vista imprimible (guardar como PDF desde el navegador) de comparación, historial, alertas y retroalimentación ☑ | Se ven bien impresos (CSS de impresión) |
| 7.5 Playwright: funciones Must en Chromium, Firefox y Edge (P13) ☑ | Los 3 navegadores en verde: 46 pruebas (15 × 3 + preparación), más 7 de encabezados de seguridad por navegador desde el 9.2. Edge se instala dentro de la imagen de Playwright (sin `sudo` en WSL): P13 resuelto sin contingencia |

## Incremento 8 — Should y Could (RF-CLA-02, RF-TAB-02, RF-TAB-03) ☑ (23/11; `docs/checkpoints/7-9-cierre.md`, anexo)

| Tarea | Criterio de finalización |
|---|---|
| 8.1 Lote CSV: límite de tamaño, resumen estadístico, tope configurable de filas para el QSVC — **servicio hecho en el 6; pantalla (pestaña "Lote CSV") hecha en el 7** ☑ | Tests: archivo excedido → 413; filas inválidas informadas |
| 8.2 Curvas de F1 macro vs. tamaño y vs. desbalance ☑ | Se ven en el tablero |
| 8.3 Importancia por permutación: top 15 con desvío + aclaración sobre atributos correlacionados ☑ | Se ve en el tablero (solo RF y XGB) |
| 8.4 Mapa de calor tamaño × proporción (solo binaria) ☑ | Se ve en el tablero |

## Incremento 9 — Cierre ☑ (23/11; `docs/checkpoints/7-9-cierre.md`)

| Tarea | Criterio de finalización |
|---|---|
| 9.1 README en español (requisitos, un solo comando, grilla local/Colab, registrar modelos, regenerar `results/`) ☑ (más Ley 25.326 y limitaciones) | Revisado por vos |
| 9.2 Encabezados de seguridad en nginx (CSP, HSTS, nosniff, frame-ancestors) ☑ | `e2e/headers.spec.ts` (SPA, API, errores, sin violaciones de CSP, HTTP → HTTPS) y curl en `clean_clone_check.sh` |
| 9.3 RNF-05: clon limpio + `docker compose up --build` ☑ (`scripts/clean_clone_check.sh`) | Ejecutado y documentado |
| 9.4 ☑ `docs/TRAZABILIDAD.md` (cada RF/RNF y cada requisito del alcance ampliado → prueba) + resumen final (cantidad de pruebas, duración, limitaciones: TLS autofirmado, lista local de contraseñas, simulación sin ruido) + sección de protección de datos (Ley 25.326) | Entregado |

## Ronda del 24/11 — antes de las capturas de la tesis (contrato 2.4.0) ☑

Contraste de avisos (WCAG AA con axe-core), recuperación de contraseña por correo (Gmail o Mailpit,
migración `0005`, `db-schema.md` §19), barra lateral sin lema y con jerarquía de superficies en el
tema oscuro, matriz de confusión rediseñada, Clasificar con panel de resultado, atributos y
«Modificar y reclasificar», Usuarios/Perfiles/Configuración/Modelos con menú ⋯ y paneles,
exportaciones CSV y PDF, revisión de cada pantalla por perfil y título de pestaña. Detalle:
`docs/checkpoints/ronda-24-11.md`.

## Contraseñas y matriz (contrato 2.5.0) ☑

Cambio obligatorio de contraseña en el primer ingreso y tras un restablecimiento por un
administrador (migración `0006`, `db-schema.md` §20), correo obligatorio al crear usuarios, lista
de requisitos en vivo con medidor y «Mostrar contraseña» en los cinco lugares donde se elige una
contraseña, y ajustes de la matriz de confusión. Detalle: `docs/checkpoints/ronda-24-11.md`.

## Ronda de pruebas del 25/11 (contratos 2.5.1 y 2.6.0) ☑

Correo que se cambia pero no se borra (2.5.1). Bloqueante: tras un reinicio de Docker Desktop + WSL
los montajes quedaron vacíos y ningún modelo activo cargaba; ahora se detecta, se informa y el
contenedor se reinicia solo, con autocomprobación en `make up`, `make e2e` y `make smoke-real`.
Migración `0007` (desbloqueo auditado y cambio obligatorio para los usuarios viejos que nunca
ingresaron), aviso de bloqueo en el inicio de sesión, menús en un popover, prueba de punta a punta
del Analista y archivos de ejemplo. Detalle: `docs/checkpoints/ronda-25-11.md`.

---

## Calendario orientativo (entrega 30/11)

| Fechas | Incrementos |
|---|---|
| 14–16/11 | 0, 1, 2 → lanzar `make grid` ☑ |
| 17–18/11 | 2 (cierre), 3 (grilla extendida, estadística, desbalance) ☑ |

**Calendario revisado (23/11, segunda versión, con el alcance ampliado; termina el 29/11).** Pausas obligatorias: diseño de 6B (hoy), contrato v2 (fin de 6B).

| Fecha | Trabajo |
|---|---|
| 23/11 | 4, 5 y 6 ☑; caché del QSVC (P30) ☑; diseño de 6B → **revisión** |
| 23/11 (noche) | 6B completo ☑ → **contrato v2 congelado, revisión** |
| 24/11 | 7.1–7.4 (base, barra lateral, tablero, clasificar, historial, administración) |
| 25/11 | 7.4b–7.4d (alertas, simulación, estado, laboratorio, comparación, reportes) |
| 26/11 | 7.5 Playwright en Chromium, Firefox y Edge; 8.2–8.4 en el tablero |
| 27/11 | 9 (README con Ley 25.326, encabezados de seguridad, RNF-05 en un clon limpio, trazabilidad, resumen final) |
| 23/11 (noche, adelantado) | Contrato 2.1.0 aprobado; 7 ☑ y 9 ☑. 7 y 9 aprobados; 8.2–8.4 ☑ y puertos a pedido (contrato 2.2.0) |
| 28–29/11 | Margen |
| 30/11 | Entrega (sin trabajo planificado) |

**Riesgo:** el margen es de dos días. Si algo se atrasa más, propongo recortar en este orden (sin tocar ningún Must de la especificación original):
1. Playwright de las pantallas nuevas solo en Chromium (los Must originales siguen en los tres navegadores).
2. Feed de la simulación por consulta periódica, sin animaciones.
3. Vista imprimible solo de la comparación y las alertas.
