# CLAUDE.md — RisQit

**Plataforma de experimentación de código abierto** para comparar clasificadores clásicos y cuánticos simulados en la detección de intrusiones (CIC-IDS2017; TIF, Lic. en Sistemas de Información). **Replanteo del 01/12 (`docs/decisiones-replanteo.md`): no es un IDS operativo; sin alertas, veredictos ni simulación en vivo; el experimento de la tesis es el "experimento de referencia" y los usuarios corren sus experimentos en el laboratorio ("Experimentos" en la UI).** Compara **Random Forest**, **XGBoost** y un **QSVC simulado** bajo un protocolo común. Dos componentes: **módulo experimental reproducible** (`experiment/`) y **aplicación web** (`backend/` + `frontend/`) que expone modelos ya entrenados. **La aplicación nunca entrena con los datos del experimento ni escribe en `/artifacts`; el laboratorio (incremento 6B) entrena modelos de usuario aislados en `./lab`** (regla actualizada el 23/11).

Especificación completa: `docs/PROMPT_CLAUDE_CODE.md` y `docs/GUIA_DESARROLLO_RISQIT.md`. Plan y estado: `docs/PLAN.md`.
Entrega: **30/11/2026**. Prioridad: que funcione con la calidad pedida, por encima de la sofisticación.

## Reglas de trabajo (permanentes)

1. **Un incremento por vez.** Al cerrar cada uno: correr la suite completa, informar qué quedó, comandos para probarlo y decisiones tomadas, y **frenar**. No empezar el siguiente sin confirmación explícita.
2. **Nunca inventar resultados experimentales.** Ninguna cifra de métricas en código, documentación ni fixtures presentada como real. Los datos de prueba se generan sintéticamente y se rotulan como tales (`synthetic_*`, comentario o campo `synthetic: true`).
3. **Ambigüedades, contradicciones o inviabilidades:** avisar con una propuesta **antes** de implementar. Nunca resolver en silencio.
4. **Versiones exactas**, verificadas contra la compatibilidad real (Python 3.12, Qiskit 2.x, qiskit-machine-learning 0.9.x, scikit-learn, XGBoost). scikit-learn, XGBoost, Qiskit y qiskit-machine-learning **idénticos** en `experiment/` y `backend/` vía `constraints.txt` compartido + test que compara los lockfiles.
5. **Idioma:** código, identificadores y comentarios en **inglés**; interfaz, mensajes al usuario, documentación, etiquetas de gráficos y nombres de tablas de la BD (según la especificación) en **español**.
6. **Commits chicos y descriptivos por tarea. Push to origin after every commit. Never push data, artifacts, .env or certificates.** (Reemplaza la regla original de "no hacer push"; decidido el 17/11.)
7. **Todo el cómputo experimental en CPU.** No usar GPU (tampoco en XGBoost: `device="cpu"`, `tree_method="hist"`), para que la comparación de costo sea en el mismo hardware.
8. Trabajar dentro del FS de Linux (`~/risqit`), nunca en `/mnt/c`.
9. Nada de secretos en el repo: solo `.env` (ignorado) y `.env.example`.

## Entorno

- PC: i7 11.ª gen (14 hilos asignados a WSL), 32 GB RAM (24 GB a WSL), GTX 1050 (no se usa). Windows 11 + WSL 2 (Ubuntu) + Docker Desktop.
- Python del sistema es 3.14: usar siempre **`uv`** con Python **3.12** (`uv run ...`), nunca el Python del sistema.
- Presupuesto de memoria del arnés: **~20 GB**.

## Stack (fijo)

- **Experimental:** Python 3.12, uv (pyproject + uv.lock), pandas/pyarrow, scikit-learn, XGBoost, Qiskit + qiskit-machine-learning, statsmodels, SciPy, scikit-posthocs, matplotlib, PyYAML.
- **Servicio:** FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, PostgreSQL 16 (psycopg 3), argon2-cffi, joblib. El trabajador cuántico usa la misma imagen que la API.
- **Interfaz:** React + TypeScript + Vite, React Router, TanStack Query, Recharts, tipos desde OpenAPI con `openapi-typescript`.
- **Entorno:** Docker + Compose, nginx (proxy inverso, TLS autofirmado), Makefile.
- **Pruebas:** pytest (experimental, servicio, integración), Vitest (mínimo), Playwright (Chromium, Firefox, Edge).

