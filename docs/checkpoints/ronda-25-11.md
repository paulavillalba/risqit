# Ronda de pruebas del 25/11 (contrato 2.6.0, aprobado; 2.6.1)

Ocho puntos de la ronda de pruebas, resueltos en el orden pedido. Contrato **2.6.0** (79
operaciones), migración **`0007`**.

## 1. Bloqueante: ningún modelo activo cargado

**Síntoma:** la clasificación, el registro manual, el lote y la simulación respondían «No hay
modelo activo disponible para: rf, xgb, qsvc (binaria)» (y multiclase), con cualquier perfil.

**Causa (verificada):** a las 19:31 UTC Docker Desktop reinició solo los contenedores
(`restart: unless-stopped`) después de un reinicio de Docker/WSL, antes de que el sistema de
archivos de WSL estuviera disponible. Los montajes de `~/risqit` quedaron como directorios vacíos:
`/artifacts` vacío en `api`, `worker` y `trainer`, y `/results` vacío en `api`. La base seguía con
los 6 modelos activos, pero no había archivos para cargar. Reiniciar el contenedor los vuelve a
montar (comprobado: 112 artefactos y 52 resultados). Además:

- un archivo ausente se informaba como «SHA-256 no coincide»: quedaron 8 eventos
  `rechazo_artefacto` falsos (`"obtenido": null`), 6 de la API y 2 del trabajador;
- el registro informaba en nivel INFO, que uvicorn no configura, así que `docker compose logs api`
  solo mostraba un aviso.

**Arreglo:**

- `ArtifactMissingError` (archivo ausente) separado de `ArtifactIntegrityError` (huella distinta):
  el primero se informa y se registra en los logs, pero no se audita como rechazo; el segundo se
  sigue auditando.
- Al iniciar, si la base tiene modelos registrados y `/artifacts` está vacío (o `/results` está
  vacío), la API lo registra como ERROR, marca los 6 modelos con el motivo y a los 45 s sale para
  que Docker la reinicie con los montajes (mientras tanto, el motivo se ve en la interfaz). El
  trabajador hace lo mismo con `/artifacts` y el servicio de entrenamiento con `/config`.
- Logs `risqit.*` en nivel INFO: una línea por modelo activo, cargado o no y por qué.
- **Autocomprobación:** la API escribe al iniciar qué cargó; `python -m app.cli selfcheck` falla si
  falta alguno de los 6. `make up` termina con `make check`; `make e2e` y `make smoke-real` la
  corren antes de clasificar.
- **Modelos** y **Estado del sistema** muestran un aviso con el motivo (una vez por motivo, con los
  modelos a los que afecta) y el motivo debajo de cada «No cargado».

**«Cargando…» del Analista:** no lo pude reproducir. Con el error 503 que respondía la API, la
lista de flujos de prueba termina en el mensaje de error después de dos reintentos (unos 3 s); una
prueba lo cubre con la política real de reintentos de la aplicación.

## 2. Cambio obligatorio para los usuarios creados antes de `0006`

`0007` marca `debeCambiarContrasenaUsuario` en los usuarios que un administrador creó desde
Usuarios (con actor; el administrador de `make create-admin` queda afuera) y que nunca iniciaron
sesión (ni sesiones ni `inicio_sesion`). Cada uno deja un `modificacion_usuario` con
`"origen": "migracion 0007"`. En la base de la aplicación marcó **un** usuario (id 2).

Verificado con un inicio de sesión real (uvicorn y HTTP, base descartable, usuarios sintéticos):
después de `0007`, el inicio de sesión responde `must_change_password = true`, el historial responde
403 `cambio_contrasena_requerido`, el cambio responde 204 y después el historial responde 200.

## 3. Bloqueo

- Debajo del formulario, después de al menos un intento fallido en este navegador: «Después de 5
  intentos fallidos, la cuenta se bloquea durante 15 minutos.» Es el mismo texto exista o no la
  cuenta, y el mensaje de error sigue siendo genérico.
- **Desbloquear** en Usuarios (menú ⋯, solo en cuentas bloqueadas, con confirmación):
  `POST /api/users/{id}/unlock` borra el bloqueo y el contador; evento `desbloqueo_usuario`; 409 si
  la cuenta no está bloqueada.

## 4. Inicio de sesión

Editar el usuario o la contraseña oculta el error; vuelve a aparecer en el siguiente intento
fallido.

## 5. Menús ⋯ (y Exportar)

Popover en un portal sobre todo lo demás. Se abre hacia arriba si no hay lugar abajo y nunca sale
de la ventana. Sigue al botón al desplazar o cambiar el tamaño. Se cierra con un clic afuera,
Escape (el foco vuelve al botón) o Tab. Flechas, Inicio y Fin recorren las opciones.

## 6. Tasa de la simulación

