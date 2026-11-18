# Plan del incremento 3 — Estadística y exportación para el capítulo 7

**Fecha:** 17/11/2026 · **Estado:** aprobado el 17/11/2026 con las decisiones de abajo (P25–P28 en `docs/PLAN.md`). En ejecución: tareas 3.0 y 3.1.

## Decisiones (17/11)

1. **La grilla extendida es la comparación principal para los modelos de kernel** (QSVC y SVM clásico (control)), no un análisis de sensibilidad. El diagnóstico sale de los hiperparámetros elegidos por CV en el borde (112/140, 139/140, 129/140, 137/140), no de resultados de prueba, y vale igual para los dos modelos de kernel: una comparación con dos de los cuatro modelos mal ajustados no es justa. Los resultados de la grilla original se conservan (`runs_archive/grilla-original-kernel/`) y van a un anexo; el capítulo 6 cuenta la cronología tal como ocurrió. RF y XGBoost conservan sus resultados (sus elecciones son interiores). Los artefactos de QSVC y SVM para la aplicación salen de r = 0 de la grilla extendida (los anteriores se archivan). El análisis de desbalance usa la grilla extendida para los modelos de kernel.
2. **Regla de frenado (fijada ahora):** después de la etapa A, si más del 25 % de las unidades elige un valor de borde (bandwidth 3,0, C 1000, gamma 100), se frena y se informa antes de la etapa B. Después de la etapa B, si la proporción sigue arriba del 25 %, se informa como limitación, sin más extensiones. **Cómo se aplica:** la proporción se calcula **por modelo** (QSVC por un lado, SVM por el otro, cada uno sobre sus 28 unidades en la etapa A) y se frena si **cualquiera** de los dos supera el 25 %. También se frena si alguna unidad falla o no reproduce los puntajes guardados (P26).
3. **Caché de vectores de estado de Qiskit:** apagada, para medir el costo del QSVC igual que en la grilla original.
4. **Regla de poda:** aprobada tal como está escrita abajo.
5. **Estadística:** se aceptan todas las correcciones del punto 1. Wilcoxon + Holm como inferencia primaria por pares; Nemenyi y el diagrama de diferencia crítica, descriptivos; McNemar se mantiene y se agrega un **bootstrap pareado de la diferencia de F1 macro** (en lugar de la aleatorización propuesta), con el "en cuántas de 5" rotulado como descriptivo; signed-rank bayesiano con sensibilidad al ROPE (±0,005, ±0,01, ±0,02), TOST solo en un anexo; interacción rotulada exploratoria (ANOVA de dos factores sobre las brechas por repetición en la binaria, descriptiva en la multiclase).
6. **Ejecución:** la etapa A corre separada de la sesión. Si cumple la regla 2, la cadena sigue sola con la etapa B y después con el análisis de desbalance (`make kernel-stages`, `scripts/kernel_stages.sh`).

Lo que sigue es el plan tal como se aprobó. Las secciones con opciones quedaron resueltas por las decisiones de arriba.

Base: la propuesta del 17/11 (Friedman/Nemenyi, Wilcoxon + Holm, equivalencia bayesiana, McNemar por repetición, interacción, análisis complementario de desbalance, exportaciones) y el pedido de revisar la búsqueda de *bandwidth*. Lo que fija la especificación (`docs/PROMPT_CLAUDE_CODE.md`, incremento 3) se mantiene: McNemar + Holm (statsmodels), Friedman (SciPy), Nemenyi (scikit-posthocs), α = 0,05, todo sobre los resultados guardados, sin reentrenar.

---

## 0. Primero: ¿la búsqueda de hiperparámetros fue justa? (hecho, solo lectura de `runs/`)

Se contó, en las 140 unidades, qué valor eligió la CV para cada modelo.

### QSVC (simulado) y SVM clásico (control)

