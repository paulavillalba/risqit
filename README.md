# RisQit

**Sistema de detección de intrusiones de red (NIDS) con aprendizaje automático**, organizado según
NIST SP 800-94: un **sensor** (tráfico simulado), un **motor de detección** con tres modelos
(**Random Forest**, **XGBoost** y un **QSVC simulado**: kernel cuántico de fidelidad sobre vector de
estado, sin ruido), una **base de datos** de alertas, veredictos y auditoría, y una **consola** con
el panel de operaciones, el triaje de alertas y las notificaciones por correo. Trabajo Integrador
Final de la Licenciatura en Sistemas de Información, sobre **CIC-IDS2017**.

**El tráfico es simulado**: el sensor transmite flujos depurados de CIC-IDS2017 que el experimento
nunca usó (ni el conjunto de prueba común de 10.000 flujos ni ninguna submuestra de entrenamiento),
con IPs sintéticas de los rangos de documentación (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24).
No vigila una red real.

| Parte | Carpeta | Qué hace |
|---|---|---|
| Módulo experimental reproducible | `experiment/` (paquete `risqit_exp`) | Prepara el dataset, corre la grilla de 28 condiciones × 5 repeticiones, la estadística, exporta tablas y figuras a `results/` y modelos a `artifacts/`, y arma el tráfico del sensor (`make stream`). Es el **experimento de referencia**: la versión 1 de cada modelo. |
| Aplicación web | `backend/` (FastAPI) + `frontend/` (React) | Sensor y motor de detección, alertas con severidad y agrupación, triaje (Nueva → En revisión → Confirmada / Falso positivo → Cerrada) con veredicto, notificaciones por correo, panel de operaciones, evaluación de modelos (experimento de referencia), clasificación a pedido, historial y administración. |

**La aplicación nunca entrena con los datos del experimento de referencia ni escribe en
`artifacts/`.** La etiqueta del conjunto de datos de cada flujo simulado nunca decide una alerta.

Documentación: plan y decisiones en `docs/PLAN.md` y `docs/decisiones-replanteo.md`; esquema de la
base en `docs/db-schema.md` (sección 26: contrato 5.0.0); contrato de la API en `docs/openapi.json`
(5.0.0); versiones en `docs/VERSIONES.md`; trazabilidad de requisitos en `docs/TRAZABILIDAD.md`;
puntos de control de cada incremento en `docs/checkpoints/`.

---

## 1. Requisitos