Ya era coherente: el rótulo («1 a N»), el campo y la API usan la configuración
`simulacion_tasa_maxima` (20 por defecto); la API rechaza con 422 un valor mayor. El «50» es el
máximo al que un administrador puede llevar esa configuración. Ahora el contrato lo dice, el campo
explica de dónde sale el máximo y una prueba cubre el recorrido completo (20 → 21 rechazado → la
configuración pasa a 30 → 30 aceptado → 31 rechazado; 51 rechazado como configuración).

## 7. Analista sembrado

`e2e/analista.spec.ts`, en los tres navegadores: clasifica un flujo de prueba, la fila manual y el
lote de ejemplo (los tres modelos), corre la simulación, sube un conjunto de entrenamiento y uno de
clasificación (sintéticos), entrena los 4 modelos, clasifica y abre la comparación.

## 8. Archivos de ejemplo

`docs/ejemplos/` (mencionados en el README, sección 6): `lote_binario_valido.csv` (20 flujos reales
del conjunto de prueba, 10 benignos y 10 ataques de las 6 familias, sin etiqueta),
`lote_con_errores.csv` (10 flujos reales con errores a propósito: el parser da 6 válidas y 4
inválidas, con los motivos «no es numérico», «falta el valor» y «la fila tiene 67 valores…») y
`fila_manual.csv` (un DDoS real con encabezado). En **Lote CSV**: «Descargar plantilla» (encabezado
de los modelos activos) y «Descargar ejemplo». Las copias de `frontend/public/ejemplos/` son
idénticas (una prueba lo verifica).

## Verificación

- **Arranque en frío** (`make down && make up`): migración `0007` aplicada; la autocomprobación lista
  los 6 modelos cargados; el registro de la API muestra una línea por modelo.
- **Clasificación por la API después del arranque en frío:** con la aplicación de la PC no la pude
  hacer, porque no tengo una contraseña de la aplicación, y crear una cuenta de administrador para
  probar quedó bloqueado por permisos. Lo mismo quedó cubierto en una copia de la pila arrancada
  en frío con las mismas imágenes y los artefactos reales (`make e2e`: el Analista clasifica el
  flujo, la fila y el lote con los tres modelos, y corre la simulación) y en `make smoke-real`
  (flujo de prueba, registro manual, lote de 100 filas con el QSVC en el trabajador, simulación de
  16 flujos). **Pendiente:** el chequeo a mano en https://localhost.

## Suite completa (25/11)

| Suite | Resultado |
|---|---:|
| Experimental (`make test-exp`) | 150 ✓ |
| Servicio en Docker (`make test-backend`) | 270 ✓ (eran 258) |
| Vitest (`make test-frontend`) | 62 ✓ (eran 53) |
| Playwright × Chromium, Firefox y Edge (`make e2e`) | 124 ✓ (6 omitidas: las capturas, solo con `make preview`); ninguna inestable |
| `make smoke-real` | OK (con la autocomprobación) |
| `make lint` | limpio |

La primera corrida del servicio dio una falla: el mapa de permisos por ruta no tenía la ruta nueva
de desbloqueo. Se agregó al mapa y la corrida siguiente pasó entera.

## Decisiones (avisame si preferís otra cosa)

1. **Contrato 2.6.0:** el desbloqueo es una operación nueva (`POST /api/users/{id}/unlock`) con su
   propio evento, `desbloqueo_usuario`, simétrico a `bloqueo_usuario`.
2. **El aviso de bloqueo queda** en ese navegador también después de un ingreso correcto (pediste
   «una vez que hubo un intento fallido»).
3. **Montaje vacío:** la API espera 45 s antes de salir, para que el motivo se vea en la interfaz;
   se configura con `MOUNT_RESTART_SECONDS` (0 lo apaga).
4. **Ejemplos con datos reales:** son 31 flujos públicos de CIC-IDS2017 versionados en
   `docs/ejemplos/`, una excepción explícita, a pedido, a la regla de no subir datos.

## Después de la ronda (25/11)

- **Aprobados:** contrato 2.6.0, migración `0007` y los ejemplos con flujos de CIC-IDS2017. El
  README (sección 6) suma la cita del conjunto (Sharafaldin, Lashkari y Ghorbani, 2018, ICISSP;
  Canadian Institute for Cybersecurity) y sus condiciones de uso: la página no publica una licencia
  formal; dice que los CSV están disponibles para investigadores y pide citar el artículo.
- **Contrato 2.6.1:** en Mi cuenta el correo propio se puede cambiar, pero no borrar (422: «No podés
  borrar tu correo: lo necesita la recuperación de contraseña. Podés cambiarlo por otro.»). Quien
  nunca tuvo correo sigue editando el resto. Solo cambia la descripción de `MeUpdate.email`.
- La verificación a mano en https://localhost la hace la autora.
- Suite después de 2.6.1: experimental 150 ✓, servicio 271 ✓, Vitest 63 ✓, Playwright 124 ✓ en los
  tres navegadores (6 omitidas: las capturas; ninguna inestable), lint limpio. `make smoke-real` no
  se volvió a correr: el cambio no toca la clasificación.

