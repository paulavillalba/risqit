# RisQit — Guía de desarrollo paso a paso

Basada en los capítulos 1.6, 3, 5 y 6 del TIF. El capítulo 7 se trata como ilustrativo: el sistema genera las cifras reales y las exporta listas para reemplazarlo.

---

## 0. Decisiones de diseño (cerradas el 11/11)

1. **Grilla binaria: factorial completo.** 4 tamaños (250/500/1.000/2.000) × 4 proporciones de ataque (50/20/10/5 %) = 16 condiciones. El costo casi no sube respecto de los dos ejes, porque las condiciones caras (2.000) son las mismas, y permite ver la interacción entre poco dato y desbalance. Además, Friedman gana poder con más bloques.
2. **Grilla multiclase: dos ejes.** Volumen con 50 % fijo y desbalance con 2.000 fijo = 7 condiciones, todas viables. El cruce completo dejaba 6 condiciones con menos de 10 instancias por familia, insuficientes para la CV de 5 particiones. El ataque se reparte en partes iguales entre las 6 familias.
3. **Importancia de atributos: por permutación sobre los atributos originales,** pasando por el pipeline completo, solo para RF y XGB, calculada offline y guardada en el manifiesto.
4. **Puntaje:** probabilidad (no calibrada) en RF/XGB y margen de decisión en el QSVC, cada uno con su rótulo. Sin calibración de Platt.

**Inconsistencias del documento para corregir** (no afectan el código):
- 4.3 aparece dos veces ("vocabulario cuántico" y "de la solución").
- 6.6 está en negrita pero no es encabezado; falta 6.7 (salta de 6.6 a 6.8).
- 6.5.3 anuncia una distinción entre variables ajustadas y fijadas pero no tiene contenido ni tabla.
- 5.7 remite al RBAC del "apartado 6.4.3", que en realidad es el del kernel casi diagonal. El RBAC está en 6.6.1.
- 5.1 remite a un "apartado 3.8" (es 3.7) y a un "apartado 5.12" (no existe).
- 5.7 menciona la "Figura 6.5", que en realidad es la Figura 3.

**Calendario.** Hoy es 11/11. H4 cierra el 13/11, H5 el 20/11 y la entrega es el 30/11. La grilla completa lleva unos 4 días de cómputo. **Lo que manda:** tener el arnés funcionando con una grilla mínima en 1 o 2 días, lanzar la grilla completa en la PC y construir la aplicación mientras corre. La aplicación arranca con modelos de la grilla mínima y después se registran los definitivos sin tocar código.

---

## 1. Preparar la PC (i7 11.ª gen, 32 GB, SSD 1 TB, GTX 1050)

1. **WSL 2 + Ubuntu**: `wsl --install -d Ubuntu-24.04` (PowerShell como administradora).
2. **Memoria para WSL**: crear `C:\Users\<vos>\.wslconfig` con:
   ```ini
   [wsl2]
   memory=24GB
   processors=14
   swap=8GB
   ```
   Después, `wsl --shutdown`. Con 24 GB para WSL entran la grilla (que corre en WSL) y la aplicación en Docker al mismo tiempo, y a Windows le quedan 8 GB. Si tu i7 tiene menos de 16 hilos, poné `processors` = hilos − 2.
   **La GPU no se usa:** el kernel cuántico se simula con NumPy en CPU, y la GTX 1050 (Pascal) no está soportada por las builds actuales de Qiskit Aer GPU. XGBoost sí podría usarla, pero eso le daría al modelo clásico una ventaja de hardware en la medición del costo computacional. Los tres modelos corren en CPU.
3. **Docker Desktop** con el backend WSL 2 activado y la integración con Ubuntu habilitada.
4. **Dentro de Ubuntu (WSL):**
   ```bash
   sudo apt update && sudo apt install -y git make build-essential
   curl -LsSf https://astral.sh/uv/install.sh | sh     # gestor de Python con lockfile
   uv python install 3.12
   # Node 22 (solo para desarrollar el frontend fuera de Docker)
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs
   curl -fsSL https://claude.ai/install.sh | bash      # Claude Code (instalador nativo)
   ```
5. **Trabajar siempre dentro del sistema de archivos de Linux** (`~/risqit`), no en `/mnt/c/...`. En `/mnt/c` Docker y Python andan varias veces más lento.
6. **Dataset**: bajar `MachineLearningCSV.zip` de CIC-IDS2017 (sitio de la UNB) y descomprimir los 8 CSV en `~/risqit/data/raw/`. Esa carpeta queda fuera de Git.

