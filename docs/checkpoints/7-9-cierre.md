# Punto de control — contrato 2.1.0 y cierre de los incrementos 7 y 9

**Fecha:** 23/11/2026 · **Estado:** cerrados y publicados. El incremento 8 (pantallas de curvas,
importancia y mapa de calor) **no se hizo**: no estaba en el pedido. Su servicio ya está hecho y
probado desde el incremento 5.

## Contrato 2.1.0 (aprobado con dos cambios)

1. **Puertos:** toda columna cuyo nombre parezca un puerto (`port`, `puerto`, `sport`, `dport`,
   `src_port`, `dst_port`, `Destination Port`, `puerto_origen`…) se excluye siempre. El informe
   previo la muestra con el motivo "Atajo: identifica el servicio, no el comportamiento (Engelen et
   al., 2021; Arp et al., 2022)".
2. **Visibilidad:** cada usuario ve solo los conjuntos que subió, con sus entrenamientos y
   clasificaciones. Lo demás responde 404, como si no existiera. El permiso nuevo
   `ver_todos_los_conjuntos` lo tienen Administrador y Auditor (migración `0003`). Una clasificación
   de conjunto se ve solo si se ven los dos conjuntos que usa.

Documentado en `db-schema.md` (sección 17). La versión pasó a 2.1.0 y sigue con 61 operaciones.

## Incremento 7 — Interfaz

- **Base:** tipos generados desde `docs/openapi.json` (openapi-typescript) con un cliente
  openapi-fetch, TanStack Query y React Router. `make lint` falla si los tipos dejan de coincidir
  con el contrato.
- **Barra lateral agrupada:** Monitoreo, Análisis, Laboratorio y Administración. Los ítems sin
  permiso se ocultan, pero la autorización sigue siendo del servicio: una pantalla abierta sin
  permiso muestra un aviso.
- **Pantallas:**
  - inicio de sesión y Mi cuenta (cambio de contraseña);
  - Panel: filtros, tabla de los 4 modelos con prueba, 5 repeticiones, CV y tiempos, matriz de
    confusión, métricas por clase, recall por familia, curva PR y parámetros de entrenamiento del
    manifiesto;
  - Clasificar, con 3 pestañas: polling del QSVC, etiqueta real, rótulo del puntaje con tooltip y
    validación por atributo;
  - Historial: desacuerdos resaltados y veredicto;
  - Alertas, Simulación en vivo y Estado del sistema;
  - Laboratorio: conjuntos (límites antes de elegir el archivo, informe previo, confirmación solo
    con el checklist completo, ficha, linaje y eliminación), entrenamientos y comparación en
    pantalla partida;
  - Usuarios, Perfiles, Auditoría, Modelos y Configuración.
- **Reportes:** exportación CSV y "Vista imprimible", con CSS de impresión para guardar como PDF.
- **Playwright** en Chromium, Firefox y **Edge**. Edge se instala dentro de la imagen de Playwright,
  así que no hace falta `sudo` en WSL: P13 quedó resuelto sin la contingencia. Las pruebas corren
  contra la pila real en un proyecto Compose descartable (`risqit-e2e`), con su propia base en
  memoria, sin puertos publicados y con los artefactos reales de solo lectura. No tocan tu base.

## Incremento 9 — Cierre

- **9.1** `README.md` en español: requisitos, puesta en marcha, perfiles, registro de modelos,
  experimento y Colab, regeneración de `results/`, pruebas, laboratorio, **Ley 25.326**, seguridad
  y limitaciones.
- **9.2** Encabezados de nginx: CSP estricta (solo `self`; una más laxa únicamente para
  `/api/docs`), HSTS, `nosniff`, `X-Frame-Options` + `frame-ancestors`, `Referrer-Policy`,
  `Permissions-Policy`, COOP y `server_tokens off`. Las pruebas los revisan en la SPA, la API y los
  errores. También verifican que la interfaz no provoca violaciones de la CSP y que HTTP redirige a
  HTTPS.
- **9.3** RNF-05 con `scripts/clean_clone_check.sh`: clon del repositorio remoto + `docker compose
  up --build` → 6 servicios en marcha, 112 modelos registrados, 6 activos cargados, inicio de sesión
  y encabezados correctos, en 27 s. Ese tiempo aprovecha la caché de Docker de esta PC.
- **9.4** `docs/TRAZABILIDAD.md`: cada RF y RNF, cada requisito de 6B y los cambios de 2.1.0, con
  sus pruebas.

## Suite completa (23/11, al cierre)