| Para | Necesitás |
|---|---|
| La aplicación | Docker con Compose v2 (probado con Docker Desktop sobre Windows 11 + WSL 2), `make`, `openssl`. Puertos 80 y 443 libres. |
| El experimento | [`uv`](https://docs.astral.sh/uv/) (instala Python 3.12 solo; no se usa el Python del sistema), unos 24 GB de RAM para la grilla completa, solo CPU. |
| Los datos | Los 8 CSV **MachineLearningCVE** de CIC-IDS2017 (Canadian Institute for Cybersecurity) en `data/raw/`. No se versionan. |
| El frontend fuera de Docker (opcional) | Node 22.12 o posterior. |

En WSL, trabajá dentro del sistema de archivos de Linux (`~/risqit`), no en `/mnt/c`.

## Instalar tu propia RisQit

Cualquiera puede levantar su propia instalación (un investigador solo, un curso, un equipo):

1. **Un comando.** Con Docker, `make` y `openssl`: `cp .env.example .env` (completá los
   `CHANGE_ME`), y después `make certs && make up`. Queda en `https://localhost`.
2. **El primer administrador.** En una instalación sin usuarios, `make create-admin` crea la
   primera cuenta con el perfil Administrador (pide la contraseña por la terminal). No hay otra
   forma de crearla: el registro desde la web nunca da el perfil Administrador.
3. **Cómo se crean las cuentas.** Solo un administrador las crea, en **Administración →
   Usuarios** (perfil, nombre(s), apellido(s), correo y una contraseña inicial que el usuario
   cambia en su primer ingreso). **El nombre de usuario lo asigna RisQit:** apellido + inicial del
   primer nombre («villalbap»); si está en uso, se suma la inicial del segundo nombre y después 2,
   3, … Se puede iniciar sesión con ese usuario **o con el correo**.
4. **El tráfico del sensor.** `make stream` (necesita `data/` del experimento) y `make up`.

## 2. Puesta en marcha (un solo comando)

```bash
cp .env.example .env      # completá los valores CHANGE_ME (contraseñas y secretos aleatorios)
make certs                # certificado TLS autofirmado en infra/certs/
make up                   # construye y levanta todo: https://localhost
make create-admin         # primer usuario, con el perfil Administrador (pide nombre, apellido y contraseña)
```

`make up` copia el conjunto de prueba común (`make testset`: solo `test.parquet` y `schema.json`
de `data/processed/` a `data/testset/`) y después hace `docker compose up -d --build`. Servicios:
`db` (PostgreSQL 16), `migrate` (Alembic, corre y termina), `api` (FastAPI), `worker` (cola del
QSVC, caché del kernel y purga diaria), `trainer` (entrenamientos del laboratorio), `mailpit`
(correo local de prueba) y `web` (nginx + la interfaz). Solo `web` publica puertos (443, y 80 que
redirige a 443).

El conjunto de prueba se monta **de solo lectura** en `api` (nunca el pool de entrenamiento) y se
verifica contra las huellas de los manifiestos de los modelos activos antes de mostrar un valor:
así la pantalla Clasificar muestra los 68 atributos de cada flujo de prueba. Si falta, la aplicación funciona igual y avisa que los atributos no
están disponibles.

Para generar secretos: `openssl rand -hex 32`. `PUBLIC_ORIGIN` es la dirección (o las direcciones,
separadas por comas) con la que se abre la aplicación, por defecto `https://localhost`. Cada una
tiene que ser exactamente `https://host` o `https://host:puerto`; una entrada mal escrita impide que
la API arranque. El servicio rechaza los pedidos que modifican datos desde cualquier otro origen, y
el enlace del correo de recuperación usa la dirección desde la que se pidió.

El navegador va a avisar que el certificado es autofirmado: es esperable en una instalación local.

Otros comandos: `make down` (detiene, conserva la base), `make logs`, `make help` (lista completa).

### Autocomprobación de los modelos activos

`make up` termina con `make check`: la API informa al iniciar qué modelos activos cargó y
`python -m app.cli selfcheck` falla, con el motivo de cada uno, si falta alguno de los seis (RF,
XGBoost y QSVC, binaria y multiclase). En un clon sin los modelos (sección 3) pasa en **modo solo
resultados** y lo avisa: el Panel muestra el experimento de referencia, pero no se puede clasificar. También muestra los orígenes permitidos y comprueba que los
seis servicios (`db`, `api`, `worker`, `trainer`, `mailpit`, `web`) estén en ejecución, sanos y con
reinicio automático, e informa cuántas veces Docker reinició cada uno. El trabajador cuántico y el
servicio de entrenamiento son sanos si latieron en los últimos 90 s o tienen una tarea en proceso
(`python -m app.cli heartbeat cuantico|entrenamiento`). El motivo también se ve en **Administración → Modelos** y
**Estado del sistema**, y en `docker compose logs api`. `make e2e` y `make smoke-real` corren la
misma comprobación antes de clasificar.

Con Docker Desktop + WSL 2, si Docker reinicia los contenedores antes de que WSL esté listo (por
ejemplo, después de reiniciar la PC), los montajes de `./artifacts`, `./results` y `./config` pueden
quedar vacíos. La API, el trabajador y el servicio de entrenamiento lo detectan, lo informan y se
reinician solos para volver a montarlos. Si después de un minuto `make check` sigue fallando,
`make down && make up` lo resuelve.

### Acceso desde otra computadora (Tailscale, solo dentro de la tailnet)

Para abrir la aplicación desde otra computadora sin exponerla a internet, la PC que corre el stack
publica el puerto 443 de nginx **solo dentro de la tailnet** con `tailscale serve`, con un
certificado válido de `*.ts.net`. **No usar `tailscale funnel`**, que la publica en internet.

1. En la consola de administración de Tailscale: MagicDNS y certificados HTTPS activados.
2. En `.env`, agregar la dirección de la tailnet a `PUBLIC_ORIGIN`, por ejemplo
   `PUBLIC_ORIGIN=https://localhost,https://<maquina>.<tailnet>.ts.net`, y correr `make up`. El
   resultado de `make check` muestra los orígenes que quedaron permitidos.
3. En PowerShell, en la PC que corre el stack (Tailscale 1.104):

   ```powershell
   tailscale serve --bg --https=443 https+insecure://127.0.0.1:443   # activar (persiste al reiniciar)
   tailscale serve status                                           # ver la configuración
   tailscale serve --https=443 off                                  # desactivar
   ```

   `https+insecure` hace que Tailscale acepte el certificado autofirmado de nginx. El primer acceso
   a la dirección `*.ts.net` puede tardar unos segundos mientras se emite el certificado.

La cookie de sesión es del host (sin `Domain`), `Secure` y `SameSite=Strict`, así que vale en
cualquiera de las dos direcciones; cada una tiene su propia sesión. La política de seguridad de
contenido (CSP) y HSTS no dependen del nombre. En la auditoría, los accesos por la tailnet aparecen
con la IP de la red interna de Docker, igual que los de `https://localhost`.

**Para que siga funcionando durante horas sin nadie en la PC (Windows):** suspensión e hibernación
desactivadas con el cargador conectado; actualizaciones de Windows en pausa (un reinicio deja Docker
Desktop detenido hasta que alguien inicie sesión); Docker Desktop abierto, con «Start Docker Desktop
when you sign in» activado y «Resource Saver» desactivado; Tailscale con «Run unattended» activado.
Se puede bloquear la pantalla, pero no cerrar la sesión de Windows. Todos los servicios tienen
`restart: unless-stopped` (salvo `migrate`, que corre una vez y termina).

### Perfiles

Los permisos se agrupan en perfiles editables desde **Administración → Perfiles**. Vienen tres
(contrato 5.0.0; la migración 0012 renombró Investigador → Analista y Lector → Auditor). **Solo un
administrador crea cuentas** (con cambio obligatorio de contraseña en el primer ingreso): no hay
autorregistro ni inicio con Google.

| Perfil | Qué puede hacer |
|---|---|
| **Administrador** | Todo: inicia y detiene el sensor, atiende alertas, usuarios, perfiles, auditoría, modelos activos, configuración y estado del sistema. |
| **Analista** | Panel de operaciones, alertas con triaje y veredicto, notificaciones por correo, evaluación de modelos, clasificación a pedido, historial y estado del sistema. |
| **Auditor** | Solo lectura: panel de operaciones, alertas (sin triaje), evaluación de modelos, historial, auditoría y estado del sistema. |

Siempre tiene que quedar al menos un usuario activo que pueda gestionar perfiles (lo controlan el
servicio y la base de datos).

### Sensor, detección y alertas

1. **Tráfico del sensor:** `make stream` (una vez, después de `make prepare` y de la grilla) escribe
   `data/stream/stream.parquet` + `stream.json` con los flujos del pool depurado **sin** el
   conjunto de prueba común (por `flow_id` y por filas idénticas en float32) **ni** ninguna
   submuestra de entrenamiento (`splits/*.parquet`, ambas tareas, todas las repeticiones), en un
   orden fijo (semilla 42). La API lo monta de solo lectura en `/stream`, verifica el SHA-256 y
   vuelve a comprobar que no comparte ningún flujo con el conjunto de prueba.
2. **Sensor:** un administrador lo inicia y lo detiene desde el **Panel de operaciones**, con la tasa
   en flujos por segundo (hasta `simulacion_tasa_maxima`). Cada flujo lleva IPs sintéticas
   deterministas (el mismo host siempre tiene la misma IP), rotuladas «simulada». El puerto y el
   protocolo se muestran solo si la fuente los trae (los datos depurados no los traen) y nunca son
   atributos de los modelos.
3. **Detección:** los tres modelos **multiclase** activos. Severidad: los tres en la misma familia
   de ataque = **Crítica**; los tres dicen ataque con familias distintas = **Alta**; dos de tres =
   **Media**; uno = **Baja**. La alerta nace con Random Forest y XGBoost (la consola muestra el QSVC
   pendiente) y se recalcula cuando responde el QSVC (trabajador cuántico).
4. **Agrupación:** el mismo origen con la misma familia mayoritaria dentro de la ventana
   (`alerta_ventana_agrupacion_min`, 5 min por defecto) suma una ocurrencia a la alerta abierta.
5. **Triaje:** Nueva → En revisión (tomarla la asigna) → Confirmada o Falso positivo (con el
   veredicto: clase real + comentario, que queda como ejemplo etiquetado) → Cerrada. Todo auditado.
6. **Notificaciones:** cada Analista o Administrador las activa en **Mi cuenta**. El trabajador
   manda un resumen por correo (Mailpit en desarrollo) con las alertas nuevas desde
   `notificacion_severidad_minima` (Alta), como mucho uno por `notificacion_ventana_min` (5 min) y
   hasta `notificacion_correos_maximos_hora` por hora. Lleva severidad, familia, ocurrencias, hora
   y enlace; nunca IPs ni datos de los flujos.
7. **Reentrenamiento con veredictos** (Administración → Modelos): con **al menos 20 veredictos**,
   un administrador reentrena Random Forest y XGBoost (y el QSVC, salvo «solo los modelos
   clásicos») con la submuestra de entrenamiento de referencia de la condición activa más los
   flujos de las alertas con veredicto. Antes hay que correr una vez **`make retrain-base`**
   (escribe `data/retrain/` desde `data/processed/`; nunca incluye el conjunto de prueba común) y
   `make up`. La pantalla muestra el tiempo estimado (tiempos reales del experimento). Los modelos
   nuevos se evalúan una vez sobre el conjunto de prueba común, se muestran al lado de los activos
   (F1 macro, diferencia) y quedan **sin activar** en el volumen `lab`, con manifiesto y SHA-256;
   el administrador los activa (auditado).
8. **Evolución de los modelos** (Evaluación de modelos → «Evolución y evaluación en vivo»): cada
   modelo multiclase activo con sus versiones (la 1 es la del experimento de referencia), el F1
   macro de cada una sobre el conjunto de prueba común y «No activada» para las que nunca se
   activaron. Un administrador puede volver a una versión anterior; queda auditado como reversión.
9. **Evaluación en vivo (simulación)** (misma pestaña): F1 macro y exactitud de los tres modelos
   multiclase activos sobre el tráfico simulado, en una ventana deslizante de 1.000 flujos
   (evaluación precuencial, Gama et al., 2014), con una línea en cada activación o reversión. La
   etiqueta del conjunto de datos de cada flujo simulado se usa **solo** para estas métricas.
10. **Retención de alertas** (Configuración): una alerta **cerrada** hace más de
    `alerta_retencion_dias` días (365 por defecto; 0 = sin límite) se anonimiza (sin IPs,
    responsable ni comentario; queda la clase del veredicto) o se elimina, según
    `alerta_retencion_accion`. El trabajador lo revisa una vez por día y lo audita.

### Correo (recuperación de contraseña)

«¿Olvidaste tu contraseña?» manda un correo con **un enlace y un código de 6 dígitos** (vencen en
30 minutos, sirven una vez). El enlace solo abre en la computadora donde corre RisQit
(`https://localhost`); el código se puede leer en el teléfono y escribir en la pantalla
«Restablecer contraseña». Para eso cada usuario necesita un correo cargado (Usuarios → Editar, o
Mi cuenta).

`MAIL_MODE` en `.env` elige cómo se envía:

- **`mailpit`** (por defecto, sin internet): los correos quedan en el Mailpit local, que se lee en
  `https://localhost/mailpit/` con el usuario y la contraseña de `MAILPIT_UI_AUTH`
  (`usuario:clave`). Sirve para probar y como respaldo si no hay red.
- **`smtp`**: correo real. Con una cuenta de Gmail:

1. Entrá a <https://myaccount.google.com> con la cuenta que va a enviar los correos.
2. **Seguridad → Verificación en dos pasos**: activala (Google no da contraseñas de aplicación sin
   ella).
3. Abrí <https://myaccount.google.com/apppasswords> (o buscá «Contraseñas de aplicaciones» en la
   cuenta). Escribí un nombre, por ejemplo `RisQit`, y tocá **Crear**.
