# Prompt para Claude Code — RisQit

> Pegalo completo en Claude Code, abierto dentro de `~/risqit` (WSL). Antes, ajustá la sección "Decisiones" si cerraste alguna distinto.

---

Vas a construir **RisQit**, el sistema de mi Trabajo Integrador Final (Licenciatura en Sistemas de Información). Es un sistema híbrido clásico-cuántico de detección de intrusiones de red sobre CIC-IDS2017 que compara Random Forest, XGBoost y un QSVC simulado bajo un protocolo común. Tiene dos componentes: un **módulo experimental reproducible** y una **aplicación web** que expone los modelos ya entrenados. La aplicación nunca entrena.

Trabajo sola, en una PC de escritorio: Intel Core i7 de 11.ª generación, 32 GB de RAM, SSD de 1 TB y GTX 1050, con Windows 11 + WSL 2 (24 GB asignados) + Docker Desktop. **Todo el cómputo experimental va en CPU** (no uses la GPU para XGBoost: la comparación de costo entre paradigmas tiene que ser en el mismo hardware). La entrega es el 30/11/2026, así que priorizá que funcione, con la calidad que pido abajo, por encima de la sofisticación.

## Reglas de trabajo

1. **Primera tarea:** leé todo este prompt, creá `CLAUDE.md` con las reglas y decisiones permanentes del proyecto, creá `docs/PLAN.md` con los incrementos de abajo desglosados en tareas con su criterio de finalización, y **frená** para que lo revise.
2. Trabajá **un incremento por vez**. Al cerrar cada uno: corré la suite completa, mostrame qué quedó, qué comandos usar para probarlo y qué decisiones tomaste, y frená. No empieces el siguiente sin mi confirmación.
3. **Nunca inventes resultados experimentales.** No escribas cifras de métricas en código, documentación ni fixtures como si fueran reales. Los datos de prueba se generan sintéticamente y se identifican como tales.
4. Si algo de esta especificación es ambiguo, contradictorio o técnicamente inviable, decímelo con tu propuesta antes de implementarlo. No lo resuelvas en silencio.
5. Antes de fijar versiones, verificá la compatibilidad real entre Python 3.12, Qiskit 2.x, qiskit-machine-learning (0.9.x, que es la línea compatible con Qiskit 2.x; ahí los mapas de características son funciones, como `zz_feature_map`), scikit-learn y XGBoost. Fijá versiones exactas.
6. Código y comentarios en inglés; interfaz, mensajes al usuario y documentación en español.
7. Commits chicos y descriptivos por tarea (no hagas push).

## Stack (fijo, viene del documento)

- **Módulo experimental:** Python 3.12, `uv` (pyproject + uv.lock), pandas/pyarrow, scikit-learn, XGBoost, Qiskit + qiskit-machine-learning, statsmodels, SciPy, scikit-posthocs, matplotlib, PyYAML.
- **Servicio:** FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, PostgreSQL 16 (psycopg 3), argon2-cffi, joblib. El trabajador cuántico usa la misma imagen que la API.
- **Interfaz:** React + TypeScript + Vite, React Router, TanStack Query, Recharts, tipos generados desde el OpenAPI con `openapi-typescript`.
- **Entorno:** Docker + Docker Compose, Git, nginx como proxy inverso con TLS autofirmado, Makefile.
- **Pruebas:** pytest (experimental + servicio + integración), Vitest (mínimo), Playwright (Chromium, Firefox, Edge).
- scikit-learn, XGBoost, Qiskit y qiskit-machine-learning deben tener **versiones idénticas** en `experiment/` y `backend/`: usá un `constraints.txt` compartido y agregá un test que compare los lockfiles.

## Estructura del repositorio

```
CLAUDE.md, docker-compose.yml, .env.example, Makefile, constraints.txt
config/experiment.yaml
experiment/   (paquete risqit_exp + tests)
backend/      (paquete app: api, services, db, registry, worker, security, cli + alembic + tests)
frontend/
infra/nginx/, infra/certs/ (ignorado)
data/ (ignorado: raw/, processed/)
artifacts/ (ignorado)
results/ (tablas y figuras exportadas)
docs/
```

## Decisiones (valores por defecto; todo configurable en `config/experiment.yaml`)

- **Grilla (decidida):**
  - **Binaria: factorial completo**, tamaños {250, 500, 1000, 2000} × proporción de ataque {0.50, 0.20, 0.10, 0.05} = 16 condiciones.
  - **Multiclase: dos ejes**, 7 condiciones: eje volumen = {250, 500, 1000, 2000} con 0.50 fijo; eje desbalance = 2000 con {0.50, 0.20, 0.10, 0.05}; comparten la condición 2000/0.50, que se entrena una sola vez.
  - El diseño de cada tarea se declara en el YAML (`design: factorial | two_axes`).
