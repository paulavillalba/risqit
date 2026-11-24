# RisQit

Sistema híbrido clásico-cuántico de detección de intrusiones sobre **CIC-IDS2017**. Trabajo
Integrador Final de la Licenciatura en Sistemas de Información.

Compara **Random Forest**, **XGBoost** y un **QSVC simulado** (kernel cuántico de fidelidad sobre
vector de estado, sin ruido), con un **SVM clásico (control)** que separa "método de kernel vs.
árboles" de "cuántico vs. clásico", bajo un protocolo experimental común. Tiene dos partes:

| Parte | Carpeta | Qué hace |
|---|---|---|
| Módulo experimental reproducible | `experiment/` (paquete `risqit_exp`) | Prepara el dataset, corre la grilla de 28 condiciones × 5 repeticiones, la estadística y exporta tablas y figuras a `results/` y modelos a `artifacts/`. |
| Aplicación web | `backend/` (FastAPI) + `frontend/` (React) | Expone los modelos ya entrenados: tablero, clasificación (flujos de prueba, registro manual, lote CSV), historial, alertas, simulación en vivo, laboratorio de conjuntos de usuario y administración. |

**La aplicación nunca entrena con los datos del experimento ni escribe en `artifacts/`.** El
laboratorio entrena modelos de usuario aislados en el volumen `lab`.

Documentación: plan y decisiones en `docs/PLAN.md`; esquema de la base en `docs/db-schema.md`;
contrato de la API en `docs/openapi.json` (2.3.0); versiones en `docs/VERSIONES.md`; trazabilidad
de requisitos en `docs/TRAZABILIDAD.md`; puntos de control de cada incremento en `docs/checkpoints/`.

---

## 1. Requisitos