| Suite | Pruebas | Duración |
|---|---:|---:|
| Experimental (`make test-exp`) | 150 ✓ | 45 s |
| Servicio en Docker (`make test-backend`) | 207 ✓ (eran 183) | 77 s |
| Interfaz (`make test-frontend`, Vitest) | 19 ✓ (era 1) | 2 s |
| Punta a punta (`make e2e`, Playwright × 3 navegadores) | 67 ✓ (22 × 3 + preparación) | 2 min |
| `make smoke-real` (artefactos reales, base descartable) | OK | 53 s |
| `make lint` (ruff, tsc, tipos vs. contrato) | limpio | — |

**Total: 443 pruebas automatizadas.** En `smoke-real`, el QSVC del trabajador coincidió con lo
guardado por el experimento en 100 de 100 flujos reales. Las métricas de su entrenamiento salen de
datos sintéticos aleatorios: no son resultados del experimento.

## Decisiones tomadas en la implementación (avisame si querés otra cosa)

1. **Puertos excluidos siempre**, sin opción para conservarlos (igual que `Destination Port` en el
   experimento). Si "por defecto" significaba que el usuario pueda volver a incluirlos, es un
   parámetro más en el análisis.
2. **"Modelos" y "Configuración" solo con "modificar configuración"**, dentro de Administración. Los
   demás perfiles ven el modelo activo marcado en el Panel, con sus parámetros de entrenamiento.
3. **Elegir la etiqueta:** al analizar un conjunto de entrenamiento sin etiqueta elegida, se usa la
   columna sugerida y se vuelve a analizar solo. El usuario puede cambiarla.
4. **El Panel abre en la condición de los modelos activos** (binaria, n = 4000, 20 %).
5. **Colores fijos por modelo** en tablas y gráficos: RF azul, XGBoost naranja, QSVC verde agua y
   SVM de control amarillo. La paleta está validada para daltonismo.
6. **Vitest pasó de 4.0.18 a 4.1.12** por dos avisos de seguridad del modo de desarrollo
   (`npm audit` quedó en 0).
7. **Arreglado en el camino:** cerrar sesión podía quedar en un bucle de consultas en Firefox (se
   vio en Playwright). Ahora primero se marca la sesión cerrada y después se borra la caché.

## Qué tenés que correr o revisar vos

- **Revisar el README** (criterio 9.1: "Revisado por vos").
- **Opcional:** abrir `https://localhost`. Ya reconstruí tu aplicación con `make up`, así que tiene
  la interfaz nueva y la migración `0003` aplicada.
- **Incremento 8:** si lo querés, son las pantallas de curvas de F1, la importancia (top 15) y el
  mapa de calor. El servicio ya está.

---

## Anexo (23/11, después de la aprobación de 7 y 9)

Se aprobaron los incrementos 7 y 9 y las decisiones 2 y 3. Después llegaron dos pedidos más:

1. **Inclusión de puertos a pedido (contrato 2.2.0).** Las columnas de puertos siguen excluidas por
   defecto, pero el analista puede volver a incluir cada una desde el informe previo ("Incluir
   … igualmente"). El análisis se vuelve a correr solo. La columna pasa a ser un atributo y se
   muestra la advertencia "Atajo: identifica el servicio, no el comportamiento", que también queda
   visible en la ficha.
   - La decisión se guarda en `informeConjuntoDatos` (`ports_kept`, `columns[].port`) y en el evento
     `carga_conjunto` (`puertosIncluidos`). No hay columnas ni migración nuevas.
   - Nombrar una columna que no es un puerto hace fallar el checklist.
   - Parámetro `keep_ports` en `POST /api/datasets/analyze` y `POST /api/datasets`; la versión pasó a
     2.2.0 (siguen siendo 61 operaciones).
   - Si un entrenamiento incluyó un puerto, el conjunto a clasificar también tiene que incluirlo. Si
     no, se rechaza con la lista de atributos faltantes (regla existente).
2. **Incremento 8 en el Panel:**
   - **8.2:** curvas de F1 macro vs. tamaño (50 % de ataque) y vs. proporción de ataque (n = 2.000),
     con la media ± desvío de las 5 repeticiones.
   - **8.3:** importancia por permutación, top 15 con desvío y la aclaración sobre atributos
     correlacionados, solo para RF y XGBoost.
   - **8.4:** mapa de calor tamaño × proporción, uno por modelo, solo en la binaria.
   - Los cuatro colores por modelo se validaron para daltonismo. Dos tienen poco contraste con el
     fondo, así que cada gráfico tiene una vista de tabla, y el SVM de control va en línea punteada.
   - El eje vertical de las curvas no empieza en 0 (se aclara en la pantalla): con 0–1 las curvas
     quedaban superpuestas.

**Suite al cierre del anexo:** experimental 150 ✓ · servicio 211 ✓ · Vitest 20 ✓ · Playwright 70 ✓
(23 × 3 navegadores + preparación) · `smoke-real` OK · lint limpio. **Total: 451.**