4. Google muestra una contraseña de **16 letras** (en grupos de 4). Copiala: no se vuelve a ver.
   No es la contraseña de la cuenta.
5. En el archivo `.env` (nunca en el repositorio), completá:

   ```ini
   MAIL_MODE=smtp
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_STARTTLS=true
   SMTP_USER=tu.cuenta@gmail.com
   SMTP_PASSWORD=abcd efgh ijkl mnop   # la contraseña de aplicación (con o sin espacios)
   MAIL_FROM=tu.cuenta@gmail.com       # con Gmail, la misma cuenta
   MAIL_FROM_NAME=RisQit
   MAILPIT_UI_AUTH=risqit:una-clave-larga
   ```

6. `make up` (reinicia la API con la configuración nueva).
7. Cargá tu correo en **Mi cuenta** y tocá **Administración → Configuración → Probar envío de
   correo**. Si falla, la pantalla dice por qué en castellano (por ejemplo, «rechazó el usuario o
   la contraseña»: revisá la contraseña de aplicación).

El envío ocurre fuera del pedido, con hasta 3 intentos, así que un servidor lento nunca traba la
pantalla. Cada envío y cada falla quedan en Auditoría. Para volver al modo local, `MAIL_MODE=mailpit`
y `make up`.

### Exportaciones