| Para | Necesitás |
|---|---|
| La aplicación | Docker con Compose v2 (probado con Docker Desktop sobre Windows 11 + WSL 2), `make`, `openssl`. Puertos 80 y 443 libres. |
| El experimento | [`uv`](https://docs.astral.sh/uv/) (instala Python 3.12 solo; no se usa el Python del sistema), unos 24 GB de RAM para la grilla completa, solo CPU. |
| Los datos | Los 8 CSV **MachineLearningCVE** de CIC-IDS2017 (Canadian Institute for Cybersecurity) en `data/raw/`. No se versionan. |
| El frontend fuera de Docker (opcional) | Node 22.12 o posterior. |

En WSL, trabajá dentro del sistema de archivos de Linux (`~/risqit`), no en `/mnt/c`.

## 2. Puesta en marcha (un solo comando)

```bash
cp .env.example .env      # completá los valores CHANGE_ME (contraseñas y secretos aleatorios)
make certs                # certificado TLS autofirmado en infra/certs/
make up                   # construye y levanta todo: https://localhost
make create-admin         # primer usuario, con el perfil Administrador (pide la contraseña)
```

`make up` equivale a `docker compose up -d --build`. Servicios: `db` (PostgreSQL 16), `migrate`
(Alembic, corre y termina), `api` (FastAPI), `worker` (cola del QSVC, caché del kernel y purga
diaria), `trainer` (entrenamientos del laboratorio) y `web` (nginx + la interfaz). Solo `web`
publica puertos (443, y 80 que redirige a 443).

Para generar secretos: `openssl rand -hex 32`. `PUBLIC_ORIGIN` tiene que ser la dirección con la
que se abre la aplicación (por defecto `https://localhost`); el servicio rechaza los pedidos que
modifican datos desde otro origen.

El navegador va a avisar que el certificado es autofirmado: es esperable en una instalación local.

Otros comandos: `make down` (detiene, conserva la base), `make logs`, `make help` (lista completa).

### Perfiles

Los permisos se agrupan en perfiles editables desde **Administración → Perfiles**. Vienen tres:

| Perfil | Qué puede hacer |
|---|---|
| **Administrador** | Todo: usuarios, perfiles, auditoría, modelos activos, configuración y estado del sistema, además del trabajo operativo. |
| **Analista** | Panel, clasificar, historial, alertas (gestionarlas), simulación en vivo, retroalimentación y laboratorio con sus propios conjuntos. |
| **Auditor** | Solo lectura: panel, historial, alertas, laboratorio (todos los conjuntos), auditoría y estado del sistema. |

Siempre tiene que quedar al menos un usuario activo que pueda gestionar perfiles (lo controlan el
servicio y la base de datos).

## 3. Registrar modelos

La aplicación lee los modelos de `artifacts/<version_id>/` (`model.joblib`, `manifest.json`,
`test_predictions.parquet`), que produce la grilla del experimento. Se montan **de solo lectura**.

- **Al arrancar**, la API escanea `artifacts/` y registra los modelos nuevos. Antes de registrar
  (y antes de cada `joblib.load`) verifica el SHA-256 del artefacto: si no coincide con el
  manifiesto, lo rechaza y lo deja en la auditoría.
- **Sin reiniciar:** en **Administración → Modelos**, "Escanear artefactos" (o `POST /api/models/scan`).
- **Modelo activo:** en la misma pantalla se elige cuál clasifica, por algoritmo y tarea. En el
  primer escaneo se activan los de n = 4000 (binaria con 20 % de ataque, multiclase con 50 %).
- Las métricas de "5 repeticiones" del tablero salen de `results/resumen_grilla_*.csv`, que también
  se monta de solo lectura.

## 4. El experimento

Toda la configuración (grilla, semillas, hiperparámetros, `n_jobs`) está en
`config/experiment.yaml`. Todo corre en CPU, con 1 hilo por modelo; el paralelismo es entre
condiciones.

```bash
make prepare      # une y depura los 8 CSV, separa la prueba común → data/processed/
make splits       # submuestras y pliegues por condición, con huellas SHA-256
make grid-smoke   # prueba rápida: 250 flujos al 50 %, ambas tareas, 2 repeticiones
make grid         # grilla completa, reanudable por (condición, repetición)
make grid-detached && make grid-status   # la misma, separada de la terminal, y su avance
```

`grid` saltea lo que ya terminó: si se corta, se vuelve a lanzar y sigue. Solo la repetición 0
exporta artefactos para la aplicación. Los resultados por repetición quedan en `runs/`.

### En Colab (contingencia)

`experiment/colab_runner.ipynb` instala exactamente las versiones de `experiment/uv.lock` e invoca
el mismo paquete por su CLI (no copia código). Los `version_id` y las particiones son los mismos que
en la PC. **Los tiempos medidos en Colab no son comparables** con los de la PC (otro hardware): si
se usa, hay que informarlo por separado. Pasos: abrir el cuaderno en Colab, traer el repositorio
(token de solo lectura o `git archive`), copiar `data/processed/` desde Drive, correr y guardar
`runs/` y `artifacts/` en Drive.

## 5. Regenerar `results/`

```bash
make grid-summary   # resumen descriptivo: F1 de prueba y tiempos, media ± desvío entre repeticiones
make stats          # McNemar + Holm, Friedman y Nemenyi (α = 0,05) sobre los resultados guardados
make report         # tablas CSV y figuras PNG a 300 dpi para el capítulo 7
```

Se calculan siempre desde lo guardado en `runs/` y `artifacts/`: no vuelven a entrenar nada, así
que regenerarlos desde los mismos `runs/` da las mismas cifras. El tablero copia las métricas de
las 5 repeticiones a la base al registrar cada modelo (no las vuelve a leer después).

## 6. Pruebas

```bash
make test           # experimental (pytest) + servicio (pytest en Docker, Postgres efímero) + interfaz (Vitest)
make e2e            # Playwright en Chromium, Firefox y Edge contra la pila real, en un proyecto descartable
make smoke-real     # de punta a punta con los artefactos reales, en una base descartable
make lint           # ruff (Python), tsc y control de que los tipos de la interfaz coinciden con el contrato
```

Ninguna de estas pruebas toca la base de la aplicación: `test-backend` usa un Postgres en memoria
(proyecto `risqit-test`), `e2e` levanta su propia copia (`risqit-e2e`) y `smoke-real` crea y borra
una base aparte. Los datos de prueba son sintéticos y están rotulados como tales.

`scripts/clean_clone_check.sh` verifica RNF-05: clona el repositorio, completa un `.env` con
secretos aleatorios y levanta todo con `docker compose up --build` bajo otro nombre de proyecto
(necesita los puertos 80 y 443 libres).

## 7. Laboratorio: conjuntos de datos de usuario

En **Laboratorio → Conjuntos de datos** se sube un CSV propio para entrenar los cuatro modelos con
el mismo pipeline, pliegues y búsqueda de hiperparámetros del experimento, o para clasificarlo con un
entrenamiento existente. Antes de elegir el archivo se muestran los límites. El análisis previo no
guarda nada: informa columnas usadas y excluidas con el motivo, limpieza por regla y por clase,
tarea, qubits, submuestreo y un checklist. Solo se puede confirmar si el checklist pasa entero.
**Las columnas de puertos se excluyen por defecto**: son un atajo que identifica el servicio y no
el comportamiento, igual que `Destination Port` en el experimento (Engelen et al., 2021; Arp et al.,
2022). El analista puede volver a incluir cada una desde el informe previo. En ese caso se muestra una
advertencia, y la decisión queda en la ficha del conjunto y en la auditoría.

## 8. Protección de datos personales (Ley 25.326)

El laboratorio y la retroalimentación pueden recibir datos de terceros. Medidas:

- **Minimización:** las columnas que parecen datos personales o identificadores (IP, MAC, correo,
  host o URL, usuario, identificadores, fechas y horas) se detectan por nombre y por el patrón de sus
  valores, y **se excluyen por defecto**. A pedido se guardan **seudonimizadas** con HMAC-SHA256 y
  un secreto del servidor (`PSEUDONYM_SECRET`); nunca se usan como atributos.
- **El archivo original no se guarda nunca:** se procesa en memoria (la subida es el cuerpo crudo
  del pedido, sin archivos temporales) y solo se guarda la versión procesada, con su huella SHA-256.
- **Mínimo privilegio:** cada usuario ve solo los conjuntos que subió, con sus entrenamientos y
  clasificaciones; ver los de todos requiere el permiso "Ver todos los conjuntos" (Administrador y
  Auditor). Solo el dueño o un administrador puede eliminar un conjunto.
- **Retención y supresión:** cada conjunto vence a los 30 días (configurable) y lo borra la purga
  diaria del trabajador; el dueño puede eliminarlo antes. Eliminar borra también los modelos y
  resultados derivados, y conserva la ficha (qué se subió, cuándo, quién y con qué huellas).
- **Trazabilidad:** cargas, eliminaciones, entrenamientos, exportaciones y accesos denegados quedan
  en una auditoría de solo agregado.
- **Exportaciones:** la retroalimentación exporta los atributos de los registros manuales y de lote,
  y solo el `flow_id` de los flujos del conjunto público. Los CSV exportados se protegen contra la
  inyección de fórmulas.

## 9. Seguridad

Argon2id; contraseñas de 12 caracteres o más contrastadas con una lista local de contraseñas
comunes, sin reglas de composición; 5 fallos seguidos bloquean 15 minutos con un mensaje genérico.
Sesión del lado del servidor (en la base solo el hash del token), cookie `HttpOnly; Secure;
SameSite=Strict` firmada, vencimiento a los 30 minutos de inactividad, cierre de sesión que la
revoca. Verificación de `Origin` en los métodos que modifican. nginx agrega CSP estricta, HSTS,
`nosniff`, `X-Frame-Options`/`frame-ancestors`, `Referrer-Policy` y `Permissions-Policy`.

## 10. Limitaciones conocidas

- **TLS autofirmado:** pensado para una instalación local; en producción hace falta un certificado
  emitido por una autoridad.
- **Lista local de contraseñas comunes:** no consulta servicios de filtraciones en línea.
- **Simulación cuántica sin ruido:** el QSVC usa el vector de estado exacto; no modela el ruido ni
  los límites de un procesador cuántico real.
- **La simulación en vivo corre dentro de la API:** si la API se reinicia, la simulación se detiene
  (queda auditado).
- **Detección de datos personales por heurística:** nombres y patrones de valores; puede no reconocer
  un formato inusual. Por eso el informe previo se revisa antes de confirmar.