## Estructura

```
CLAUDE.md, docker-compose.yml, .env.example, Makefile, constraints.txt
config/experiment.yaml          # única fuente de grilla, semillas e hiperparámetros
experiment/                     # paquete risqit_exp + tests
backend/                        # paquete app: api, services, db, registry, worker, security, cli + alembic + tests
frontend/
infra/nginx/, infra/certs/ (ignorado)
data/ (ignorado: raw/, processed/)
artifacts/ (ignorado)           # <version_id>/{model.joblib, manifest.json, test_predictions.parquet}
results/                        # CSV + PNG 300 dpi para el capítulo 7
docs/
```

## Decisiones del protocolo experimental (configurables en `config/experiment.yaml`)

- **Semilla 42 en todo.** CV estratificada de 5 pliegues. Selección de hiperparámetros solo dentro de la CV; el conjunto de prueba se usa **una única vez** por modelo final.
- **Grilla binaria (`design: factorial`):** tamaños {250, 500, 1000, 2000, 4000} × proporción de ataque {0.50, 0.20, 0.10, 0.05} = 20 condiciones (4000 agregado el 18/11 tras el piloto de escala, escenario B).
- **Grilla multiclase (`design: two_axes`):** eje volumen {250, 500, 1000, 2000, 4000} con 0.50; eje desbalance 2000 con {0.50, 0.20, 0.10, 0.05}; la condición 2000/0.50 es compartida y se entrena una sola vez → 8 condiciones. **Total: 28 condiciones.**
- **Repeticiones (18/11):** 5 por condición. La repetición r (r = 0..4) usa la semilla 42 + r para la submuestra y los pliegues; el conjunto de prueba común y las semillas de los modelos quedan en 42. Cada repetición registra métricas completas, resultados de CV, tiempos, flags, recorte y predicciones de prueba (en `runs/`). **Solo la repetición 0 exporta artefactos para la aplicación** (`model.joblib` + manifiesto); el resto guarda resultados sin joblib. El arnés se reanuda por (condición, repetición). Las pruebas estadísticas del incremento 3 usarán las repeticiones (el cómo se define entonces). `grid-smoke` corre 2 repeticiones.
- **Kernel del QSVC (18/11):** `FidelityStatevectorKernel` de Qiskit tal cual. La variante vectorizada (mismas fidelidades con un producto de matrices) queda solo como medición en `results/piloto_escala.csv`, para la discusión de costos.
- **Familias (ambas tareas, 17/11):** benigno + 6 familias de ataque (DoS, DDoS, PortScan, FuerzaBruta, Web, Botnet); en **las dos tareas** la proporción de ataque se reparte en partes iguales entre las 6. **Infiltración y Heartbleed no se usan en ninguna tarea:** quedan en el pool sin etiqueta de tarea, nunca se muestrean ni se evalúan (la prueba no tiene ninguna).
- **Viabilidad:** antes de entrenar, cada clase debe tener ≥ 10 muestras en la submuestra; si no, la condición queda `inviable` con motivo y no se entrena (y hay que avisar).
- **Conjunto de prueba común:** 10.000 flujos, estratificado, ≥ 100 por familia multiclase, disjunto del pool de entrenamiento, semilla 42.
- **Variabilidad:** toda métrica de CV se informa como media ± desvío estándar entre pliegues.
- **Pipeline común:** `(float64) → StandardScaler → PCA(n_components=8) → MinMaxScaler(feature_range=(0, π), clip=True)`, ajustado solo con el pliegue de entrenamiento y serializado con cada modelo. El cast a float64 (con `np.asarray`, sin depender de `risqit_exp`) evita perder precisión. **Recorte (17/11):** los valores fuera de [0, π] se recortan para los tres modelos; el porcentaje recortado se registra por condición y partición (pliegues de validación y prueba) en `results/recorte_pipeline.csv` y en cada manifiesto.
- **RF:** n_estimators ∈ {100, 200}, max_depth ∈ {10, 20, None}, min_samples_leaf ∈ {1, 2}. Convergencia: árboles de a 25 con `warm_start`, registrando el error de validación; indicador = cantidad de árboles desde la que el error se estabiliza (criterio documentado en `docs/PLAN.md`).
- **XGBoost:** max_depth ∈ {4, 6}, learning_rate ∈ {0.05, 0.1}, máx. 500 rondas, early stopping sobre el pliegue de validación. Convergencia = `best_iteration`. Modelo final reentrenado con el promedio de rondas. Persistir el LabelEncoder.
- **QSVC (armado a mano, sin serializar objetos de Qiskit):** `zz_feature_map(8, reps=2, entanglement="linear")` + `FidelityStatevectorKernel` (vector de estado exacto, sin ruido) sobre `X * bandwidth`, bandwidth ∈ {0.1, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0} (grilla extendida, P25; 0.1 y 0.25 podadas con reutilización de puntajes, P26); matriz de kernel explícita (tiempo aparte) + `SVC(kernel="precomputed")`, C ∈ {1, 10, 100, 1000}; kernel recalculado por pliegue. Convergencia = `n_iter_` con `max_iter` explícito y configurable. Concentración: desvío de los valores fuera de la diagonal < 0.01 → `flag_kernel_concentrado=true`. Profundidad del circuito leída del objeto circuito. Artefacto: pipeline, SVC, características de entrenamiento transformadas, configuración del mapa y clases.
- **SVM clásico (control) (17/11):** `SVC(kernel="rbf")` sobre exactamente la misma salida del pipeline (8 componentes en [0, π]), mismos pliegues, C ∈ {1, 10, 100, 1000}, gamma ∈ {"scale", 0.1, 1, 10, 30, 100} (P25), mismo `max_iter`, mismas métricas y manifiesto. Separa "método de kernel vs. árboles" de "cuántico vs. clásico"; **no es un cuarto paradigma**. Rótulo en todos lados: **"SVM clásico (control)"**. Puntaje: margen de decisión, igual que el QSVC.
- **Grilla extendida de kernel (P25–P27, 17/11):** la grilla extendida es la comparación principal de QSVC y SVM clásico (control); la original está archivada en `runs_archive/grilla-original-kernel/` (anexo). RF y XGBoost conservan sus resultados. Un modelo cuenta como hecho por el `version_id` de su propio registro, no por el hash de la configuración actual. Desbalance complementario en `runs_balanceado/` (pesos balanceados, sin artefactos). Caché de vectores de estado de Qiskit apagada.
- **Línea de base trivial (17/11):** `DummyClassifier` (`most_frequent` y `stratified`, semilla 42) por condición, evaluado en la prueba. Solo se registra en los resultados: **sin artefacto y sin exponerse en la aplicación**.
- **Selección de hiperparámetros (P21, aprobada 18/11):** F1 macro medio en los pliegues de validación; ante un empate gana el primero en el orden de la grilla.
- **Puntaje:** RF/XGB → `predict_proba` de la clase predicha, rótulo "Probabilidad (no calibrada)". QSVC → `decision_function` (multiclase: valor de la clase predicha con `decision_function_shape="ovr"`), rótulo "Margen de decisión" + tooltip aclarando que no es probabilidad. **Prohibido `probability=True` (Platt).** La curva PR binaria usa estos puntajes.
- **Importancia de atributos:** por permutación sobre los atributos originales a través del pipeline completo, `permutation_importance(scoring="f1_macro", n_repeats=5, random_state=42)`, muestra estratificada de 2.000 flujos de prueba, solo RF y XGB; se guarda en el manifiesto (media y desvío); la app muestra el top 15 y aclara que atributos correlacionados se reparten la importancia.
- **Hilos y tiempos:** cada modelo entrena con **1 hilo** (RF `n_jobs=1`, XGB `nthread=1`, BLAS/OpenMP = 1). El paralelismo es entre condiciones (procesos joblib) con **`n_jobs = 4` por defecto**, configurable y registrado en el manifiesto.
- **Depuración (decidida 14/11, detalle en `docs/PLAN.md` P1–P6):** `flow_id` propio en orden determinista antes de depurar; duplicados exactos (se deja el primero) y duplicados contradictorios (se eliminan todos) como reglas separadas; ±inf/NaN; columnas identificadoras si existen (los CSV MachineLearningCVE no las traen); **`Destination Port` eliminado como regla propia** (atajo documentado: Engelen et al., 2021; Arp et al., 2022). **Orden (P14–P16, 17/11):** se quitan columnas (duplicada, identificadoras, `Destination Port`), después ±inf/NaN, duplicados exactos y contradictorios **en float64**, después columnas constantes; recién al final se convierte a float32. Después de separar la prueba, se eliminan del pool las filas idénticas en float32 a una fila de prueba (regla 8, P15b). Cada regla se registra por clase en `results/depuracion.csv`.
- **Muestreo:** cuotas redondeadas por mayor resto con desempate determinista; cada condición usa un generador propio derivado de la semilla 42 y del id de la condición. Test común con piso de 100 por familia (descontado del benigno). P4 (asignación natural en la binaria) quedó **reemplazada** el 17/11 por la asignación en partes iguales.
- **Modelo final:** tras la CV, se reajusta pipeline + modelo con los mejores hiperparámetros sobre toda la submuestra y se evalúa una vez en el test.
- **Convergencia RF:** menor *t* (múltiplo de 25) tal que para todo *t' ≥ t*, |err(t') − err(final)| ≤ 0,005. **QSVC:** `max_iter = 100000`, convergencia = `max(n_iter_)/max_iter`, `flag_no_convergio` si llega al tope.
- **Recall por familia en la binaria (incremento 2):** sobre el conjunto de prueba se registra el recall de ataque desglosado por familia (cada flujo de prueba conoce su familia) y se guarda en el manifiesto.
- **Manifiesto:** configuración, semilla, versiones de bibliotecas, SHA-256 del joblib y de las particiones, hiperparámetros, métricas, tiempos, iteraciones, flags, `n_jobs`.