| Modelo | Hiperparámetro | Grilla | Elegido (140 unidades) |
|---|---|---|---|
| QSVC (simulado) | bandwidth | {0,1; 0,25; 0,5; 1,0} | 0,1: 3 · 0,25: 5 · 0,5: 20 · **1,0: 112 (80 %)** |
| QSVC (simulado) | C | {1; 10} | 1: 1 · **10: 139 (99 %)** |
| SVM clásico (control) | gamma | {scale; 0,1; 1; 10} | scale: 2 · 0,1: 2 · 1: 7 · **10: 129 (92 %)** |
| SVM clásico (control) | C | {1; 10} | 1: 3 · **10: 137 (98 %)** |

QSVC (simulado), bandwidth elegido según el tamaño de la condición:

| Modelo | Tamaño | 0,1 | 0,25 | 0,5 | 1,0 |
|---|---:|---:|---:|---:|---:|
| QSVC (simulado) | 250 | 2 | 4 | 9 | 10 |
| QSVC (simulado) | 500 | 1 | 0 | 7 | 17 |
| QSVC (simulado) | 1000 | 0 | 0 | 3 | 22 |
| QSVC (simulado) | 2000 | 0 | 1 | 1 | 38 |
| QSVC (simulado) | 4000 | 0 | 0 | 0 | **25 (todas)** |

Por tarea: binaria 75 de 100 en 1,0; multiclase 37 de 40 en 1,0. En la CV, la mejora del mejor candidato sobre el mejor con bandwidth 0,5 tiene mediana 0,017 de F1 macro (máximo 0,37): la tendencia sigue subiendo al llegar al borde.

### Random Forest y XGBoost (para comparar)

| Modelo | Hiperparámetro | Elegido (140 unidades) |
|---|---|---|
| Random Forest | max_depth {10, 20, None} | 10: 67 · 20: 68 · None: 5 |
| Random Forest | n_estimators {100, 200} | 100: 76 · 200: 64 |
| Random Forest | min_samples_leaf {1, 2} | 1: 123 · 2: 17 (1 es el mínimo posible, no un borde artificial) |
| XGBoost | learning_rate × max_depth | (0,1; 4): 48 · (0,05; 6): 34 · (0,1; 6): 32 · (0,05; 4): 26 |
| XGBoost | rondas (early stopping, tope 500) | media de `best_iteration` por unidad ≤ 425 en las 140 |

Para XGBoost, el registro guarda la media y el desvío de `best_iteration` entre pliegues, no cada pliegue. Por eso no puedo descartar que algún pliegue aislado haya tocado el tope, aunque ninguna media se acerca.

### Diagnóstico

- **El borde está arriba, no abajo.** Sumar 0,025 y 0,05 no cambiaría nada: solo 3 de 140 unidades eligieron el valor más bajo (0,1). La grilla quedó corta por arriba en **bandwidth y C para el QSVC (simulado), y en gamma y C para el SVM clásico (control)**. Con más datos el efecto es más claro: en n = 4000, las 25 unidades eligieron 1,0.
- **RF y XGBoost no muestran este problema.** Sus elecciones se reparten dentro de la grilla.
- **Consecuencia:** los dos métodos de kernel podrían estar penalizados por una búsqueda insuficiente. Esto afecta la comparación principal y no solo un detalle.

### Propuesta: análisis de sensibilidad con la grilla extendida

- **QSVC (simulado):** bandwidth {0,1; 0,25; 0,5; 1,0; **1,5; 2,0; 3,0**}, C {1; 10; **100; 1000**}, con la poda de abajo.
- **SVM clásico (control):** gamma {scale; 0,1; 1; 10; **30; 100**}, C {1; 10; **100; 1000**}, **sin poda** (cuesta ≈ 0,07 horas-núcleo en toda la grilla). Comparte la grilla de C con el QSVC, como ya está decidido.
- **Concentración del kernel:** con bandwidth > 1 los ángulos superan π. Si las fidelidades fuera de la diagonal se concentran, `flag_kernel_concentrado` lo detecta y se registra; el criterio de selección no cambia.
- **Dónde se guarda (actualizado por la decisión 1):** en `runs/` como resultados principales de QSVC y SVM, con artefactos de r = 0 para la aplicación; los originales quedan en `runs_archive/grilla-original-kernel/`. Usa las mismas semillas, así que tiene las mismas submuestras y pliegues: la comparación con la grilla original es pareada.