---

## 2. Crear el repositorio

```bash
mkdir ~/risqit && cd ~/risqit && git init
mkdir -p data/raw artifacts docs
```

Estructura final esperada (la arma Claude Code):

```
risqit/
├── CLAUDE.md                  ← reglas permanentes para Claude Code
├── docker-compose.yml
├── .env.example               ← .env real NO se versiona
├── Makefile                   ← atajos: make up, make test, make grid...
├── config/experiment.yaml     ← grilla, semillas, hiperparámetros
├── experiment/                ← módulo experimental (Python 3.12, uv)
│   ├── pyproject.toml + uv.lock
│   ├── risqit_exp/ (prepare, splits, pipeline, models/, harness, stats, registry, export)
│   └── tests/
├── backend/                   ← FastAPI + trabajador cuántico (misma imagen)
│   ├── pyproject.toml + uv.lock
│   ├── app/ (api/, services/, db/, registry/, worker/, security/)
│   ├── alembic/
│   └── tests/
├── frontend/                  ← React + TypeScript + Vite
├── infra/nginx/               ← proxy inverso + TLS autofirmado
├── data/  (ignorado)          ← raw/ y processed/
├── artifacts/ (ignorado)      ← almacén de modelos con manifiestos
└── results/                   ← tablas y figuras exportadas para el capítulo 7
```

**Versiones compartidas.** scikit-learn, XGBoost, Qiskit y qiskit-machine-learning deben ser **idénticas** en `experiment/` y `backend/` (6.1). Se resuelve con un archivo de restricciones común (`constraints.txt`) que ambos `pyproject` respetan, más un test que compara los dos lockfiles. Qiskit Machine Learning 0.9 es la línea compatible con Qiskit 2.x; en esa versión los mapas de características pasaron a ser funciones (`zz_feature_map` en lugar de la clase).

---

## 3. Contenedores (Docker Compose)

### 3.1 Servicios

| Servicio | Imagen | Función | Expone |
|---|---|---|---|
| `db` | `postgres:16-alpine` | Persistencia + cola de clasificación cuántica | solo red interna |
| `api` | `backend/Dockerfile` | FastAPI (uvicorn) | solo red interna |
| `worker` | la misma imagen que `api` | Trabajador cuántico (`python -m app.worker`) | nada |
| `web` | `frontend/Dockerfile` (multi-stage: build con Node → nginx) | Sirve la SPA, hace de proxy de `/api` hacia `api` y termina TLS | 443 (y 80 → redirige) |
| `migrate` | la misma imagen que `api` | Corre `alembic upgrade head` y termina | nada |

Volúmenes:
- `pgdata`: datos de Postgres.
- `./artifacts:/artifacts:ro`: el almacén de modelos, **de solo lectura** para `api` y `worker`. La aplicación nunca entrena ni escribe modelos.
- `./infra/certs:/etc/nginx/certs:ro`: certificado autofirmado.

Detalles que importan:
- Solo `web` publica puertos; `db` y `api` no son accesibles desde fuera de la red de Compose.
- Contenedores con usuario no root, `restart: unless-stopped` y `healthcheck` (Postgres con `pg_isready`, la API con `/api/health`).
- `depends_on` con `condition: service_healthy`, y `api`/`worker` esperan a que `migrate` termine bien.
- Secretos en `.env` (no versionado): `POSTGRES_PASSWORD`, `DATABASE_URL`, `SESSION_SECRET`, `ADMIN_BOOTSTRAP_USER`.
- El módulo experimental **no** está en Compose como servicio permanente (6.1: entorno Python aparte). Para que la reproducibilidad sea total se agrega un perfil opcional `experiment`, que usa la misma imagen base y permite correr la grilla dentro de Docker si se quiere.
- Perfil `test` con un Postgres efímero para la suite de pytest.

### 3.2 Orden de arranque

```bash
cp .env.example .env               # completar contraseñas largas al azar
make certs                         # genera el certificado autofirmado con openssl
docker compose up -d --build       # db → migrate → api + worker → web
docker compose exec api python -m app.cli create-admin --username admin
# abrir https://localhost  (aceptar el certificado autofirmado)
```