- **Multiclase:** benigno + 6 familias (DoS, DDoS, PortScan, FuerzaBruta, Web, Botnet). Infiltración y Heartbleed solo cuentan como "ataque" en la tarea binaria. En multiclase, la proporción de ataque se reparte **en partes iguales** entre las 6 familias.
- **Control de viabilidad (salvaguarda):** antes de entrenar, el arnés verifica que cada clase tenga al menos 10 muestras en la submuestra. Si no se cumple, la condición se marca como `inviable` con el motivo y no se entrena. Con la grilla decidida no debería pasar en ninguna condición; si pasa, avisame.
- **Reporte de variabilidad:** toda métrica de CV se informa como media ± desvío estándar entre pliegues.
- **Conjunto de prueba común:** 10.000 flujos, estratificado, mínimo 100 por familia multiclase, disjunto del pool de entrenamiento, semilla 42.
- **Validación:** CV estratificada de 5 pliegues, semilla 42 en todo. La selección de hiperparámetros es solo dentro de la CV; el conjunto de prueba se usa una única vez.
- **Pipeline común:** `StandardScaler → PCA(n_components=8) → MinMaxScaler(feature_range=(0, π))`, ajustado solo con el pliegue de entrenamiento y serializado junto con cada modelo.
- **RF:** grilla acotada (n_estimators ∈ {100, 200}, max_depth ∈ {10, 20, None}, min_samples_leaf ∈ {1, 2}). Convergencia: árboles agregados de a 25 con `warm_start`, registrando el error de validación; el indicador es la cantidad de árboles desde la cual el error se estabiliza (definí el criterio de estabilización y documentalo).
- **XGBoost:** grilla acotada (max_depth ∈ {4, 6}, learning_rate ∈ {0.05, 0.1}, máximo 500 rondas) con early stopping sobre el pliegue de validación. Convergencia = `best_iteration`. El modelo final se reentrena con el promedio de rondas. Persistí el LabelEncoder.
- **QSVC:** armalo a mano para medir los tiempos por separado y no serializar objetos de Qiskit:
  - `zz_feature_map(8, reps=2, entanglement="linear")` y `FidelityStatevectorKernel` (simulación exacta de vector de estado, sin ruido) aplicado sobre `X * bandwidth`, con bandwidth ∈ {0.1, 0.25, 0.5, 1.0}, seleccionado en la CV.
  - Matriz de kernel calculada explícitamente (tiempo registrado aparte) + `sklearn.svm.SVC(kernel="precomputed")`, con C ∈ {1, 10}.
  - El kernel se recalcula por pliegue, porque las características dependen del pipeline ajustado en cada uno.
  - Convergencia = `n_iter_` del SVC; para expresarla como fracción, usá un `max_iter` explícito y configurable.
  - Control de concentración: desvío estándar de los valores fuera de la diagonal; si es menor que 0.01, `flag_kernel_concentrado=true` en el manifiesto.
  - La profundidad del circuito se obtiene del objeto circuito, no se calcula a mano.
  - El artefacto guarda: pipeline, SVC, características de entrenamiento ya transformadas (necesarias para la inferencia), configuración del mapa y clases.
- **Puntaje (decidido):** RF y XGB → `predict_proba` de la clase predicha, rotulado "Probabilidad (no calibrada)". QSVC → `decision_function` (en multiclase, el valor de la clase predicha con `decision_function_shape="ovr"`), rotulado "Margen de decisión", con un tooltip que explique que no es una probabilidad. **No** usar `probability=True` (Platt): puede contradecir a `predict` y no es confiable con submuestras chicas. La curva PR de la binaria se calcula con estos puntajes (solo necesita el orden).
- **Importancia de atributos (Could, decidida):** importancia **por permutación sobre los atributos originales**, permutando cada columna cruda y pasándola por el pipeline completo (escalado → PCA → modelo), con `sklearn.inspection.permutation_importance`, `scoring="f1_macro"`, `n_repeats=5` y semilla 42, sobre una muestra estratificada de 2.000 flujos del conjunto de prueba. Solo RF y XGB. Se calcula en el módulo experimental y se guarda en el manifiesto (media y desvío por atributo); la aplicación solo la muestra (top 15). La interfaz aclara que los atributos muy correlacionados se reparten la importancia.

## Incrementos

### Incremento 0 — Esqueleto y contenedores
- Monorepo, `.gitignore`, `.env.example`, Makefile (`up`, `down`, `logs`, `certs`, `test`, `prepare`, `grid-smoke`, `grid`, `stats`, `report`, `fmt`, `lint`).
- `docker-compose.yml` con estos servicios:
  - `db` (postgres:16-alpine, volumen `pgdata`, healthcheck con pg_isready, sin puertos publicados)
  - `migrate` (alembic upgrade head, one-shot)
  - `api` (uvicorn, usuario no root, healthcheck `/api/health`)
  - `worker` (`python -m app.worker`)
  - `web` (build multi-stage Node → nginx; sirve la SPA, hace de proxy de `/api`, termina TLS en 443 y redirige el 80)