El historial y el resumen de la Evaluación de modelos se exportan desde el menú **Exportar**: **CSV** para Excel en castellano (UTF-8 con BOM, separador
`;`, coma decimal, fechas `dd/mm/aaaa` y etiquetas en lugar de códigos) o **PDF** generado en el
servidor (logo, filtros, quién y cuándo, encabezado repetido en cada página y «Página X de Y»).
Cada exportación queda auditada.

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

### Resultados del experimento de referencia sin los modelos (clon limpio)

Los artefactos pesan demasiado para el repositorio y no se versionan, pero **los resultados sí**:
`results/referencia/manifiestos.json.gz` (unos 540 KB) trae los 112 manifiestos de la repetición 0
tal como los escribió el módulo experimental (métricas de prueba y de CV, matrices de confusión,
curvas PR, importancia de atributos, tiempos, hiperparámetros y huellas). Al arrancar, cada modelo
que no tiene carpeta en `artifacts/` se registra **solo con sus resultados**: el Panel muestra el
experimento de referencia completo, pero esos modelos no clasifican (Administración → Modelos los
marca «Solo resultados» y dice por qué). `make reference-snapshot` regenera el archivo desde
`./artifacts`.

### Obtener los modelos del experimento de referencia

Para clasificar hacen falta los artefactos en `artifacts/<version_id>/`. Hay dos caminos:

1. **Regenerarlos** con el módulo experimental (sección 4): `make prepare`, `make splits` y
   `make grid` con los CSV de CIC-IDS2017 en `data/raw/`. Son deterministas (semilla 42), así que
   los `version_id` y los SHA-256 coinciden con los de `results/referencia/`.
2. **Copiarlos** desde una copia existente de `artifacts/` (la de la autora, o la que se publique).
   *La forma de distribuirlos (por ejemplo, GitHub Releases) todavía no está decidida: por ahora no
   hay una descarga publicada.*

Con los artefactos en su lugar, reiniciá la API (o "Escanear artefactos"): cada modelo que estaba
solo con resultados se verifica **contra el manifiesto ya registrado** (los dos SHA-256) y pasa a
poder clasificar; uno alterado se rechaza y queda en la auditoría.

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

### Archivos de ejemplo (`docs/ejemplos/`)

Para probar la clasificación a mano. Los dos primeros también se descargan desde **Clasificar →
Lote CSV** («Descargar ejemplo»; «Descargar plantilla» arma el encabezado con los 68 atributos en el
orden del esquema, tomado de los modelos activos).

| Archivo | Contenido | Dónde usarlo |
|---|---|---|
| `lote_binario_valido.csv` | 20 flujos **reales** del conjunto de prueba común (10 benignos y 10 ataques de las 6 familias, mezclados), con los 68 atributos en el orden del esquema y sin la columna de etiqueta | Clasificar → Lote CSV: 20 filas válidas |
| `lote_con_errores.csv` | 10 flujos reales del conjunto de prueba con errores puestos a propósito: un valor no numérico en las filas 3 y 8, un valor vacío en la 5 y una columna de menos en la 9 (las filas cuentan desde el encabezado, que es la 1) | Clasificar → Lote CSV: informe de filas rechazadas (6 válidas, 4 inválidas) |
| `fila_manual.csv` | Un flujo real de ataque (DDoS) con su encabezado | Clasificar → Registro manual → Fila CSV: pegar el contenido entero |