`docker compose up --build` desde cero en otra máquina = verificación de RNF-05.

---

## 4. Módulo experimental (H2 → H4)

Se corre fuera de Docker con `uv run` (Colab/Kaggle queda como contingencia, instalando el mismo `uv.lock`).

### Paso 4.1 — Preparación (`make prepare`)
1. Unir los 8 CSV, leer los numéricos como `float32`.
2. Normalizar encabezados (quitar espacios), eliminar la columna duplicada (`Fwd Header Length.1`) y reescribir las etiquetas mal codificadas de ataques web con una tabla explícita.
3. Reglas de depuración: duplicados, ±inf/NaN, quitar Flow ID, IPs, puerto de origen y timestamp. **Registrar cuántas filas elimina cada regla y de qué clase** → `results/depuracion.csv`.
4. Agrupar en familias (DoS, DDoS, PortScan, FuerzaBruta, Web, Botnet, Infiltración, Heartbleed) y derivar las etiquetas binaria y multiclase.
5. Reservar el **conjunto de prueba común** (10.000 flujos, estratificado, mínimo 100 por familia, semilla 42). Se guarda en Parquet con un id estable por flujo y su huella SHA-256.
6. Guardar el resto como "pool de entrenamiento" en Parquet.

### Paso 4.2 — Particiones
Para cada condición (16 binarias + 7 multiclase) se genera la submuestra con la asignación por estratos que corresponda y sus 5 particiones estratificadas (semilla 42). Cada partición se guarda con su huella. **Test:** dos ejecuciones producen huellas idénticas (RF-EXP-01).

### Paso 4.3 — Pipeline común
`StandardScaler → PCA(8) → MinMaxScaler(0, π)`, ajustado **solo** con el pliegue de entrenamiento. El mismo objeto se serializa con cada modelo.

### Paso 4.4 — Modelos
- **Random Forest**: grilla acotada; convergencia agregando árboles de a 25 con `warm_start` y registrando el error de validación.
- **XGBoost**: grilla acotada + detención temprana sobre el pliegue de validación; la convergencia es `best_iteration`. El modelo final se reentrena con el promedio de rondas.
- **QSVC**: se arma "a mano" para medir bien los tiempos y evitar serializar objetos de Qiskit:
  - `zz_feature_map(8, reps=2, entanglement="linear")`
  - `FidelityStatevectorKernel` sobre `X * bandwidth`, con bandwidth ∈ {0,1; 0,25; 0,5; 1}
  - Se calcula la matriz de kernel explícitamente (**se mide su tiempo aparte**) y se entrena `sklearn.svm.SVC(kernel="precomputed", C=…)`.
  - Convergencia: `n_iter_` del SVC (iteraciones del optimizador clásico, tal como dice 3.5).
  - Control de concentración: desvío de los valores fuera de la diagonal; si es menor que 0,01, la corrida queda marcada.
  - El kernel se recalcula en cada pliegue, porque el pipeline (y por lo tanto las características) cambia de pliegue a pliegue.

### Paso 4.5 — Arnés (`make grid` / `make grid-smoke`)
- Recorre las condiciones del YAML y es **reanudable**: saltea las que ya tienen resultado y registra las fallidas sin frenar el resto.
- Por cada modelo y condición registra métricas por pliegue y en prueba (macro, micro, por clase), la matriz de confusión, la curva PR (binaria), los tiempos (entrenamiento, kernel, inferencia por muestra) y las iteraciones.
- Guarda las **predicciones sobre todo el conjunto de prueba** (6.4.4).
- Para RF y XGB calcula la importancia por permutación sobre los atributos originales (F1 macro, 5 repeticiones, sobre una muestra de 2.000 flujos de prueba).
- Exporta un artefacto por versión: `artifacts/<id>/model.joblib` + `manifest.json` (configuración, semilla, hiperparámetros, métricas, tiempos, qubits, reps, entrelazamiento, profundidad sacada del circuito, versiones de las bibliotecas y SHA-256 del joblib y de las particiones).
- `grid-smoke` = solo 250 registros con 50 %. Sirve para probar todo el circuito en minutos.

### Paso 4.6 — Estadística (`make stats`)
Corre sobre los resultados guardados, sin reentrenar: McNemar + Holm (statsmodels), Friedman (SciPy), Nemenyi (scikit-posthocs), α = 0,05.

