# Punto de control — ronda del 24/11 antes de las capturas de la tesis (contrato 2.4.0)

**Fecha:** 24/11/2026 · **Estado:** terminada y publicada. Contrato **2.4.0** (78 operaciones, eran
63; solo agregados), migración **`0005`** (`db-schema.md`, sección 19).

## Qué quedó

1. **Contraste de los avisos.** El aviso «Tu sesión venció» del inicio de sesión tomaba los colores
   del tema claro dentro de la tarjeta oscura (fondo crema con texto casi blanco). Ahora cada tono
   (información, éxito, advertencia, error) tiene fondo, borde y texto propios en cada tema, con
   texto de 7:1 o más; las pantallas públicas usan siempre los tokens del tema oscuro. axe-core
   (reglas WCAG 2.0/2.1 A y AA) corre en Playwright sobre el inicio de sesión con el aviso y con un
   error, la recuperación con error, Mi cuenta con error, el registro manual con errores, Usuarios,
   Configuración y el Panel, en los dos temas y en los tres navegadores.
2. **Recuperación de contraseña por correo.** Correo del usuario (único, sin distinguir
   mayúsculas), «¿Olvidaste tu contraseña?» con respuesta siempre igual, correo en castellano (HTML
   + texto, con el logo incrustado) con **enlace y código de 6 dígitos**, 30 minutos, un solo uso,
   5 intentos de código, solo hashes en la base, límites por cuenta (3) y por IP (10) cada 15
   minutos calculados desde la auditoría, sesiones revocadas al restablecer. Envío fuera del pedido
   con 3 intentos; SMTP real (Gmail con contraseña de aplicación) o Mailpit según `MAIL_MODE`.
   «Probar envío de correo» en Configuración y «Enviar correo de recuperación» en Usuarios.
3. **Barra lateral:** sin el lema bajo el logo.
4. **Matriz de confusión:** ejes «Clase real» y «Clase asignada», cada celda con el porcentaje de su
   fila y la cantidad, nombres de las cuatro celdas en la binaria, una oración que la resume y
   celdas que llenan la tarjeta (en la multiclase, la matriz ocupa el ancho completo).
5. **Clasificar:** el clic sí funcionaba (la API respondía 201), pero el resultado aparecía debajo
   de la tabla de 10 flujos, fuera de la vista. Ahora abre un panel lateral con los tres modelos (el
   QSVC «procesando…» hasta que responde), la etiqueta real y los 68 atributos agrupados.
   «Modificar y reclasificar» copia los atributos al formulario del registro manual, que ahora es un
   formulario por atributo (agrupado y validado), con la fila CSV como alternativa. El conjunto de
   prueba común (solo `test.parquet` y `schema.json`) se monta de solo lectura en `api` y se
   verifica contra las huellas de los manifiestos de los modelos activos.
6. **Usuarios** (y el mismo patrón en Perfiles, Configuración y Modelos): tabla de solo lectura,
   acciones en el menú ⋯, formularios en un panel lateral y confirmación para desactivar o activar.
7. **Exportaciones:** CSV para Excel en castellano y PDF generado en el servidor (reportlab 5.1.0)
   para historial, alertas, retroalimentación (ahora con los atributos de los flujos de prueba y
   simulados), la comparación del laboratorio y el resumen del Panel, desde un menú «Exportar».
   Todas auditadas.