Son 31 flujos públicos de CIC-IDS2017 (los mismos que ya están en el conjunto de prueba común), no
datos personales. Las copias que sirve la interfaz están en `frontend/public/ejemplos/`; una prueba
verifica que sean idénticas.

**Fuente y condiciones de uso.** CIC-IDS2017, Canadian Institute for Cybersecurity (University of
New Brunswick), <https://www.unb.ca/cic/datasets/ids-2017.html>. La página del conjunto no publica
una licencia formal: indica que los CSV (MachineLearningCSV) están disponibles públicamente para
investigadores y pide que quien use el conjunto cite el artículo que lo describe:

> Sharafaldin, I., Lashkari, A. H. y Ghorbani, A. A. (2018). *Toward Generating a New Intrusion
> Detection Dataset and Intrusion Traffic Characterization*. 4th International Conference on
> Information Systems Security and Privacy (ICISSP), Portugal, enero de 2018.

Los ejemplos se usan con ese fin (investigación, en este trabajo final) y con esa cita. Los 8 CSV
completos no se versionan: hay que descargarlos de la página del conjunto (sección 1).

## 7. Conjuntos de datos de usuario (retirado)

El contrato 5.0.0 retiró la subida de conjuntos de datos, los entrenamientos de los usuarios, el
cupo y la comparación (pantallas, permisos y rutas de la API). La migración `0015` (10/12) eliminó
sus 5 tablas (`docs/db-schema.md`, sección 29); el servicio `trainer` se conserva para el
reentrenamiento con veredictos. `make up` aplica `0015`: **las filas que hubiera en esas tablas se
pierden**, y los archivos viejos del laboratorio quedan en el volumen `lab` (`/lab/conjuntos`,
`/lab/modelos`, `/lab/resultados`) hasta que se borren a mano.

## 8. Protección de datos personales (Ley 25.326)