### Paso 4.7 — Exportar el capítulo 7 (`make report`)
Genera en `results/` las tablas en CSV y las figuras en PNG con 300 dpi, una por cada apartado: 7.2 desempeño, 7.3 volumen, 7.4 desbalance, 7.5 convergencia y costo, y el registro de depuración. Suma un mapa de calor tamaño × proporción por modelo (solo para la binaria). Así reemplazás las cifras ilustrativas por las reales directamente.

### Paso 4.8 — Referencia con el conjunto completo
Script aparte: RF y XGBoost sobre todos los atributos y el pool completo. Se informa por separado y no entra en la comparación (3.2).

---

## 5. Base de datos (PostgreSQL 16 + SQLAlchemy 2 + Alembic)

| Tabla | Contenido clave |
|---|---|
| `usuarios` | username, hash Argon2id, rol (analista/admin), activo, intentos_fallidos, bloqueado_hasta |
| `sesiones` | hash del token, usuario, creada, última_actividad, revocada |
| `auditoria` | usuario, acción (login_ok, login_fallido, logout, cambio_modelo_activo, alta_usuario…), IP, fecha, detalle JSONB |
| `versiones_modelo` | algoritmo, tarea, tamaño, proporción, ruta, sha256, manifiesto JSONB, fecha de registro |
| `modelo_activo` | (algoritmo, tarea) → versión |
| `metricas` | versión, conjunto (cv/prueba), métricas JSONB, matriz de confusión JSONB (leído de los manifiestos) |
| `predicciones_prueba` | versión, flujo_id, clase, puntaje (precalculadas) |
| `lotes` | usuario, archivo, cantidad de filas, estado, resumen JSONB |
| `clasificaciones` | usuario, fecha, origen (prueba/manual/lote), lote_id, flujo_id, datos_entrada JSONB, etiqueta_real, tarea |
| `resultados_clasificacion` | **funciona también como cola**: clasificación, versión, clase, puntaje, tiempo_ms, estado (pendiente/en_proceso/completado/fallido), intentos, error, tomado_en |

Índices sobre `(estado, creado)` en resultados y sobre `(fecha, origen)` en clasificaciones para los filtros del historial.

---

## 6. Servicio (FastAPI)

Contrato de rutas (se congela primero; el frontend genera sus tipos a partir del OpenAPI):

```
POST /api/auth/login · POST /api/auth/logout · GET /api/auth/me · POST /api/auth/password
GET  /api/metrics/summary?task=&size=&prop=&avg=
GET  /api/metrics/{version_id}            (por clase + matriz de confusión + tiempos)
GET  /api/metrics/curves?task=&axis=size|imbalance        (Should)
GET  /api/metrics/{version_id}/importance                 (Could)
GET  /api/test-flows?task=&label=&page=
POST /api/classify/test-flow   {flow_id, task}
POST /api/classify/manual      {csv_row, task}
POST /api/classify/batch       (multipart CSV)            (Should)
GET  /api/classifications/{id}         ← polling del estado del QSVC
GET  /api/history?from=&to=&model=&origin=&label=&page=
GET  /api/models · GET /api/models/{id}
PUT  /api/config/active        {algorithm, task, version_id}   [admin]
POST /api/models/scan          (registra artefactos nuevos)    [admin]
GET/POST/PATCH /api/users      [admin] · GET /api/audit [admin]
GET  /api/health
```

Comportamientos clave:
- **Registro de modelos**: lee los manifiestos, verifica el SHA-256 **antes** de `joblib.load`, rechaza el artefacto si no coincide (RNF-02) y mantiene las versiones activas en memoria. El cambio de modelo activo actualiza la base y la memoria en la misma operación.
- **Clasificación de un flujo de prueba**: respuesta inmediata con las predicciones precalculadas de los 3 modelos, más la etiqueta real.
- **Registro manual**: se pega una fila CSV; el validador la compara contra el esquema de atributos y lista los faltantes o inválidos. RF y XGB responden en el momento (< 2 s); el QSVC se encola como `pendiente`.
- **Lote**: el mismo validador. Lo clásico se resuelve al instante; lo cuántico se encola con un tope de filas configurable. Devuelve un resumen estadístico.
- **Permisos**: una sola dependencia `require_role(...)` que declaran todas las rutas.

## 7. Trabajador cuántico