#### Optimizaciones previas (agregado 17/11; ninguna cambia resultados)

1. **El kernel ya se calcula una sola vez por (pliegue, bandwidth)** y la misma matriz sirve para todos los valores de C (`models/qsvc.py`, `search`). No hizo falta cambiar código. Se agregó una prueba que cuenta las llamadas (2 por pliegue y bandwidth: entrenamiento y validación, nunca por C), verifica que los distintos C reciben **el mismo objeto** y que la matriz es **bit a bit idéntica** a una calculada aparte.
2. **SVM clásico (control): no aplica.** scikit-learn calcula el kernel RBF dentro de libsvm. Precalcularlo afuera (`kernel="precomputed"`) no sería bit a bit idéntico al cálculo interno, y el SVM cuesta casi nada, así que no se toca.
3. **Medido y no aplicado:** el `FidelityStatevectorKernel` de Qiskit borra su caché de vectores de estado en cada `evaluate`, así que en cada pliegue simula dos veces los vectores de entrenamiento (para K(entrenamiento, entrenamiento) y para K(validación, entrenamiento)). Con la caché activa, las matrices son bit a bit idénticas (verificado) y el ahorro medido es **≈ 15 %** del tiempo de kernel (1.600 × 400 flujos). El costo lo domina el doble bucle de productos internos de Qiskit, no la simulación. **No lo apliqué** porque cambiaría la forma de medir el costo del QSVC respecto de la grilla principal (capítulo 7.5). Queda como opción si se prefiere ganar ≈ 15 % en A y B a cambio de declarar esa diferencia.

#### Regla de poda del bandwidth (fijada antes de correr la etapa A)

Elecciones de la grilla original (140 unidades): 0,1: 3 (2,1 %) · 0,25: 5 (3,6 %) · 0,5: 20 (14,3 %) · 1,0: 112 (80,0 %).

- **Regla:** un valor original de bandwidth elegido en **menos del 5 % de las unidades** de la grilla original no se vuelve a calcular. Caen **0,1 y 0,25**; quedan 0,5 y 1,0. El rango superior extendido (1,5; 2,0; 3,0) se calcula completo.
- **La grilla extendida sigue siendo un superconjunto de la original.** Los candidatos podados de la grilla original ((0,1 | 0,25) × C ∈ {1, 10}) entran igual en la selección, con su **F1 de validación guardado** en `runs/` para la misma unidad: son los mismos pliegues (mismas semillas) y el cálculo es determinista. Solo quedan sin evaluar (0,1 | 0,25) × C ∈ {100, 1000}, combinaciones con C alto en bandwidths que casi nunca ganaron.
- **Control de reproducibilidad incluido:** los candidatos (0,5 | 1,0) × C ∈ {1, 10} se recalculan (la matriz ya está, así que es gratis) y su F1 por pliegue tiene que **coincidir exactamente** con el guardado en `runs/`. Si alguno no coincide, la unidad se marca y **freno la etapa** antes de seguir: reutilizar puntajes guardados solo vale si el cálculo se reproduce.
- **Matrices de kernel por pliegue: 5 bandwidths en vez de 7** (0,5; 1,0; 1,5; 2,0; 3,0).

#### Alcance de cada etapa

- **Etapa A:** r = 0 de las 28 condiciones, **solo QSVC (simulado) y SVM clásico (control)**.
- **Etapa B:** **solo r = 1..4** (r = 0 ya queda hecha en A), **solo QSVC (simulado) y SVM clásico (control)**. RF, XGBoost y las líneas de base no se vuelven a correr, porque no forman parte de la sensibilidad.
- **Criterio para pasar de A a B:** si en A los valores elegidos quedan en el interior de la grilla nueva, se corre B, para que la sensibilidad tenga la misma potencia que el análisis principal. Si en A vuelven a quedar en el nuevo borde (3,0 o 1000), freno y aviso antes de extender más.

#### Costo estimado (a partir de los tiempos reales de cada unidad, con la poda)

Por unidad: kernel de CV × 5/4 (bandwidths calculados) + ajustes de SVC × 20/8 (candidatos con matriz nueva) + entrenamiento final e inferencia sin cambios. SVM: búsqueda × 3. Los tiempos medidos ya incluyen la contención de 7 procesos. Reparto con el mayor primero (LPT) en 7 procesos.