- `./artifacts` montado **de solo lectura** en api y worker.
- `depends_on` con condiciones de salud. Perfil `test` con un Postgres efímero; perfil `experiment` opcional para correr la grilla en Docker.
- `make certs` genera el certificado autofirmado con openssl.
- Criterio de cierre: `docker compose up -d --build` desde cero levanta todo y `https://localhost` muestra una página placeholder; `/api/health` responde.

### Incremento 1 — Base experimental (RF-EXP-01)
- `prepare`: une los 8 CSV de `data/raw/` leyendo los numéricos como float32, normaliza encabezados, elimina la columna duplicada de longitud de encabezados forward, corrige las etiquetas de ataques web con una tabla explícita y aplica las reglas de depuración (duplicados, ±inf/NaN, quita Flow ID, IPs de origen y destino, puerto de origen y timestamp).
- Registra cuántas filas elimina cada regla, por clase, en `results/depuracion.csv`.
- Agrupa en familias, separa el conjunto de prueba común y guarda Parquet + huellas SHA-256 + `data/processed/schema.json` (atributos esperados, tipos y orden: es el esquema que después usa el validador de la API).
- Generador de submuestras y particiones por condición, con huellas.
- Tests: reproducibilidad de particiones (dos corridas → mismas huellas), conjunto de prueba disjunto, pipeline sin filtración y depuración con un dataset sintético chico.

### Incremento 2 — Modelos y arnés (RF-EXP-02, RF-EXP-03)
- Los tres modelos con la especificación de arriba.
- Arnés reanudable: saltea las condiciones con resultado, registra las fallidas y sigue, y guarda métricas por pliegue y en prueba (accuracy, precision, recall y F1 en macro, micro y por clase), matriz de confusión, curva PR en binaria, tiempo de entrenamiento, tiempo de kernel, inferencia por muestra, iteraciones, hiperparámetros elegidos, flags y predicciones sobre todo el conjunto de prueba.
- Exporta `artifacts/<version_id>/{model.joblib, manifest.json, test_predictions.parquet}`. El manifiesto incluye la configuración, la semilla, las versiones de las bibliotecas, la huella del joblib y las huellas de las particiones.
- `make grid-smoke` (solo 250 con 50 %, ambas tareas) tiene que correr en pocos minutos.
- Paralelismo: los pliegues y condiciones se pueden correr en paralelo con joblib (`n_jobs` configurable), cuidando que el uso de memoria entre en ~20 GB. Registrá `n_jobs` en el manifiesto, porque afecta los tiempos medidos; **para las mediciones de tiempo, cada modelo se entrena con la misma cantidad de hilos.**
- Como contingencia, un notebook `experiment/colab_runner.ipynb` que instale las versiones fijadas e importe el mismo paquete (sin copiar código).
- Script aparte de referencia: RF y XGB sobre el pool completo con todos los atributos, informado por separado.
- Importancia por permutación para RF y XGB al cerrar cada condición.
- Tests: manifiesto completo, la huella cambia si se altera el joblib, QSVC mínimo (2 qubits, 20 muestras) de punta a punta y el flag de kernel concentrado con un caso forzado.

### Incremento 3 — Estadística y exportación para el capítulo 7
- `stats`: McNemar + ajuste de Holm (statsmodels), Friedman (SciPy) y Nemenyi (scikit-posthocs), α = 0.05, todo sobre los resultados guardados.
- `report`: en `results/`, CSV y PNG a 300 dpi para desempeño (7.2), curvas de F1 macro vs. tamaño (7.3), recall y F1 de las clases de ataque vs. desbalance (7.4), mapa de calor de F1 macro tamaño × proporción por modelo (solo la binaria, que es factorial), convergencia como fracción del máximo y costo computacional (7.5), tests estadísticos y condiciones inviables. Etiquetas de los gráficos en español.