Un bucle que toma tareas con:
```sql
UPDATE resultados_clasificacion SET estado='en_proceso', tomado_en=now(), intentos=intentos+1
WHERE id = (SELECT id FROM resultados_clasificacion
            WHERE estado='pendiente' ORDER BY id
            FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING *;
```
- Calcula el kernel de la muestra nueva contra las muestras de entrenamiento guardadas en el artefacto y aplica `decision_function`/`predict`.
- Tiempo máximo de 60 s por tarea (en un subproceso). Si falla o se excede, vuelve a `pendiente` hasta llegar a 3 intentos; después queda `fallido` con el error.
- Al arrancar, recupera las tareas que quedaron colgadas en `en_proceso` (por ejemplo, si se reinició el contenedor).
- Una falla del trabajador nunca afecta los resultados clásicos (RNF-04).

## 8. Interfaz (React + TS + Vite)

- React Router, TanStack Query (con polling cada 1 s mientras el QSVC esté pendiente), Recharts para los gráficos y tipos generados con `openapi-typescript`.
- Cinco pantallas con una barra común: **Inicio de sesión, Tablero, Clasificación, Historial, Configuración** (y Usuarios/Auditoría para el rol admin).
- **Tablero**: filtros de tarea, promedio y condición; tabla con los 3 modelos lado a lado; matriz de confusión y métricas por clase de cada uno; curvas e importancia de atributos cuando estén.
- **Clasificación**: 3 pestañas (flujo de prueba / registro propio / lote); una fila por modelo con clase, puntaje, tiempo y estado; el QSVC muestra "en proceso".
- **Historial**: filtros de período, modelo, origen y clase; una fila por clasificación con la clase de cada modelo y la etiqueta real, y los desacuerdos resaltados.
- Toda la interfaz en español y con el estado siempre visible (RNF-06).

## 9. Seguridad (checklist contra el 6.8)

- [ ] Argon2id (`argon2-cffi`), mínimo 12 caracteres, lista local de contraseñas comunes y sin reglas de composición.
- [ ] Sesión del lado del servidor, 30 min de inactividad, cookie `HttpOnly; Secure; SameSite=Strict`, firmada con `SESSION_SECRET`; el logout la revoca en la base.
- [ ] 5 intentos fallidos → bloqueo de 15 min, con un mensaje genérico.
- [ ] Protección CSRF: SameSite=Strict + verificación de `Origin` en los métodos que modifican datos.
- [ ] SHA-256 del artefacto antes de deserializar.
- [ ] Secretos solo por variables de entorno.
- [ ] Auditoría de logins, fallos y cambios de modelo.
- [ ] Encabezados de seguridad en nginx (CSP, HSTS, X-Content-Type-Options, frame-ancestors).
- [ ] Límite de tamaño para la subida de CSV.

## 10. Pruebas (6.9)

- **pytest, módulo experimental**: particiones reproducibles, pipeline ajustado sin filtración, manifiesto completo y control del kernel concentrado.
- **pytest, servicio**: cada ruta, incluidos los rechazos (sin sesión, sesión vencida, rol insuficiente, artefacto alterado, fila CSV inválida, bloqueo por intentos).
- **Integración**: un flujo completo hasta el resultado del trabajador, con un modelo QSVC mínimo (por ejemplo, 2 qubits y 20 muestras).
- **Falla inducida en el trabajador** → los resultados clásicos siguen registrados (RNF-04).
- **Playwright** sobre Chromium, Firefox y Edge (`channel: "msedge"`) para las funciones Must (RNF-07).
- **RNF-03**: un test que mide la clasificación clásica (< 2 s).

## 11. Cómo trabajar con Claude Code

1. Copiá `PROMPT_CLAUDE_CODE.md` a `~/risqit/docs/` y, si querés, también el TIF en `docs/`.
2. Abrí `claude` dentro de `~/risqit` y pegale el prompt. Su primera tarea es armar `CLAUDE.md` y el plan, y frenar.
3. Avanzá **un incremento por vez**. Cuando termina cada uno: corré `make test`, probalo vos, hacé `git commit` y recién después le pedís el siguiente. Si algo no te cierra, decíselo antes de seguir.
4. Apenas quede listo el incremento 2 (arnés), lanzá `make grid` en la PC y seguí con la aplicación en paralelo.
5. Cuando termine la grilla: `make stats && make report`, después `POST /api/models/scan` desde la configuración, y reemplazás el capítulo 7 con lo que quede en `results/`.