| Corrida | Unidades | Modelos | Horas-núcleo | Reloj con 7 procesos | Unidad más larga |
|---|---:|---|---:|---:|---:|
| Etapa A (r = 0) | 28 | QSVC (simulado), SVM clásico (control) | ≈ 7,4 | **≈ 1,1 h** | ≈ 0,9 h |
| Etapa B (r = 1..4) | 112 | QSVC (simulado), SVM clásico (control) | ≈ 29,9 | **≈ 4,3 h** | ≈ 0,9 h |
| Desbalance complementario (6 condiciones × 5 rep.) | 30 | RF, XGBoost, QSVC (simulado), SVM clásico (control) | ≈ 6,9 | **≈ 1,0 h** | ≈ 0,7 h |
| **Total A + B + desbalance** | 170 | — | **≈ 44,2** | **≈ 6,4 h** | — |

Antes, sin poda y con B sobre las 5 repeticiones: ≈ 1,5 h (A) + ≈ 5,7 h (B, r = 1..4) + ≈ 1,0–1,3 h ≈ **8,2–8,5 h**. Correr B y el desbalance en una sola tanda no acorta el total (≈ 5,3 h juntos frente a 4,3 + 1,0), porque el límite son las horas-núcleo. **Incertidumbre:** con C = 100 o 1000, el SVC puede necesitar más iteraciones. En esta escala, ajustar el SVC es una parte chica frente al kernel, pero el tiempo real puede pasarse algunos puntos porcentuales; `grid-status` lo recalibra en vivo. Si la regla del punto anterior lleva a adoptar la grilla extendida también para el desbalance, ese análisis sube a ≈ 1,2 h.
- **Reporte:** se informa **sea cual sea el resultado**, en una tabla y una figura del capítulo 7: elección por unidad, F1 de prueba original vs. extendida, y diferencia pareada.

### Decisión que necesito antes de seguir (una regla fijada antes de ver los resultados) — **resuelta el 17/11: opción 2** (ver «Decisiones»)

¿Qué pasa si la grilla extendida cambia las conclusiones? Opciones:

1. **(Recomendada)** La comparación principal sigue siendo la grilla original preregistrada, y la extendida se informa como sensibilidad, con las pruebas de la sección 2 repetidas sobre ella. Si alguna conclusión (Friedman, Wilcoxon, equivalencia) cambia de signo o de significación, el capítulo 7 lo dice explícitamente y presenta las dos versiones.
2. La grilla extendida reemplaza a la original para los dos métodos de kernel. Es defendible porque la original quedó corta, pero es una decisión tomada después de ver datos y debe declararse así.

En cualquier caso, RF y XGBoost no se tocan y el SVM clásico (control) se extiende igual que el QSVC (simulado).

---

## 1. Crítica estadística de la propuesta