## Reglas del servicio (resumen)

- SHA-256 del artefacto verificado **antes** de `joblib.load`; si no coincide, se rechaza y se audita.
- `./artifacts` montado **de solo lectura** en `api`, `worker` y `trainer`; los datos del laboratorio van en el volumen `lab` (conjuntos procesados, modelos de usuario, resultados), con SHA-256 y rutas armadas solo con ids. Solo `web` publica puertos (443 y 80→443).
- Argon2id; contraseña ≥ 12 caracteres contra lista local de comunes, sin reglas de composición. Sesión del lado del servidor (en BD solo el hash del token), cookie `HttpOnly; Secure; SameSite=Strict` firmada con `SESSION_SECRET`, 30 min de inactividad, logout revoca. 5 fallos → bloqueo 15 min con mensaje genérico. Verificación de `Origin` en métodos que modifican. Una sola dependencia `require_permission(...)` por código de permiso en todas las rutas. **Perfiles configurables en lugar de roles fijos (P29, 23/11):** catálogo fijo de permisos, perfiles sembrados Administrador / Investigador / Lector (renombrados desde Analista / Auditor por `0008`), editables por quien tenga "gestionar perfiles"; nunca puede quedar sin ningún usuario activo con ese permiso. Esquema: `docs/db-schema.md`.
- Cola cuántica = tabla `clasificacion` (una fila por solicitud y modelo; esquema aprobado en `docs/db-schema.md`), tomada con `FOR UPDATE SKIP LOCKED` en una sentencia atómica; subproceso con 60 s de límite; 3 intentos → `fallido`; recuperación de `en_proceso` al arrancar. Una falla del trabajador nunca afecta los resultados clásicos.
- **Contrato OpenAPI v3.2.0** (76 operaciones, 02/12: «Continuar con Google» opcional (OIDC con PKCE, solo con `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET`; `usuario.sujetoGoogleUsuario`, contraseña local opcional) y recorrido guiado + página Ayuda (`usuario.fechaRecorridoUsuario`, `PUT /api/auth/me/tour`); migración `0010`, 17 tablas; RF-AUT-05, RF-AYU-01). Antes **v3.1.0** (71 operaciones, 02/12: autorregistro con `registro_usuarios` con_aprobacion/abierto/cerrado, `POST /api/auth/register`, `GET /api/auth/registration`, aprobar/rechazar solicitudes, nombre editable de los entrenamientos y filtros `q`/`user_id`; migración `0009`, 17 tablas; RF-AUT-04, RF-LAB-04). Antes **v3.0.0** (66 operaciones, 01/12, replanteo: sin `/api/alerts*`, `/api/simulation*`, veredicto ni retroalimentación; `GET /api/trainings/{id}/results`; migración `0008`). **3.0.0, 3.1.0 y 3.2.0 pendientes de revisión por la autora**. Antes: **v2.6.1** (79 operaciones), **aprobado el 24/11** (2.5.1, 2.6.0 y 2.6.1 del 25/11; 2.6.0 aprobado el 25/11), en `docs/openapi.json` (`tests/test_contract.py` lo protege, `make openapi` lo regenera solo ante un cambio aprobado); el frontend genera sus tipos desde ahí. 2.1.0 = columnas de puertos excluidas en el laboratorio + permiso `ver_todos_los_conjuntos` (cada usuario ve solo sus conjuntos); 2.2.0 = el analista puede volver a incluir un puerto por columna (`keep_ports`, registrado en la ficha y auditado); 2.3.0 = nombre completo opcional del usuario (migración `0004`, `PATCH /api/auth/me`), filtro de desacuerdos y `GET /api/history/summary` con conteos exactos; 2.4.0 = correo del usuario, recuperación de contraseña, exportaciones CSV/PDF y atributos del conjunto de prueba (migración `0005`); 2.5.0 = cambio obligatorio de contraseña (`debeCambiarContrasenaUsuario`, migración `0006`, 403 `cambio_contrasena_requerido`) y correo obligatorio al crear usuarios; 2.5.1 = el administrador puede cambiar el correo pero no borrarlo (422); 2.6.0 = `POST /api/users/{id}/unlock` (evento `desbloqueo_usuario`, migración `0007`, que además marca el cambio obligatorio de los usuarios creados antes de `0006` que nunca ingresaron); 2.6.1 = el usuario tampoco puede borrar su propio correo en Mi cuenta (422). `db-schema.md`, secciones 17 a 22. Cupo `entrenamientos_maximos_usuario` (2). Resultados del experimento de referencia versionados en `results/referencia/manifiestos.json.gz` (modelos "solo resultados" si falta el artefacto; `make reference-snapshot`).
- Inferencia del servicio en `backend/app/registry/inference.py` (sin `risqit_exp`), con paridad exacta verificada (`backend/scripts/check_inference_parity.py`). `./results` montado de solo lectura en `api`. El trabajador usa subprocesos `forkserver`.

## Comandos (a medida que existan)

`make up | check | down | logs | certs | test | test-backend | e2e | preview | create-admin | openapi | smoke-real | prepare | grid-smoke | grid | stats | report | fmt | lint` · RNF-05: `scripts/clean_clone_check.sh`

Servicios: `db`, `migrate`, `api`, `worker` (cola cuántica, caché del kernel, purga diaria), `trainer` (laboratorio), `web`. Volumen `lab` para el laboratorio. **Autocomprobación (25/11):** `make up` termina con `make check` (`python -m app.cli selfcheck`: los 6 modelos activos cargados, o «modo solo resultados» si no hay ningún artefacto). Un montaje vacío de `./artifacts`, `./results` o `./config` (Docker Desktop + WSL tras un reinicio) se informa y el contenedor sale para que Docker lo reinicie con el montaje.