- **Sin datos de terceros:** el tráfico es simulado y sus IPs son sintéticas (rangos de
  documentación, RFC 5737), derivadas solo del identificador del flujo. Los correos de
  notificación no llevan IPs ni atributos de los flujos.
- **Mínimo privilegio:** perfiles con permisos explícitos; el Auditor solo lee.
- **Trazabilidad:** inicios de sesión, cambios de cuentas y de configuración, el sensor, el
  triaje, los veredictos, los correos, las exportaciones y los accesos denegados quedan en una
  auditoría de solo agregado.
- **Exportaciones:** los CSV exportados se protegen contra la inyección de fórmulas.

## 9. Seguridad

### Política de contraseñas

- **Al menos 12 caracteres** (hasta 128), **no puede ser una contraseña común** (lista local de
  `backend/app/security/common_passwords.txt`, la misma que usa el navegador) y **no puede ser igual
  al nombre de usuario**. Se guarda con Argon2id.
- **Sin reglas de composición** (no se exigen mayúsculas, números ni símbolos). Así lo indica
  NIST SP 800-63B-4 (2025), *Digital Identity Guidelines: Authentication and Authenticator
  Management*, sección «Password Verifiers», ítem 5, y el Apéndice A («Strength of Passwords»): esas
  reglas no mejoran la seguridad real y llevan a contraseñas previsibles; lo que ayuda es el largo y
  descartar las contraseñas conocidas.
- En todos los lugares donde se elige una contraseña (alta y restablecimiento por un
  administrador, Mi cuenta, primer ingreso y recuperación por correo) se ve **una lista de
  requisitos que se marca en vivo**, un **medidor orientativo** (Débil / Aceptable / Fuerte) y
  **«Mostrar contraseña»**. El botón queda deshabilitado hasta cumplir todo; el servidor vuelve a
  validar y es quien decide.
- **Cambio obligatorio:** una cuenta creada por un administrador, o a la que un administrador le
  restableció la contraseña, solo ve «Elegí tu contraseña» hasta elegir una propia (distinta de la
  actual); la API rechaza todo lo demás con 403 `cambio_contrasena_requerido`. La recuperación por
  correo y el cambio en Mi cuenta no lo activan. Al crear un usuario el correo es obligatorio.

### Resto

5 fallos seguidos bloquean 15 minutos con un mensaje genérico.
Sesión del lado del servidor (en la base solo el hash del token), cookie `HttpOnly; Secure;
SameSite=Strict` firmada, vencimiento a los 30 minutos de inactividad, cierre de sesión que la
revoca. Verificación de `Origin` en los métodos que modifican. Recuperación de contraseña: respuesta
siempre igual (no revela si la cuenta existe), en la base solo el hash del enlace y un HMAC del
código, 5 intentos de código, límite de 3 pedidos por cuenta y 10 por dirección IP cada 15 minutos,
y al restablecer se cierran todas las sesiones. nginx agrega CSP estricta, HSTS,
`nosniff`, `X-Frame-Options`/`frame-ancestors`, `Referrer-Policy` y `Permissions-Policy`.

## 10. Limitaciones conocidas

- **TLS autofirmado:** pensado para una instalación local; en producción hace falta un certificado
  emitido por una autoridad.
- **Lista local de contraseñas comunes:** no consulta servicios de filtraciones en línea.
- **Simulación cuántica sin ruido:** el QSVC usa el vector de estado exacto; no modela el ruido ni
  los límites de un procesador cuántico real.
- **No es un IDS operativo:** no hay alertas, veredictos ni simulación de tráfico en vivo (se
  retiraron el 01/12/2026, `docs/decisiones-replanteo.md`); la clasificación sirve para explorar
  los modelos de referencia, no para monitorear una red.
- **Detección de datos personales por heurística:** nombres y patrones de valores; puede no reconocer
  un formato inusual. Por eso el informe previo se revisa antes de confirmar.