| # | Punto de la propuesta | Problema | Ajuste propuesto |
|---|---|---|---|
| 1 | Friedman con bloques = condiciones | Demšar (2006) supone **conjuntos de datos independientes**. Acá los bloques son submuestras del **mismo** CIC-IDS2017 evaluadas en **la misma** prueba de 10.000 flujos: no son independientes y no representan una población de conjuntos de datos. | Se usa igual, como pide la especificación, pero la inferencia se limita a "estas condiciones de CIC-IDS2017" y se declara la dependencia como limitación. Se agrega la corrección de Iman–Davenport (estadístico F), que Demšar recomienda frente a la χ² de Friedman. |
| 2 | Nemenyi como post-hoc | Benavoli, Corani y Mangili (2016, JMLR 17(5)) muestran que los post-hoc basados en rangos medios dependen de **qué otros algoritmos** entran en la comparación: agregar o quitar el SVM clásico (control) puede cambiar si RF y QSVC difieren. | Nemenyi y el diagrama de diferencia crítica se reportan (los pide la especificación), pero como resumen global. **La inferencia por pares es la de Wilcoxon + Holm (punto 3).** Se agrega Friedman con los 3 paradigmas solos (sin el control), como sensibilidad, sin costo. Diferencia crítica con k = 4 y α = 0,05: **1,05 rangos con N = 20 (binaria) y 1,66 con N = 8 (multiclase)**; en la multiclase, solo diferencias enormes de rango llegan a ser significativas. |
| 3 | Wilcoxon sobre las medias por condición | Con N = 8, el p bilateral mínimo exacto es 2/2⁸ ≈ 0,0078: alcanza el umbral más exigente de Holm con 3 pares (0,05/3 ≈ 0,017), pero con muy poco margen. Hay que fijar el tratamiento de los ceros y empates. | Distribución **exacta** (`method="exact"`). Diferencias nulas con `zero_method="zsplit"` y, como sensibilidad, `"pratt"`. Tamaños de efecto: **rango-biserial de pares** (Kerby, 2014), **mediana de las diferencias** y estimador de **Hodges–Lehmann** con IC 95 % exacto (promedios de Walsh). Familia de Holm: los 3 pares, por tarea. |
| 4 | Equivalencia QSVC vs. SVM con el signed-rank bayesiano (Benavoli et al., 2017, JMLR 18(77)) | Es apropiado. Aun así: (a) con N = 8 el prior (proceso de Dirichlet con pseudo-observación en 0) pesa; (b) trabaja sobre las medias por condición y descarta la variación entre repeticiones; (c) el ROPE de 0,01 es del mismo orden que el desvío entre repeticiones (≈ 0,005–0,02), algo que hay que decir. | **Primario: signed-rank bayesiano**, con P(QSVC mejor), P(equivalentes) y P(SVM mejor) por tarea. Sensibilidad: ROPE ±0,005 y ±0,02, y dos fuerzas del prior. El valor exacto del prior lo verifico contra el artículo al implementarlo. Implementación propia (≈ 40 líneas, Monte Carlo con semilla fija) probada en casos de resultado conocido, para no sumar dependencias. **Sobre el TOST:** no lo recomiendo como primario. El TOST pareado clásico es un t-test, poco defendible con N = 8 y diferencias no necesariamente normales, y solo responde "equivalente sí/no" con el margen elegido. El bayesiano responde la pregunta directa (cuánta probabilidad hay de que la diferencia sea prácticamente nula) en el mismo marco no paramétrico que Wilcoxon. Propongo el TOST (margen ±0,01, α = 0,05) solo como **robustez** en un anexo, porque cuesta nada y un tribunal frecuentista puede pedirlo. El modelo jerárquico bayesiano de Corani et al. (2017), que usaría las repeticiones, exige Stan: no lo propongo por la dependencia nueva, y se menciona como alternativa. |
| 5 | McNemar por condición y repetición | (a) McNemar compara **tasas de error** (accuracy), no F1 macro. Con una prueba 81,6 % benigna lo dominan los benignos, y puede salir significativo **en sentido contrario** al F1 macro. (b) Condiciona al modelo entrenado: no captura la variación por entrenamiento (Dietterich, 1998), algo que justamente cubren las repeticiones. (c) Las 5 repeticiones comparten la prueba, así que sus p-valores **no son independientes**: no se pueden combinar con Fisher ni Stouffer. | Se mantiene McNemar (lo pide la especificación) en versión exacta binomial (`statsmodels`, `exact=True`). Familia de Holm: **todas las condiciones × los 3 pares, por tarea y repetición** (60 pruebas en la binaria, 24 en la multiclase), más estricta que una familia por par. El "en cuántas de las 5 repeticiones es significativo" se presenta como **recuento descriptivo**, sin combinar p-valores. **Agregado:** una prueba de aleatorización pareada sobre la **diferencia de F1 macro** (permutación de las predicciones por flujo), la métrica del trabajo. Con 9.999 permutaciones el p mínimo es 10⁻⁴, por debajo del umbral más exigente de Holm (0,05/60 ≈ 8·10⁻⁴). Costo: 420 pruebas, ≈ 10–30 min de CPU, que estimaré con precisión antes de correrla. |
| 6 | Interacción: ¿la brecha depende de la proporción y no del tamaño? | **La hipótesis salió de mirar los datos descriptivos**: es exploratoria y debe rotularse así. Spearman en la multiclase no alcanza a ser significativo: el eje desbalance tiene 4 puntos (p bilateral mínimo 2/24 ≈ 0,083 > 0,05) y el eje volumen 5 (mínimo ≈ 0,017). | **Binaria:** ANOVA de dos factores (tamaño y proporción categóricos, con interacción) sobre las brechas **por repetición** (100 observaciones, 5 por celda; statsmodels, tipo II), con diagnóstico de residuos, más Spearman/Kendall τ-b sobre las 20 medias por condición como robustez. **Multiclase:** solo descriptivo (curvas con barras de desvío), declarando que no hay potencia. Brechas: QSVC − RF, QSVC − XGBoost y QSVC − SVM. |
| 7 | Análisis complementario de desbalance | Bien planteado. Hay que fijar tres cosas: (a) el early stopping de XGBoost también se pondera (`sample_weight_eval_set`), para coherencia; (b) es pareado con la grilla principal (mismas semillas = mismas submuestras y pliegues), así que la comparación ponderado vs. sin ponderar es por par; (c) con 6 condiciones, Wilcoxon por modelo tiene p mínimo 2/64 ≈ 0,031, es decir, muy poca potencia. | `class_weight="balanced"` en RF, SVM y el SVC del QSVC; `sample_weight` balanceado en XGBoost (entrenamiento y early stopping). Guardado en `runs_balanceado/`, sin artefactos ni líneas de base. Se reportan F1 macro, recall de ataque y recall por familia, ponderado vs. sin ponderar, como diferencia pareada por repetición, más Wilcoxon por modelo declarando la poca potencia. **Duración estimada**, a partir de los tiempos reales de las mismas 30 unidades: **≈ 6,9 horas-núcleo, ≈ 1,0–1,3 h de reloj con 7 procesos** (98 % es el QSVC; la unidad más larga, n = 4000, ≈ 0,73 h). Si se adopta la grilla extendida (decisión del punto 0), este análisis usa la misma grilla que la comparación principal; con la extendida, el costo sube a ≈ 1,8–2 h. |
| 8 | Falta | Fijar de antemano qué es primario y qué es secundario, para evitar caminos que se bifurcan. | **Primario por tarea:** Friedman (+ Iman–Davenport), Wilcoxon + Holm en los 3 pares, equivalencia bayesiana QSVC vs. SVM. **Secundario:** Nemenyi + diagrama de diferencia crítica, McNemar, aleatorización de F1 por condición, interacción (exploratoria), desbalance complementario, sensibilidad de bandwidth. Todo con α = 0,05 y solo sobre métricas de prueba (la CV nunca entra en la inferencia). |