### Incremento 4 — Base de datos, autenticación y seguridad (RF-AUT-01, RF-AUT-02, RNF-01)
- Modelos SQLAlchemy + migraciones: `usuarios`, `sesiones`, `auditoria`, `versiones_modelo`, `modelo_activo`, `metricas`, `predicciones_prueba`, `lotes`, `clasificaciones`, `resultados_clasificacion` (con estado, intentos, error y tomado_en: es también la cola).
- Argon2id; contraseña de 12 caracteres como mínimo, contrastada con una lista local de contraseñas comunes, sin reglas de composición.
- Sesiones del lado del servidor: token aleatorio, en la base se guarda solo su hash; cookie `HttpOnly; Secure; SameSite=Strict` firmada con `SESSION_SECRET`; vencimiento a los 30 min de inactividad; el logout la revoca en la base.
- 5 intentos fallidos consecutivos → bloqueo de 15 min, siempre con un mensaje genérico.
- Verificación de `Origin` en los métodos que modifican datos.
- Dependencia única `require_role(...)` en todas las rutas. Roles: analista y admin.
- Auditoría de logins, fallos, logout, cambios de modelo activo y gestión de usuarios.
- CLI `python -m app.cli create-admin`.
- Tests de todos los rechazos.

### Incremento 5 — Registro de modelos, métricas y contrato (RF-TAB-01, RF-CFG-01, RNF-02)
- Escaneo de `/artifacts`: verifica el SHA-256 **antes** de `joblib.load` y rechaza el artefacto (y lo audita) si no coincide.
- Carga las métricas y las predicciones precalculadas a la base y mantiene en memoria las versiones activas; el cambio de modelo activo es atómico (base + memoria).
- Todas las rutas del contrato, documentadas en OpenAPI: auth, metrics/summary, metrics/{id}, metrics/curves, metrics/{id}/importance, test-flows, classify/test-flow, classify/manual, classify/batch, classifications/{id}, history, models, config/active, models/scan, users, audit, health.
- Exportá `docs/openapi.json` y frená para que lo revise: **una vez aprobado, el contrato queda congelado**.

### Incremento 6 — Clasificación y trabajador cuántico (RF-CLA-01, RF-HIS-01, RNF-03, RNF-04)
- Flujo de prueba: respuesta inmediata con las predicciones precalculadas de los 3 modelos + la etiqueta real.
- Registro manual: una fila CSV pegada, validada contra `schema.json`. Si no es válida, la respuesta lista los atributos faltantes o inválidos. RF y XGB responden en el momento; el QSVC se encola como `pendiente`.
- Trabajador: toma tareas con `FOR UPDATE SKIP LOCKED` en una sola sentencia atómica; corre cada tarea en un subproceso con 60 s de límite; reintenta hasta 3 veces y después la marca como `fallido` con el error; al arrancar, recupera las tareas colgadas en `en_proceso`.
- Historial filtrable por período, modelo, origen y clase, paginado.
- Tests: integración de punta a punta con un QSVC mínimo; falla inducida en el trabajador → los resultados clásicos siguen registrados; clasificación clásica en menos de 2 s.

### Incremento 7 — Interfaz (RNF-06, RNF-07)
- Pantallas: Inicio de sesión, Tablero, Clasificación (pestañas: flujo de prueba / registro propio / lote), Historial, Configuración y, para el admin, Usuarios y Auditoría. Barra de navegación común; todo en español.
- **Tablero:** filtros (tarea, promedio, tamaño, proporción); tabla con los 3 modelos lado a lado (métricas + tiempos); matriz de confusión y métricas por clase de cada modelo.
- **Clasificación:** una fila por modelo con clase, puntaje, tiempo y estado; el QSVC muestra "En proceso…" con polling. Para los flujos de prueba se muestra la etiqueta real.
- **Historial:** desacuerdos entre modelos resaltados.
- **Configuración:** modelo activo por algoritmo y tarea + parámetros de entrenamiento del manifiesto (solo el admin puede cambiar).
- Estados de carga y error siempre visibles; validación que dice qué atributo falla.
- Playwright: las funciones Must en Chromium, Firefox y Edge.

### Incremento 8 — Should y Could (RF-CLA-02, RF-TAB-02, RF-TAB-03)
- Lote CSV con límite de tamaño, resumen estadístico y QSVC encolado con un tope de filas configurable.
- Curvas de F1 macro vs. tamaño y vs. desbalance.
- Importancia de atributos por permutación (calculada en el incremento 2 y guardada en el manifiesto): barras horizontales con el top 15 y su desvío.
- Mapa de calor tamaño × proporción en el tablero (solo la binaria).

### Incremento 9 — Cierre
- README en español: requisitos, puesta en marcha con un solo comando, cómo correr la grilla (y en Colab como contingencia), cómo registrar modelos y cómo regenerar `results/`.
- Encabezados de seguridad en nginx (CSP, HSTS, nosniff, frame-ancestors).
- Verificación de RNF-05: clon limpio + `docker compose up --build`.
- Resumen final: suite completa (cantidad de pruebas y duración), limitaciones conocidas (TLS autofirmado, lista local de contraseñas, simulación sin ruido) y la trazabilidad de cada RF/RNF hacia su prueba en `docs/TRAZABILIDAD.md`.

Empezá por la primera tarea: `CLAUDE.md` + `docs/PLAN.md`, y frená.
