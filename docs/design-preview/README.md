# Vista previa del diseño (no son las capturas de la tesis)

Generadas con `make preview` (Playwright en Chromium, 1440 × 900, página completa), en el tema
claro (`-claro`) y en el oscuro (`-oscuro`), sobre una copia descartable de la aplicación
(`risqit-e2e`).

- **Panel:** métricas reales del experimento (los artefactos de `artifacts/`, sin modificar).
- **Historial, Alertas y Simulación en vivo:** tráfico generado por una simulación corta del
  conjunto de prueba común, con el usuario sintético `e2e-analista`.
- **Estados del marco** (solo la ventana visible, no la página completa): `barra-colapsada`
  (riel de íconos), `barra-colapsada-desplegable` (riel con el grupo Monitoreo abierto),
  `menu-usuario` (menú de la barra superior abierto) y `movil-cajon-abierto` (390 × 844, la barra
  lateral como cajón). `inicio-sesion` es la pantalla de ingreso, navy en los dos temas.
- **Comparación:** un conjunto **sintético** (`synthetic: true`, 120 filas aleatorias para
  entrenar y 80 para clasificar). Sus métricas no son resultados del experimento.

**Ronda del 24/11 (contrato 2.4.0):** `recuperar` y `restablecer` (pantallas públicas de
recuperación, con datos sintéticos escritos en los campos), `matriz-confusion-binaria` y
`matriz-confusion-multiclase` (solo la tarjeta del Panel, métricas reales del experimento),
`clasificar-panel` (panel lateral con el resultado de los tres modelos y los atributos de un flujo
de prueba), `usuarios` y `usuarios-panel` (tabla de solo lectura y panel «Nuevo usuario») y
`configuracion` (tarjeta de correo y parámetros).

**Contrato 2.5.0:** `elegir-contrasena` (cambio obligatorio del primer ingreso, con la lista de
requisitos en vivo y el medidor; usuario sintético); `restablecer` ahora muestra también los
requisitos.