---

## 2. Tareas

| Tarea | Criterio de terminado |
|---|---|
| 3.0 **Sensibilidad de bandwidth/gamma/C** (punto 0): grilla extendida en config (`sensitivity.kernel_grid`), arnés con `runs_dir` alternativo, solo modelos de kernel y sin exportar artefactos; poda del bandwidth con reutilización de los puntajes de CV guardados; etapa A (r = 0) y etapa B (r = 1..4) si se cumple el criterio | Prueba: la selección con candidatos reutilizados da lo mismo que recalcularlos (datos sintéticos); el control de reproducibilidad frena si un puntaje recalculado no coincide; reportado con cualquier resultado; la grilla principal no se toca |
| 3.1 **Análisis complementario de desbalance:** pesos balanceados en los 4 modelos, 6 condiciones × 5 repeticiones, `runs_balanceado/` | Pruebas sintéticas: los pesos llegan al estimador (y al early stopping de XGBoost); no exporta artefactos |
| 3.2 **`make stats`**, sobre lo guardado: Friedman + Iman–Davenport, Nemenyi, Wilcoxon exacto + Holm + efectos (rango-biserial, mediana, Hodges–Lehmann con IC), signed-rank bayesiano + ROPE y sensibilidad, TOST de robustez, McNemar exacto + Holm por repetición, aleatorización de F1 + Holm, interacción (ANOVA + Spearman/Kendall) | Pruebas con predicciones y resultados **sintéticos de resultado conocido** (por ejemplo, un modelo idéntico a otro → equivalencia; uno dominante → Friedman significativo); semillas fijas; salida en `results/estadistica_*.csv` |
| 3.3 **`make report`**: CSV + PNG a 300 dpi con etiquetas en español y coma decimal (lista abajo) | Las figuras existen y se abren; cada figura sale de un CSV en `results/`; corre sobre `grid-smoke` y sobre la grilla real |
| **Cierre** | Suite verde; `make stats && make report` funcionan; punto de control en `docs/checkpoints/3-cierre-incremento.md` |