8. **Revisión de la interfaz por perfil:** ver la lista de abajo.
9. **Tema oscuro:** la barra lateral y la barra superior son un panel más claro (#0D1330) con borde
   navy 800 y sombra; en el riel, el ícono es el botón y el chevrón aparece en su lugar al pasar el
   cursor, alineado con la barra superior.
10. **Título de la pestaña:** «RisQit · <pantalla>» en cada ruta, también en el inicio de sesión, la
    recuperación y la página inexistente.

## Encontrado y arreglado en la revisión

- El aviso «Tu sesión venció» se perdía: cuando varios pedidos respondían 401 a la vez, una segunda
  redirección (la de la guarda de rutas) borraba el estado. Ahora la marca vive fuera de la
  navegación y solo cuenta si había una sesión (antes también aparecía al entrar por primera vez).
- Celdas de la matriz y del mapa de calor por debajo de 4,5:1 en tonos medios (en el tema oscuro, la
  matriz elegía entre dos colores de texto claros). Ahora el texto se elige por contraste real y los
  tonos que no llegan se corren al más cercano que sí; una prueba recorre todos los tonos.
- El botón del menú de usuario tenía un nombre accesible distinto del texto visible (WCAG 2.5.3).
- Las ayudas de los campos se leían como parte del nombre del campo; ahora se asocian con
  `aria-describedby`.
- Una región con desplazamiento del Panel no era accesible con el teclado (se quitó el
  desplazamiento innecesario).
- Historial tenía dos botones de exportación que hacían saltar de línea la barra superior: ahora es
  un único menú con dos secciones.
- La matriz multiclase cortaba las clases («Beni…») y «FuerzaBruta» se superponía con «Web».
- «98,0 %» podía partirse entre líneas (espacio no separable).
- Configuración, Modelos y Perfiles tenían edición dentro de la tabla; la página inexistente y la
  falta de permiso no tenían título ni el estilo de aviso.
- El logo del correo llegaba como adjunto; ahora va incrustado.

## Decisiones tomadas (avisame si preferís otra cosa)

1. **Sin tabla nueva para la recuperación:** a lo sumo una recuperación vigente por usuario, en
   columnas de `usuario`; los límites se cuentan en la auditoría.
2. **El envío de correos es un hilo de fondo de la API, no una cola en la base:** una cola obligaría
   a guardar el código en claro hasta enviarlo.
3. **El correo se guarda en minúsculas** (la restricción única queda insensible a mayúsculas).
4. **Mailpit siempre corre** (es liviano) y se ve en `https://localhost/mailpit/` con su propio
   usuario y contraseña (`MAILPIT_UI_AUTH`); `make up` lo exige en el `.env`.
5. **El conjunto de prueba se copia a `data/testset/`** con `make testset` (lo llama `make up`): un
   montaje de un solo archivo falla en Docker Desktop + WSL, y montar `data/processed/` expondría el
   pool.
6. **El PDF de la comparación del laboratorio es el resumen por modelo**; las filas una por una
   están en el CSV. El PDF del historial deja los puntajes y estados por modelo para el CSV.
7. **«Vista imprimible»** queda en el Panel (gráficos) y en las pantallas sin PDF del servidor.
8. **Agregué tu bloque de correo al `.env`** con `MAIL_MODE=mailpit` y una contraseña aleatoria
   para Mailpit (copia del anterior en el directorio temporal de la sesión), para que `make up` siga
   funcionando.

## Suite completa (24/11)

| Suite | Resultado |
|---|---:|
| Experimental (`make test-exp`) | 150 ✓ |
| Servicio en Docker (`make test-backend`) | 250 ✓ (eran 213) |
| Vitest (`make test-frontend`) | 45 ✓ (eran 29) |
| Playwright × Chromium, Firefox y Edge (`make e2e`) | 115 ✓ (6 omitidas: las capturas, solo con `make preview`) |
| `make smoke-real` | OK (QSVC del trabajador idéntico al experimento en 100/100 flujos reales) |
| `make lint` | limpio |

Las pruebas de contraste del inicio de sesión se repitieron 3 veces en cada navegador (37/37) por
la carrera de redirecciones que se arregló en esta ronda. `make preview` regeneró
`docs/design-preview/` (36 capturas).

## Ajustes de la matriz de confusión (24/11, después de la ronda)

- Porcentajes siempre con un decimal y cada fila suma exactamente 100,0 % (redondeo por mayor resto).
- Colores con tono propio y piso visible en los dos temas: verde para los aciertos y rojo para los
  errores (más intenso cuanto mayor; los errores crecen con √(3 × proporción) para distinguir 1 % de
  10 %), borde del mismo tono y texto elegido por contraste (≥ 4,5:1, probado en todos los tonos).
  **Decisión:** las celdas con 0 flujos son neutras («Sin flujos» en la leyenda, solo si hay alguna),
  para que la 7×7 no se vea como una pared de errores. El mapa de calor arranca más claro en el tema
  oscuro y tiene borde.
- La oración usa el nombre completo del modelo («Random Forest», «XGBoost», «QSVC (simulado)»).
- Leyenda: «Cada celda: porcentaje sobre el total de flujos de esa clase real, y cantidad de flujos».
- Los títulos de los ejes van dentro de la tabla, pegados a los rótulos; la matriz queda centrada.
- Suite: Vitest 48 ✓, Playwright 115 ✓ (6 omitidas) en los tres navegadores, lint limpio; capturas
  regeneradas.

## Contrato 2.5.0: cambio obligatorio de contraseña y requisitos en vivo (24/11)

- **Cambio obligatorio** (migración `0006`, `db-schema.md` §20): el alta y el restablecimiento por un
  administrador marcan la cuenta; hasta elegir una contraseña propia solo se ve «Elegí tu
  contraseña» (actual, nueva, confirmación, requisitos y «Cerrar sesión») y la API responde 403
  `cambio_contrasena_requerido` a todo salvo `me`, `password` y `logout`. Al cambiarla: distinta de
  la actual, demás sesiones revocadas, evento `cambio_contrasena_obligatorio`.
- **Correo obligatorio al crear usuarios**; los que no tienen muestran «Sin correo» en Usuarios, y
  los que deben elegir contraseña, «Debe elegir contraseña».
- **Requisitos en vivo** con un componente común (`components/password.tsx`) en el alta, el
  restablecimiento por un administrador, Mi cuenta, el primer ingreso y la recuperación por correo;
  la lista de contraseñas comunes es la misma del servidor (`public/common-passwords.txt`, una prueba
  compara los dos archivos). Política citada en el README: NIST SP 800-63B-4 (2025), «Password
  Verifiers» ítem 5 y Apéndice A.

**Decisiones (avisame si preferís otra cosa):**

1. **La recuperación por correo también apaga una marca pendiente:** quien restablece por correo
   eligió la contraseña él mismo, que es lo que el cambio obligatorio busca.
2. **«Es distinta de la actual»** aparece como quinto requisito donde se conoce la actual (Mi cuenta
   y primer ingreso) y el servidor lo exige en todo cambio de contraseña propia.
3. **Requisito sin comprobar:** en la recuperación con el enlace, o si se escribió un correo, el
   navegador no conoce el nombre de usuario; ese requisito figura «lo comprueba el servidor al
   guardar» y no bloquea el botón. Lo mismo si la lista de comunes no se pudo descargar.
4. **Medidor:** Débil si falla un requisito; Fuerte desde 16 caracteres con al menos 8 distintos;
   Aceptable en el resto. Es orientativo y no bloquea nada.
5. ~~Un administrador todavía puede **borrar** el correo de un usuario existente desde Editar.~~
   **Resuelta el 25/11** (contrato 2.5.1, sección siguiente): se puede cambiar, pero no borrar.

## Contrato 2.5.1: el correo se cambia pero no se borra (25/11)

Decisión del 25/11 sobre el punto 5: un administrador puede **cambiar** el correo de un usuario
existente, pero **no borrarlo** (lo necesita la recuperación de contraseña).

- `PATCH /api/users/{id}` con `email` nulo o vacío responde **422** («El correo no se puede borrar…»)
  si el usuario ya tiene uno; la solicitud se rechaza entera y no queda evento de cambio.
- Los usuarios que nunca tuvieron correo siguen funcionando con «Sin correo»: se pueden editar
  (el panel no manda el correo si no cambió) hasta que alguien les cargue uno; desde ahí tampoco se
  puede borrar.
- En Editar, el campo es «Correo (obligatorio)» y «Guardar cambios» queda deshabilitado si se vacía,
  salvo para los usuarios sin correo, que ven el aviso de que no pueden recuperar la contraseña.
- Contrato: solo cambia la descripción de `UserUpdate.email` (2.5.0 → 2.5.1); sin migración, 78
  operaciones. `db-schema.md` §20; `TRAZABILIDAD.md` 3d.
- Pruebas nuevas: `srv/test_recovery_mail.py::test_administrator_changes_the_email_but_cannot_clear_it`
  y `ui/round.test.tsx` («el correo se puede cambiar pero no borrar…»). La prueba que comprobaba el
  borrado ahora comprueba solo el cambio.
- Sin cambios: el propio usuario todavía puede borrar su correo desde Mi cuenta
  (`PATCH /api/auth/me`); la decisión cubre al administrador. Queda planteado como pregunta.

## Suite completa (25/11, después de 2.5.0 y 2.5.1)

| Suite | Resultado |
|---|---:|
| Experimental (`make test-exp`) | 150 ✓ |
| Servicio en Docker (`make test-backend`) | 258 ✓ (eran 250) |
| Vitest (`make test-frontend`) | 53 ✓ (eran 48) |
| Playwright × Chromium, Firefox y Edge (`make e2e`) | 121 ✓ (6 omitidas: las capturas, solo con `make preview`); ninguna inestable |
| `make smoke-real` | OK |
| `make lint` | limpio (la primera corrida marcó una línea larga y el formato de la prueba nueva; corregidos) |

`make test-backend` se volvió a correr después de la corrección del lint (solo formato) con el mismo
resultado.