### Exportaciones para el capítulo 7 (cada figura con su CSV)

| Apartado | Contenido |
|---|---|
| 7.2 Desempeño | Tabla de F1 macro, accuracy, precisión y recall macro (media ± desvío entre repeticiones) por condición y modelo, con las líneas de base; curvas PR binarias (AP) de r = 0 |
| 7.3 Volumen | F1 macro vs. tamaño (proporción 0,50), una curva por modelo, con barras de desvío; binaria y multiclase |
| 7.4 Desbalance | F1 macro y recall de ataque vs. proporción; mapa de calor tamaño × proporción por modelo (binaria); **recall por familia** (binaria) |
| 7.4 bis Brechas | Mapas de calor de las brechas QSVC − RF, QSVC − XGBoost y QSVC − SVM (binaria) y curvas (multiclase), media ± desvío |
| 7.5 Convergencia y costo | Convergencia como fracción del máximo por modelo; horas-núcleo y participación de cada modelo; inferencia en ms por flujo |
| Techo de referencia | Referencia de pool completo frente al mejor resultado de la grilla, por tarea |
| Pruebas estadísticas | Friedman/Iman–Davenport, diagrama de diferencia crítica, Wilcoxon + Holm + efectos, McNemar (recuento sobre 5 repeticiones), aleatorización de F1 |
| Equivalencia | Probabilidades del signed-rank bayesiano (gráfico de barras apiladas por tarea) con la sensibilidad al ROPE; TOST en anexo |
| Sensibilidad de bandwidth | Elección por unidad (original vs. extendida); F1 de prueba original vs. extendida (pareado) |
| Desbalance complementario | Diferencia ponderado − sin ponderar por modelo y condición, con el recall por familia |
| Depuración e inviables | `depuracion.csv` (ya existe) e inviables (0, igual se exporta la tabla) |

## 3. Orden de ejecución

1. **Ya hecho:** chequeo de búsqueda (punto 0).
2. **Cuando apruebes la regla del punto 0:** código de 3.0 y 3.1 → etapa A de sensibilidad (≈ 1,1 h) → informe corto de A → etapa B (≈ 4,3 h) si corresponde → desbalance complementario (≈ 1,0–1,2 h). Total ≈ 6,4 h. Mientras corren, solo escribo código, sin nada pesado de CPU.
3. Después: `stats` y `report` sobre todo lo anterior, y cierre.

## Referencias

(Volumen y páginas a verificar contra la fuente antes de citarlas en el TIF.)

- Benavoli, A., Corani, G., & Mangili, F. (2016). Should we really use post-hoc tests based on mean-ranks? *JMLR*, 17(5), 1–10.
- Benavoli, A., Corani, G., Demšar, J., & Zaffalon, M. (2017). Time for a change: a tutorial for comparing multiple classifiers through Bayesian analysis. *JMLR*, 18(77), 1–36.
- Corani, G., Benavoli, A., Demšar, J., Mangili, F., & Zaffalon, M. (2017). Statistical comparison of classifiers through Bayesian hierarchical modelling. *Machine Learning*, 106, 1817–1837.
- Demšar, J. (2006). Statistical comparisons of classifiers over multiple data sets. *JMLR*, 7, 1–30.
- Dietterich, T. G. (1998). Approximate statistical tests for comparing supervised classification learning algorithms. *Neural Computation*, 10(7), 1895–1923.
- Kerby, D. S. (2014). The simple difference formula: an approach to teaching nonparametric correlation. *Comprehensive Psychology*, 3, 11.IT.3.1.
