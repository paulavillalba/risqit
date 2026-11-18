# Resultados del incremento 3 — Comparación principal (grilla extendida de kernel)

**Fecha:** 18/11/2026 · **Estado:** comparación principal completa (140/140 unidades, 0 fallas). Análisis complementario de desbalance: **completo** (30/30 unidades, 0 fallas; sección 9).

Todas las cifras salen de `runs/` y de los CSV de `results/` generados por `make grid-summary`, `make stats` y `make report`. Las tablas de este documento se generaron por código a partir de esos CSV (no se transcribieron a mano). Solo métricas de **prueba**; la CV no entra en ninguna inferencia.

**Qué se compara:** Random Forest, XGBoost y las líneas de base (grilla original, sin cambios) contra QSVC (simulado) y SVM clásico (control) de la **grilla extendida** (decisión 1, P25). 28 condiciones × 5 repeticiones.

---

## Resumen para público no técnico

- **La pregunta:** ¿un clasificador cuántico (simulado en una computadora común) detecta ataques en el tráfico de red mejor que dos métodos clásicos muy usados (Random Forest y XGBoost)?
- **Respuesta corta: no.** En las 28 situaciones probadas (distintas cantidades de datos y distintas proporciones de ataques), los dos métodos clásicos detectaron mejor que el clasificador cuántico **en todas**. La diferencia típica es de unos 3 a 6 puntos sobre 100 en la medida de acierto usada (F1 macro).
- **¿Es por ser cuántico?** No parece. Comparamos también contra un "primo" clásico del método cuántico (una SVM clásica, que trabaja de la misma manera pero sin la parte cuántica). El cuántico quedó **prácticamente empatado** con ese primo: en la tarea de 2 clases la SVM clásica fue apenas mejor (menos de 1 punto sobre 100), y en la tarea de 7 clases no hubo diferencia demostrable. Es decir: lo que pierde el cuántico frente a los árboles de decisión lo pierde por ser un "método de kernel", no por ser cuántico.
- **¿Y el costo?** Enorme. Entrenar el clasificador cuántico simulado se llevó el **97 %** del tiempo de cómputo de todo el experimento, y clasificar un solo flujo de red le cuesta unos **14 milisegundos**, contra **0,002 a 0,025 ms** de los otros tres modelos: más de mil veces más lento que Random Forest y XGBoost.
- **Cuándo se nota más la desventaja:** en la tarea de 2 clases, cuando hay **pocos ataques** en los datos de entrenamiento (5 % de ataques); con mitad y mitad, la brecha se achica bastante. En la tarea de 7 clases pasa lo contrario, pero con muy pocos puntos para afirmarlo.
- **¿Y si se le avisa al modelo que los ataques son pocos?** Se probó dando más peso a los ataques al entrenar. A Random Forest y XGBoost eso los ayudó a encontrar más ataques; al clasificador cuántico y a su primo clásico, en general, los empeoró. La conclusión no cambia (sección 9).
- **Con todos los datos disponibles** (2,2 millones de flujos), los métodos clásicos llegan a 0,99 sobre 1 en la tarea de 2 clases; el experimento usa como mucho 4.000 flujos porque el método cuántico simulado no puede con más.
- **Honestidad del procedimiento:** antes de comparar se revisó que la búsqueda de ajustes de los métodos cuánticos y de su primo clásico fuera justa, y se amplió. Aun ampliada, uno de los ajustes (C) quedó muchas veces en el valor máximo permitido; se decidió de antemano no seguir ampliando y se declara como limitación (sección 2).

---

## 1. Qué corrió

| Corrida | Unidades | Modelos | Inicio → fin | Duración | Estimación previa |
|---|---:|---|---|---:|---:|
| Etapa A (r = 0) | 28 | QSVC (simulado), SVM clásico (control) | 17/11 (ver `3.0-etapa-A.md`) | 1 h 08 min | ≈ 1,1 h |
| Etapa B (r = 1..4) | 112 | QSVC (simulado), SVM clásico (control) | 18/11 06:50 → 11:04 | 4 h 14 min | ≈ 4,3 h |

- **0 fallas**, 0 inviables. Estado final de `make grid-status`: 140/140.
- **Decisión sobre la etapa A (18/11):** opción 1, seguir con C ≤ 1000 e informar el borde de C como limitación. La cadena original (`kernel_stages.sh`) habría vuelto a frenar en la regla de A, así que la etapa B se lanzó con un paso suelto nuevo (`make kernel-step STEP=B`, `scripts/kernel_step.sh`). El análisis de desbalance se lanza aparte, después de este push (pedido del 18/11).
- **Suite completa:** 148 pruebas del módulo experimental, 5 del servicio y 1 del frontend, todas verdes. Incluye 11 pruebas nuevas de estadística con resultado conocido sobre datos **sintéticos** y una prueba de punta a punta de `stats` + `report` sobre la grilla sintética.

## 2. Regla de frenado después de la etapa B (limitación)

La regla fijada el 17/11 dice que, si después de la etapa B la proporción en el borde sigue arriba del 25 %, se informa como limitación sin más extensiones. **Sigue arriba en los dos modelos de kernel:**

| Modelo | Unidades | En el borde | Proporción | Con C = 1000 | Con bandwidth 3,0 / gamma 100 |
|---|---:|---:|---:|---:|---:|
| QSVC (simulado) | 140 | 78 | 55,7 % | 70 | 10 (bandwidth 3,0) |
| SVM clásico (control) | 140 | 97 | 69,3 % | 89 | 16 (gamma 100) |

Elecciones de la CV en las 140 unidades:

| Modelo | Hiperparámetro | Elegido (140 unidades) |
|---|---|---|
| QSVC (simulado) | bandwidth | 0,25: 2 · 0,5: 38 · 1,0: 34 · 1,5: 31 · 2,0: 25 · 3,0: 10 |
| QSVC (simulado) | C | 10: 23 · 100: 47 · 1000: 70 |
| SVM clásico (control) | gamma | scale: 7 · 0,1: 2 · 1: 16 · 10: 52 · 30: 47 · 100: 16 |
| SVM clásico (control) | C | 10: 8 · 100: 43 · 1000: 89 |

- **El borde que queda es C**, no bandwidth ni gamma (que quedaron en el interior en ≥ 89 % de las unidades). En la etapa A, la mitad de las elecciones de C = 1000 ganaban por menos de 0,005 de F1 en la CV (ver `3.0-etapa-A.md`).
- **Cómo leerlo:** la grilla extendida corrige el problema principal (bandwidth/gamma), pero los dos modelos de kernel podrían mejorar algo con C > 1000. Afecta **a los dos por igual**, así que la comparación QSVC vs. SVM clásico (control) no se sesga por esto; la comparación QSVC vs. árboles podría estar levemente a favor de los árboles. No se extiende más (regla fijada).
- **Convergencia:** 1 unidad del QSVC (simulado) sin converger en todas las 140 (`binary_n4000_p20`, r = 0, C = 1000, ajuste final en el tope de 100.000 iteraciones). SVM clásico (control): 0. Concentración del kernel: 0 unidades.
- Detalle por unidad: `results/grilla_extendida_seleccion_B.csv` y `runs/kernel_check_B.json`.

## 3. Desempeño (7.2)

### 3.1 Resumen por modelo

| Tarea | Modelo | F1 macro medio (media de las condiciones) | Mejor condición (media ± desvío) | Peor condición (media ± desvío) |
|---|---|---:|---|---|
| Binaria | Random Forest | 0,9227 | binary_n4000_p20: 0,9704 ± 0,0019 | binary_n0500_p05: 0,8362 ± 0,0271 |
| Binaria | XGBoost | 0,9098 | binary_n4000_p20: 0,9687 ± 0,0038 | binary_n0250_p05: 0,7403 ± 0,1368 |
| Binaria | QSVC (simulado) | 0,8596 | binary_n4000_p20: 0,9415 ± 0,0052 | binary_n0250_p05: 0,6822 ± 0,0328 |
| Binaria | SVM clásico (control) | 0,8717 | binary_n4000_p20: 0,9509 ± 0,0056 | binary_n0500_p05: 0,7120 ± 0,0487 |
| Binaria | Dummy (most_frequent) | 0,3759 | binary_n0250_p05: 0,4493 ± 0,0000 | binary_n0250_p50: 0,1555 ± 0,0000 |
| Binaria | Dummy (stratified) | 0,4769 | binary_n0250_p20: 0,4974 ± 0,0017 | binary_n0250_p50: 0,4425 ± 0,0051 |
| Multiclase | Random Forest | 0,8588 | multiclass_n2000_p20: 0,9152 ± 0,0086 | multiclass_n0250_p50: 0,7770 ± 0,0295 |
| Multiclase | XGBoost | 0,8404 | multiclass_n2000_p20: 0,8995 ± 0,0094 | multiclass_n0250_p50: 0,7455 ± 0,0310 |
| Multiclase | QSVC (simulado) | 0,8085 | multiclass_n2000_p20: 0,8650 ± 0,0119 | multiclass_n0250_p50: 0,7193 ± 0,0223 |
| Multiclase | SVM clásico (control) | 0,8109 | multiclass_n2000_p20: 0,8705 ± 0,0137 | multiclass_n0250_p50: 0,6965 ± 0,0244 |
| Multiclase | Dummy (most_frequent) | 0,1284 | multiclass_n0250_p50: 0,1284 ± 0,0000 | multiclass_n0250_p50: 0,1284 ± 0,0000 |
| Multiclase | Dummy (stratified) | 0,1264 | multiclass_n2000_p20: 0,1381 ± 0,0015 | multiclass_n4000_p50: 0,1192 ± 0,0012 |

- Ningún modelo queda cerca de las líneas de base: el peor resultado de cada modelo supera a la mejor línea de base de su tarea.
- Tabla completa (F1, accuracy, precisión y recall macro, media ± desvío): `results/tabla_7_2_desempeno.csv`. Curvas PR binarias de r = 0: `fig_7_2_curvas_pr.png` (+ AP de todas las condiciones en `fig_7_2_curvas_pr.csv`).

<details><summary>F1 macro de prueba por condición y modelo (168 filas)</summary>

| Tarea | Condición | Modelo | F1 macro de prueba (media ± desvío, 5 rep.) |
|---|---|---|---:|
| Binaria | binary_n0250_p05 | Random Forest | 0,8457 ± 0,0225 |
| Binaria | binary_n0250_p05 | XGBoost | 0,7403 ± 0,1368 |
| Binaria | binary_n0250_p05 | QSVC (simulado) | 0,6822 ± 0,0328 |
| Binaria | binary_n0250_p05 | SVM clásico (control) | 0,8015 ± 0,0686 |
| Binaria | binary_n0250_p05 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n0250_p05 | Dummy (stratified) | 0,4755 ± 0,0012 |
| Binaria | binary_n0250_p10 | Random Forest | 0,8822 ± 0,0267 |
| Binaria | binary_n0250_p10 | XGBoost | 0,8633 ± 0,0253 |
| Binaria | binary_n0250_p10 | QSVC (simulado) | 0,7725 ± 0,0637 |
| Binaria | binary_n0250_p10 | SVM clásico (control) | 0,7867 ± 0,0779 |
| Binaria | binary_n0250_p10 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n0250_p10 | Dummy (stratified) | 0,4912 ± 0,0055 |
| Binaria | binary_n0250_p20 | Random Forest | 0,8995 ± 0,0222 |
| Binaria | binary_n0250_p20 | XGBoost | 0,8732 ± 0,0277 |
| Binaria | binary_n0250_p20 | QSVC (simulado) | 0,8555 ± 0,0286 |
| Binaria | binary_n0250_p20 | SVM clásico (control) | 0,8398 ± 0,0213 |
| Binaria | binary_n0250_p20 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n0250_p20 | Dummy (stratified) | 0,4974 ± 0,0017 |
| Binaria | binary_n0250_p50 | Random Forest | 0,8752 ± 0,0191 |
| Binaria | binary_n0250_p50 | XGBoost | 0,8532 ± 0,0157 |
| Binaria | binary_n0250_p50 | QSVC (simulado) | 0,8441 ± 0,0270 |
| Binaria | binary_n0250_p50 | SVM clásico (control) | 0,8517 ± 0,0290 |
| Binaria | binary_n0250_p50 | Dummy (most_frequent) | 0,1555 ± 0,0000 |
| Binaria | binary_n0250_p50 | Dummy (stratified) | 0,4425 ± 0,0051 |
| Binaria | binary_n0500_p05 | Random Forest | 0,8362 ± 0,0271 |
| Binaria | binary_n0500_p05 | XGBoost | 0,8199 ± 0,0604 |
| Binaria | binary_n0500_p05 | QSVC (simulado) | 0,7179 ± 0,0421 |
| Binaria | binary_n0500_p05 | SVM clásico (control) | 0,7120 ± 0,0487 |
| Binaria | binary_n0500_p05 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n0500_p05 | Dummy (stratified) | 0,4764 ± 0,0010 |
| Binaria | binary_n0500_p10 | Random Forest | 0,9225 ± 0,0127 |
| Binaria | binary_n0500_p10 | XGBoost | 0,9163 ± 0,0118 |
| Binaria | binary_n0500_p10 | QSVC (simulado) | 0,8294 ± 0,0339 |
| Binaria | binary_n0500_p10 | SVM clásico (control) | 0,8158 ± 0,0728 |
| Binaria | binary_n0500_p10 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n0500_p10 | Dummy (stratified) | 0,4912 ± 0,0055 |
| Binaria | binary_n0500_p20 | Random Forest | 0,9396 ± 0,0044 |
| Binaria | binary_n0500_p20 | XGBoost | 0,9331 ± 0,0098 |
| Binaria | binary_n0500_p20 | QSVC (simulado) | 0,8694 ± 0,0375 |
| Binaria | binary_n0500_p20 | SVM clásico (control) | 0,8878 ± 0,0188 |
| Binaria | binary_n0500_p20 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n0500_p20 | Dummy (stratified) | 0,4974 ± 0,0017 |
| Binaria | binary_n0500_p50 | Random Forest | 0,9091 ± 0,0218 |
| Binaria | binary_n0500_p50 | XGBoost | 0,8928 ± 0,0137 |
| Binaria | binary_n0500_p50 | QSVC (simulado) | 0,8580 ± 0,0316 |
| Binaria | binary_n0500_p50 | SVM clásico (control) | 0,8800 ± 0,0171 |
| Binaria | binary_n0500_p50 | Dummy (most_frequent) | 0,1555 ± 0,0000 |
| Binaria | binary_n0500_p50 | Dummy (stratified) | 0,4425 ± 0,0051 |
| Binaria | binary_n1000_p05 | Random Forest | 0,9025 ± 0,0228 |
| Binaria | binary_n1000_p05 | XGBoost | 0,9009 ± 0,0232 |
| Binaria | binary_n1000_p05 | QSVC (simulado) | 0,8025 ± 0,0440 |
| Binaria | binary_n1000_p05 | SVM clásico (control) | 0,8044 ± 0,0483 |
| Binaria | binary_n1000_p05 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n1000_p05 | Dummy (stratified) | 0,4764 ± 0,0010 |
| Binaria | binary_n1000_p10 | Random Forest | 0,9383 ± 0,0085 |
| Binaria | binary_n1000_p10 | XGBoost | 0,9340 ± 0,0128 |
| Binaria | binary_n1000_p10 | QSVC (simulado) | 0,8832 ± 0,0223 |
| Binaria | binary_n1000_p10 | SVM clásico (control) | 0,8767 ± 0,0334 |
| Binaria | binary_n1000_p10 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n1000_p10 | Dummy (stratified) | 0,4912 ± 0,0055 |
| Binaria | binary_n1000_p20 | Random Forest | 0,9484 ± 0,0024 |
| Binaria | binary_n1000_p20 | XGBoost | 0,9460 ± 0,0103 |
| Binaria | binary_n1000_p20 | QSVC (simulado) | 0,9053 ± 0,0103 |
| Binaria | binary_n1000_p20 | SVM clásico (control) | 0,9176 ± 0,0129 |
| Binaria | binary_n1000_p20 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n1000_p20 | Dummy (stratified) | 0,4974 ± 0,0017 |
| Binaria | binary_n1000_p50 | Random Forest | 0,9345 ± 0,0090 |
| Binaria | binary_n1000_p50 | XGBoost | 0,9186 ± 0,0085 |
| Binaria | binary_n1000_p50 | QSVC (simulado) | 0,8964 ± 0,0056 |
| Binaria | binary_n1000_p50 | SVM clásico (control) | 0,9034 ± 0,0065 |
| Binaria | binary_n1000_p50 | Dummy (most_frequent) | 0,1555 ± 0,0000 |
| Binaria | binary_n1000_p50 | Dummy (stratified) | 0,4425 ± 0,0051 |
| Binaria | binary_n2000_p05 | Random Forest | 0,9327 ± 0,0107 |
| Binaria | binary_n2000_p05 | XGBoost | 0,9378 ± 0,0037 |
| Binaria | binary_n2000_p05 | QSVC (simulado) | 0,8500 ± 0,0560 |
| Binaria | binary_n2000_p05 | SVM clásico (control) | 0,8645 ± 0,0362 |
| Binaria | binary_n2000_p05 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n2000_p05 | Dummy (stratified) | 0,4764 ± 0,0010 |
| Binaria | binary_n2000_p10 | Random Forest | 0,9521 ± 0,0044 |
| Binaria | binary_n2000_p10 | XGBoost | 0,9511 ± 0,0072 |
| Binaria | binary_n2000_p10 | QSVC (simulado) | 0,9066 ± 0,0178 |
| Binaria | binary_n2000_p10 | SVM clásico (control) | 0,9122 ± 0,0205 |
| Binaria | binary_n2000_p10 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n2000_p10 | Dummy (stratified) | 0,4912 ± 0,0055 |
| Binaria | binary_n2000_p20 | Random Forest | 0,9566 ± 0,0048 |
| Binaria | binary_n2000_p20 | XGBoost | 0,9525 ± 0,0043 |
| Binaria | binary_n2000_p20 | QSVC (simulado) | 0,9179 ± 0,0049 |
| Binaria | binary_n2000_p20 | SVM clásico (control) | 0,9264 ± 0,0109 |
| Binaria | binary_n2000_p20 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n2000_p20 | Dummy (stratified) | 0,4974 ± 0,0017 |
| Binaria | binary_n2000_p50 | Random Forest | 0,9425 ± 0,0025 |
| Binaria | binary_n2000_p50 | XGBoost | 0,9300 ± 0,0027 |
| Binaria | binary_n2000_p50 | QSVC (simulado) | 0,9154 ± 0,0097 |
| Binaria | binary_n2000_p50 | SVM clásico (control) | 0,9323 ± 0,0084 |
| Binaria | binary_n2000_p50 | Dummy (most_frequent) | 0,1555 ± 0,0000 |
| Binaria | binary_n2000_p50 | Dummy (stratified) | 0,4425 ± 0,0051 |
| Binaria | binary_n4000_p05 | Random Forest | 0,9470 ± 0,0072 |
| Binaria | binary_n4000_p05 | XGBoost | 0,9516 ± 0,0047 |
| Binaria | binary_n4000_p05 | QSVC (simulado) | 0,8848 ± 0,0237 |
| Binaria | binary_n4000_p05 | SVM clásico (control) | 0,8925 ± 0,0164 |
| Binaria | binary_n4000_p05 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n4000_p05 | Dummy (stratified) | 0,4764 ± 0,0010 |
| Binaria | binary_n4000_p10 | Random Forest | 0,9582 ± 0,0056 |
| Binaria | binary_n4000_p10 | XGBoost | 0,9597 ± 0,0036 |
| Binaria | binary_n4000_p10 | QSVC (simulado) | 0,9250 ± 0,0089 |
| Binaria | binary_n4000_p10 | SVM clásico (control) | 0,9320 ± 0,0024 |
| Binaria | binary_n4000_p10 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n4000_p10 | Dummy (stratified) | 0,4912 ± 0,0055 |
| Binaria | binary_n4000_p20 | Random Forest | 0,9704 ± 0,0019 |
| Binaria | binary_n4000_p20 | XGBoost | 0,9687 ± 0,0038 |
| Binaria | binary_n4000_p20 | QSVC (simulado) | 0,9415 ± 0,0052 |
| Binaria | binary_n4000_p20 | SVM clásico (control) | 0,9509 ± 0,0056 |
| Binaria | binary_n4000_p20 | Dummy (most_frequent) | 0,4493 ± 0,0000 |
| Binaria | binary_n4000_p20 | Dummy (stratified) | 0,4974 ± 0,0017 |
| Binaria | binary_n4000_p50 | Random Forest | 0,9611 ± 0,0056 |
| Binaria | binary_n4000_p50 | XGBoost | 0,9533 ± 0,0055 |
| Binaria | binary_n4000_p50 | QSVC (simulado) | 0,9354 ± 0,0081 |
| Binaria | binary_n4000_p50 | SVM clásico (control) | 0,9467 ± 0,0081 |
| Binaria | binary_n4000_p50 | Dummy (most_frequent) | 0,1555 ± 0,0000 |
| Binaria | binary_n4000_p50 | Dummy (stratified) | 0,4425 ± 0,0051 |
| Multiclase | multiclass_n0250_p50 | Random Forest | 0,7770 ± 0,0295 |
| Multiclase | multiclass_n0250_p50 | XGBoost | 0,7455 ± 0,0310 |
| Multiclase | multiclass_n0250_p50 | QSVC (simulado) | 0,7193 ± 0,0223 |
| Multiclase | multiclass_n0250_p50 | SVM clásico (control) | 0,6965 ± 0,0244 |
| Multiclase | multiclass_n0250_p50 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n0250_p50 | Dummy (stratified) | 0,1205 ± 0,0024 |
| Multiclase | multiclass_n0500_p50 | Random Forest | 0,8235 ± 0,0337 |
| Multiclase | multiclass_n0500_p50 | XGBoost | 0,7874 ± 0,0094 |
| Multiclase | multiclass_n0500_p50 | QSVC (simulado) | 0,7568 ± 0,0431 |
| Multiclase | multiclass_n0500_p50 | SVM clásico (control) | 0,7629 ± 0,0306 |
| Multiclase | multiclass_n0500_p50 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n0500_p50 | Dummy (stratified) | 0,1202 ± 0,0026 |
| Multiclase | multiclass_n1000_p50 | Random Forest | 0,8544 ± 0,0227 |
| Multiclase | multiclass_n1000_p50 | XGBoost | 0,8334 ± 0,0203 |
| Multiclase | multiclass_n1000_p50 | QSVC (simulado) | 0,7812 ± 0,0344 |
| Multiclase | multiclass_n1000_p50 | SVM clásico (control) | 0,7981 ± 0,0253 |
| Multiclase | multiclass_n1000_p50 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n1000_p50 | Dummy (stratified) | 0,1203 ± 0,0029 |
| Multiclase | multiclass_n2000_p05 | Random Forest | 0,8366 ± 0,0108 |
| Multiclase | multiclass_n2000_p05 | XGBoost | 0,8206 ± 0,0173 |
| Multiclase | multiclass_n2000_p05 | QSVC (simulado) | 0,8031 ± 0,0103 |
| Multiclase | multiclass_n2000_p05 | SVM clásico (control) | 0,7967 ± 0,0232 |
| Multiclase | multiclass_n2000_p05 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n2000_p05 | Dummy (stratified) | 0,1373 ± 0,0012 |
| Multiclase | multiclass_n2000_p10 | Random Forest | 0,8867 ± 0,0127 |
| Multiclase | multiclass_n2000_p10 | XGBoost | 0,8819 ± 0,0111 |
| Multiclase | multiclass_n2000_p10 | QSVC (simulado) | 0,8517 ± 0,0218 |
| Multiclase | multiclass_n2000_p10 | SVM clásico (control) | 0,8510 ± 0,0229 |
| Multiclase | multiclass_n2000_p10 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n2000_p10 | Dummy (stratified) | 0,1361 ± 0,0056 |
| Multiclase | multiclass_n2000_p20 | Random Forest | 0,9152 ± 0,0086 |
| Multiclase | multiclass_n2000_p20 | XGBoost | 0,8995 ± 0,0094 |
| Multiclase | multiclass_n2000_p20 | QSVC (simulado) | 0,8650 ± 0,0119 |
| Multiclase | multiclass_n2000_p20 | SVM clásico (control) | 0,8705 ± 0,0137 |
| Multiclase | multiclass_n2000_p20 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n2000_p20 | Dummy (stratified) | 0,1381 ± 0,0015 |
| Multiclase | multiclass_n2000_p50 | Random Forest | 0,8794 ± 0,0087 |
| Multiclase | multiclass_n2000_p50 | XGBoost | 0,8657 ± 0,0167 |
| Multiclase | multiclass_n2000_p50 | QSVC (simulado) | 0,8280 ± 0,0202 |
| Multiclase | multiclass_n2000_p50 | SVM clásico (control) | 0,8427 ± 0,0216 |
| Multiclase | multiclass_n2000_p50 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n2000_p50 | Dummy (stratified) | 0,1193 ± 0,0027 |
| Multiclase | multiclass_n4000_p50 | Random Forest | 0,8979 ± 0,0168 |
| Multiclase | multiclass_n4000_p50 | XGBoost | 0,8892 ± 0,0116 |
| Multiclase | multiclass_n4000_p50 | QSVC (simulado) | 0,8628 ± 0,0177 |
| Multiclase | multiclass_n4000_p50 | SVM clásico (control) | 0,8689 ± 0,0191 |
| Multiclase | multiclass_n4000_p50 | Dummy (most_frequent) | 0,1284 ± 0,0000 |
| Multiclase | multiclass_n4000_p50 | Dummy (stratified) | 0,1192 ± 0,0012 |

</details>

### 3.2 Techo de referencia (fuera de la comparación)

| Tarea | Modelo | Fuente | Condición | F1 macro de prueba |
|---|---|---|---|---:|
| Binaria | Random Forest | Referencia (pool completo, 68 atributos) | pool completo | 0,9928 |
| Binaria | XGBoost | Referencia (pool completo, 68 atributos) | pool completo | 0,9931 |
| Multiclase | Random Forest | Referencia (pool completo, 68 atributos) | pool completo | 0,9626 |
| Multiclase | XGBoost | Referencia (pool completo, 68 atributos) | pool completo | 0,9621 |
| Binaria | QSVC (simulado) | Mejor condición de la grilla (media) | binary_n4000_p20 | 0,9415 |
| Binaria | Random Forest | Mejor condición de la grilla (media) | binary_n4000_p20 | 0,9704 |
| Binaria | SVM clásico (control) | Mejor condición de la grilla (media) | binary_n4000_p20 | 0,9509 |
| Binaria | XGBoost | Mejor condición de la grilla (media) | binary_n4000_p20 | 0,9687 |
| Multiclase | QSVC (simulado) | Mejor condición de la grilla (media) | multiclass_n2000_p20 | 0,8650 |
| Multiclase | Random Forest | Mejor condición de la grilla (media) | multiclass_n2000_p20 | 0,9152 |
| Multiclase | SVM clásico (control) | Mejor condición de la grilla (media) | multiclass_n2000_p20 | 0,8705 |
| Multiclase | XGBoost | Mejor condición de la grilla (media) | multiclass_n2000_p20 | 0,8995 |

Con 4.000 flujos y 8 componentes, Random Forest queda a 0,022 de su techo con el pool completo y 68 atributos en la binaria, y a 0,047 en la multiclase. Figura: `fig_techo_referencia.png`.

## 4. Pruebas estadísticas primarias

### 4.1 Friedman + Iman–Davenport (sobre las medias por condición)

| Tarea | Comparación | Modelo | Rango medio | N | χ² de Friedman | p | F de Iman–Davenport | p | Diferencia crítica (Nemenyi) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Binaria | 4 modelos | Random Forest | 1,150 | 20 | 50,10 | < 0,0001 | 96,15 | < 0,0001 | 1,05 |
| Binaria | 4 modelos | XGBoost | 1,950 | 20 | 50,10 | < 0,0001 | 96,15 | < 0,0001 | 1,05 |
| Binaria | 4 modelos | QSVC (simulado) | 3,800 | 20 | 50,10 | < 0,0001 | 96,15 | < 0,0001 | 1,05 |
| Binaria | 4 modelos | SVM clásico (control) | 3,100 | 20 | 50,10 | < 0,0001 | 96,15 | < 0,0001 | 1,05 |
| Binaria | 3 paradigmas | Random Forest | 1,150 | 20 | 34,90 | < 0,0001 | 130,02 | < 0,0001 | 0,74 |
| Binaria | 3 paradigmas | XGBoost | 1,850 | 20 | 34,90 | < 0,0001 | 130,02 | < 0,0001 | 0,74 |
| Binaria | 3 paradigmas | QSVC (simulado) | 3,000 | 20 | 34,90 | < 0,0001 | 130,02 | < 0,0001 | 0,74 |
| Multiclase | 4 modelos | Random Forest | 1,000 | 8 | 21,75 | < 0,0001 | 67,67 | < 0,0001 | 1,66 |
| Multiclase | 4 modelos | XGBoost | 2,000 | 8 | 21,75 | < 0,0001 | 67,67 | < 0,0001 | 1,66 |
| Multiclase | 4 modelos | QSVC (simulado) | 3,625 | 8 | 21,75 | < 0,0001 | 67,67 | < 0,0001 | 1,66 |
| Multiclase | 4 modelos | SVM clásico (control) | 3,375 | 8 | 21,75 | < 0,0001 | 67,67 | < 0,0001 | 1,66 |
| Multiclase | 3 paradigmas | Random Forest | 1,000 | 8 | 16,00 | 0,0003 | ∞ (orden idéntico en todas las condiciones) | < 0,0001 | 1,17 |
| Multiclase | 3 paradigmas | XGBoost | 2,000 | 8 | 16,00 | 0,0003 | ∞ (orden idéntico en todas las condiciones) | < 0,0001 | 1,17 |
| Multiclase | 3 paradigmas | QSVC (simulado) | 3,000 | 8 | 16,00 | 0,0003 | ∞ (orden idéntico en todas las condiciones) | < 0,0001 | 1,17 |

- En la multiclase, con los 3 paradigmas, el orden RF > XGBoost > QSVC se repite **en las 8 condiciones**: χ² alcanza su máximo y la F de Iman–Davenport es infinita (p = 0).
- **Limitación ya declarada:** los bloques son submuestras del mismo CIC-IDS2017 evaluadas en la misma prueba; la inferencia vale para "estas condiciones de CIC-IDS2017".

### 4.2 Wilcoxon exacto + Holm (inferencia por pares, primaria)

Diferencias A − B sobre las medias por condición; positivo = QSVC mejor. Familia de Holm: los 3 pares, por tarea. Tratamiento de ceros `zsplit` (no hubo ceros; `pratt` da lo mismo).

| Tarea | Modelo A | Modelo B | N | A mejor en | B mejor en | p exacto | p Holm | Rango-biserial | Mediana A − B | Hodges–Lehmann [IC 95 %] |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Binaria | QSVC (simulado) | Random Forest | 20 | 0 | 20 | < 0,0001 | < 0,0001 | −1,000 | −0,0483 | −0,0590 [−0,0776; −0,0413] |
| Binaria | QSVC (simulado) | XGBoost | 20 | 0 | 20 | < 0,0001 | < 0,0001 | −1,000 | −0,0426 | −0,0504 [−0,0643; −0,0340] |
| Binaria | QSVC (simulado) | SVM clásico (control) | 20 | 4 | 16 | 0,0083 | 0,0083 | −0,657 | −0,0081 | −0,0083 [−0,0132; −0,0018] |
| Multiclase | QSVC (simulado) | Random Forest | 8 | 0 | 8 | 0,0078 | 0,0234 | −1,000 | −0,0508 | −0,0508 [−0,0654; −0,0350] |
| Multiclase | QSVC (simulado) | XGBoost | 8 | 0 | 8 | 0,0078 | 0,0234 | −1,000 | −0,0303 | −0,0305 [−0,0414; −0,0238] |
| Multiclase | QSVC (simulado) | SVM clásico (control) | 8 | 3 | 5 | 0,6406 | 0,6406 | −0,222 | −0,0058 | −0,0047 [−0,0115; 0,0086] |

- **QSVC (simulado) vs. Random Forest y XGBoost:** el QSVC pierde en **todas** las condiciones de las dos tareas (rango-biserial −1). Binaria p Holm < 0,0001; multiclase p Holm = 0,023 (con N = 8 el p exacto mínimo es 2/2⁸ ≈ 0,0078, que es lo que se obtuvo).
- **QSVC (simulado) vs. SVM clásico (control):** binaria, el SVM es mejor en 16 de 20 condiciones, p Holm = 0,0083, Hodges–Lehmann −0,008 [−0,013; −0,002]: **una diferencia significativa pero chica**. Multiclase: sin diferencia demostrable (p = 0,64; IC de Hodges–Lehmann [−0,011; 0,009] incluye el 0).

### 4.3 Equivalencia: signed-rank bayesiano (primario: ROPE ±0,01, prior 0,5)

| Tarea | Modelo A | Modelo B | ROPE | Prior | P(B mejor) | P(equivalentes) | P(A mejor) |
|---|---|---|---:|---:|---:|---:|---:|
| Binaria | QSVC (simulado) | Random Forest | ±0,005 | 0,5 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | Random Forest | ±0,005 | 1,0 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | Random Forest | ±0,010 **(primario)** | 0,5 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | Random Forest | ±0,010 | 1,0 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | Random Forest | ±0,020 | 0,5 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | Random Forest | ±0,020 | 1,0 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | XGBoost | ±0,005 | 0,5 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | XGBoost | ±0,005 | 1,0 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | XGBoost | ±0,010 **(primario)** | 0,5 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | XGBoost | ±0,010 | 1,0 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | XGBoost | ±0,020 | 0,5 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | XGBoost | ±0,020 | 1,0 | 1,000 | 0,000 | 0,000 |
| Binaria | QSVC (simulado) | SVM clásico (control) | ±0,005 | 0,5 | 0,965 | 0,035 | 0,000 |
| Binaria | QSVC (simulado) | SVM clásico (control) | ±0,005 | 1,0 | 0,955 | 0,045 | 0,000 |
| Binaria | QSVC (simulado) | SVM clásico (control) | ±0,010 **(primario)** | 0,5 | 0,239 | 0,761 | 0,000 |
| Binaria | QSVC (simulado) | SVM clásico (control) | ±0,010 | 1,0 | 0,197 | 0,803 | 0,000 |
| Binaria | QSVC (simulado) | SVM clásico (control) | ±0,020 | 0,5 | 0,001 | 0,999 | 0,000 |
| Binaria | QSVC (simulado) | SVM clásico (control) | ±0,020 | 1,0 | 0,001 | 0,999 | 0,000 |
| Multiclase | QSVC (simulado) | Random Forest | ±0,005 | 0,5 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | Random Forest | ±0,005 | 1,0 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | Random Forest | ±0,010 **(primario)** | 0,5 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | Random Forest | ±0,010 | 1,0 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | Random Forest | ±0,020 | 0,5 | 0,999 | 0,001 | 0,000 |
| Multiclase | QSVC (simulado) | Random Forest | ±0,020 | 1,0 | 0,997 | 0,003 | 0,000 |
| Multiclase | QSVC (simulado) | XGBoost | ±0,005 | 0,5 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | XGBoost | ±0,005 | 1,0 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | XGBoost | ±0,010 **(primario)** | 0,5 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | XGBoost | ±0,010 | 1,0 | 1,000 | 0,000 | 0,000 |
| Multiclase | QSVC (simulado) | XGBoost | ±0,020 | 0,5 | 0,984 | 0,016 | 0,000 |
| Multiclase | QSVC (simulado) | XGBoost | ±0,020 | 1,0 | 0,950 | 0,050 | 0,000 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | ±0,005 | 0,5 | 0,618 | 0,269 | 0,113 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | ±0,005 | 1,0 | 0,551 | 0,352 | 0,097 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | ±0,010 **(primario)** | 0,5 | 0,061 | 0,935 | 0,004 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | ±0,010 | 1,0 | 0,040 | 0,957 | 0,004 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | ±0,020 | 0,5 | 0,000 | 1,000 | 0,000 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | ±0,020 | 1,0 | 0,000 | 1,000 | 0,000 |

- **QSVC vs. SVM clásico (control):** con el ROPE primario, P(equivalentes) = 0,76 en la binaria y 0,94 en la multiclase. Con ROPE ±0,005 la binaria se inclina al SVM (P = 0,97); con ±0,02 los dos son equivalentes (P ≥ 0,999). Es decir, la diferencia binaria está **entre 0,005 y 0,01 de F1**, lo mismo que dice Hodges–Lehmann. El prior (0,5 vs. 1,0) casi no cambia nada.
- **QSVC vs. Random Forest y XGBoost:** P(el otro es mejor) ≥ 0,95 en todas las combinaciones de ROPE y prior.
- Figuras: `fig_equivalencia_bayes.png` y `fig_equivalencia_bayes_sensibilidad.png`.

## 5. Pruebas secundarias

### 5.1 Nemenyi y diferencia crítica (descriptivo)

| Tarea | Modelo A | Modelo B | Diferencia de rangos | p Nemenyi |
|---|---|---|---:|---:|
| Binaria | Random Forest | XGBoost | −0,800 | 0,2035 |
| Binaria | Random Forest | QSVC (simulado) | −2,650 | < 0,0001 |
| Binaria | Random Forest | SVM clásico (control) | −1,950 | < 0,0001 |
| Binaria | XGBoost | QSVC (simulado) | −1,850 | < 0,0001 |
| Binaria | XGBoost | SVM clásico (control) | −1,150 | 0,0250 |
| Binaria | QSVC (simulado) | SVM clásico (control) | 0,700 | 0,3159 |
| Multiclase | Random Forest | XGBoost | −1,000 | 0,4080 |
| Multiclase | Random Forest | QSVC (simulado) | −2,625 | 0,0003 |
| Multiclase | Random Forest | SVM clásico (control) | −2,375 | 0,0013 |
| Multiclase | XGBoost | QSVC (simulado) | −1,625 | 0,0573 |
| Multiclase | XGBoost | SVM clásico (control) | −1,375 | 0,1435 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | 0,250 | 0,9803 |

Figura: `fig_diferencia_critica.png`. Coincide con Wilcoxon salvo en un punto: en la multiclase Nemenyi no separa a XGBoost del QSVC (p = 0,057), mientras que Wilcoxon sí (8 de 8). Es la falta de potencia de Nemenyi con N = 8 que se anticipó en el plan; la inferencia por pares es la de Wilcoxon.

### 5.2 McNemar exacto y bootstrap pareado de F1 macro (por condición y repetición)

Familia de Holm: todas las condiciones × los 3 pares, por tarea y repetición. Bootstrap: B = 9.999 remuestreos de los 10.000 flujos de prueba, los mismos para los dos modelos del par (semilla 42), p bilateral de la distribución centrada. **El recuento "en cuántas" es descriptivo** (las 5 repeticiones comparten la prueba; no se combinan p-valores).

| Tarea | Modelo A | Modelo B | Prueba | Pruebas (condición × rep.) | Significativas (Holm) | A favor de A | A favor de B |
|---|---|---|---|---:|---:|---:|---:|
| Binaria | QSVC (simulado) | Random Forest | McNemar exacto | 100 | 98 | 0 | 98 |
| Binaria | QSVC (simulado) | XGBoost | McNemar exacto | 100 | 96 | 5 | 91 |
| Binaria | QSVC (simulado) | SVM clásico (control) | McNemar exacto | 100 | 66 | 9 | 57 |
| Multiclase | QSVC (simulado) | Random Forest | McNemar exacto | 40 | 38 | 0 | 38 |
| Multiclase | QSVC (simulado) | XGBoost | McNemar exacto | 40 | 36 | 1 | 35 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | McNemar exacto | 40 | 20 | 5 | 15 |
| Binaria | QSVC (simulado) | Random Forest | Bootstrap pareado de F1 macro | 100 | 98 | 0 | 98 |
| Binaria | QSVC (simulado) | XGBoost | Bootstrap pareado de F1 macro | 100 | 95 | 4 | 91 |
| Binaria | QSVC (simulado) | SVM clásico (control) | Bootstrap pareado de F1 macro | 100 | 71 | 13 | 58 |
| Multiclase | QSVC (simulado) | Random Forest | Bootstrap pareado de F1 macro | 40 | 34 | 0 | 34 |
| Multiclase | QSVC (simulado) | XGBoost | Bootstrap pareado de F1 macro | 40 | 26 | 0 | 26 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | Bootstrap pareado de F1 macro | 40 | 16 | 5 | 11 |

Detalle: `estadistica_mcnemar.csv`, `estadistica_bootstrap_f1.csv` y sus `_recuento.csv`.

### 5.3 Interacción (exploratoria)

**Binaria:** ANOVA de dos factores (tipo II) sobre las brechas por repetición (100 observaciones, 5 por celda).

| Tarea | Modelo A | Modelo B | Término | F | p | Shapiro (residuos) p | Levene (celdas) p |
|---|---|---|---|---:|---:|---:|---:|
| Binaria | QSVC (simulado) | Random Forest | tamaño | 8,01 | < 0,0001 | < 0,0001 | 0,0014 |
| Binaria | QSVC (simulado) | Random Forest | proporción | 21,08 | < 0,0001 | < 0,0001 | 0,0014 |
| Binaria | QSVC (simulado) | Random Forest | tamaño × proporción | 1,48 | 0,1504 | < 0,0001 | 0,0014 |
| Binaria | QSVC (simulado) | XGBoost | tamaño | 1,71 | 0,1561 | < 0,0001 | < 0,0001 |
| Binaria | QSVC (simulado) | XGBoost | proporción | 9,03 | < 0,0001 | < 0,0001 | < 0,0001 |
| Binaria | QSVC (simulado) | XGBoost | tamaño × proporción | 0,56 | 0,8711 | < 0,0001 | < 0,0001 |
| Binaria | QSVC (simulado) | SVM clásico (control) | tamaño | 2,24 | 0,0721 | < 0,0001 | 0,1336 |
| Binaria | QSVC (simulado) | SVM clásico (control) | proporción | 2,86 | 0,0419 | < 0,0001 | 0,1336 |
| Binaria | QSVC (simulado) | SVM clásico (control) | tamaño × proporción | 3,77 | 0,0002 | < 0,0001 | 0,1336 |

Correlaciones de rango sobre las brechas medias por condición (binaria: exploratorio; multiclase: descriptivo, sin potencia; con N = 4 el p exacto mínimo es 2/24 ≈ 0,083):

| Tarea | Modelo A | Modelo B | Factor | N | ρ de Spearman | p | τ-b de Kendall | p |
|---|---|---|---|---:|---:|---:|---:|---:|
| Binaria | QSVC (simulado) | Random Forest | tamaño | 20 | 0,515 | 0,0201 | 0,413 | 0,0168 |
| Binaria | QSVC (simulado) | Random Forest | proporción | 20 | 0,776 | < 0,0001 | 0,640 | 0,0003 |
| Multiclase | QSVC (simulado) | Random Forest | tamaño | 5 | 0,600 | 0,3500 | 0,400 | 0,4833 |
| Multiclase | QSVC (simulado) | Random Forest | proporción | 4 | −1,000 | 0,0833 | −1,000 | 0,0833 |
| Binaria | QSVC (simulado) | XGBoost | tamaño | 20 | 0,159 | 0,5020 | 0,138 | 0,4254 |
| Binaria | QSVC (simulado) | XGBoost | proporción | 20 | 0,830 | < 0,0001 | 0,699 | < 0,0001 |
| Multiclase | QSVC (simulado) | XGBoost | tamaño | 5 | −0,300 | 0,6833 | −0,200 | 0,8167 |
| Multiclase | QSVC (simulado) | XGBoost | proporción | 4 | −1,000 | 0,0833 | −1,000 | 0,0833 |
| Binaria | QSVC (simulado) | SVM clásico (control) | tamaño | 20 | −0,018 | 0,9386 | −0,034 | 0,8421 |
| Binaria | QSVC (simulado) | SVM clásico (control) | proporción | 20 | −0,202 | 0,3939 | −0,142 | 0,4194 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | tamaño | 5 | −0,600 | 0,3500 | −0,400 | 0,4833 |
| Multiclase | QSVC (simulado) | SVM clásico (control) | proporción | 4 | −1,000 | 0,0833 | −1,000 | 0,0833 |

- **Brechas QSVC − RF y QSVC − XGBoost (binaria):** dependen de la **proporción de ataque** (F = 21,1 y 9,0, p < 0,0001) y se achican cuando la proporción sube (ρ = 0,78 y 0,83). El tamaño solo importa frente a RF. Sin interacción tamaño × proporción.
- **Brecha QSVC − SVM (binaria):** la interacción sale significativa (p = 0,00015), pero los residuos no son normales (Shapiro p < 0,0001) y no hay tendencia monótona con ninguno de los factores. Se lee como ruido estructurado entre celdas, no como un patrón.
- **Multiclase:** en el eje de desbalance, las tres brechas son monótonas (ρ = −1, p exacto = 0,083): con más proporción de ataque, el QSVC queda más atrás. Es la dirección **contraria** a la binaria. Con 4 puntos no hay potencia; queda como descripción.
- **Advertencia:** la hipótesis surgió de mirar los datos descriptivos (punto 6 del plan). Ninguna de estas pruebas es confirmatoria.
- Figuras: `fig_brechas_binaria.png`, `fig_brechas_multiclase.png`, `fig_7_4_mapa_calor_f1.png`, `fig_7_4_desbalance.png`, `fig_7_4_recall_familia.png`.

### 5.4 TOST (anexo, robustez)

Margen ±0,01, t pareado sobre las medias por condición. Ningún par resulta equivalente: QSVC vs. SVM clásico (control) p = 0,63 (binaria) y p = 0,067 (multiclase); frente a RF y XGBoost, p > 0,99. Es más estricto que el bayesiano porque exige que **todo** el IC de la media quede dentro de ±0,01. Detalle: `estadistica_tost.csv`.

## 6. Convergencia y costo (7.5)

| Tarea | Modelo | Horas-núcleo (búsqueda CV + ajuste final) | Participación | Inferencia (ms por flujo, media ± desvío) | Convergencia (fracción del máximo, media / máx.) | Sin converger |
|---|---|---:|---:|---:|---:|---:|
| Binaria | Random Forest | 0,420 | 1,8 % | 0,0057 ± 0,0023 | 0,312 / 0,950 | 0 |
| Binaria | XGBoost | 0,066 | 0,3 % | 0,0024 ± 0,0012 | 0,288 / 0,853 | 0 |
| Binaria | QSVC (simulado) | 22,497 | 97,3 % | 13,6889 ± 9,6077 | 0,096 / 0,581 | 1 |
| Binaria | SVM clásico (control) | 0,134 | 0,6 % | 0,0156 ± 0,0111 | 0,095 / 0,562 | 0 |
| Multiclase | Random Forest | 0,198 | 2,1 % | 0,0071 ± 0,0019 | 0,294 / 0,625 | 0 |
| Multiclase | XGBoost | 0,111 | 1,2 % | 0,0132 ± 0,0068 | 0,285 / 0,640 | 0 |
| Multiclase | QSVC (simulado) | 9,101 | 95,9 % | 14,2463 ± 7,9039 | 0,047 / 0,186 | 0 |
| Multiclase | SVM clásico (control) | 0,077 | 0,8 % | 0,0251 ± 0,0126 | 0,041 / 0,204 | 0 |

- El QSVC (simulado) se lleva el **97,3 % (binaria) y 95,9 % (multiclase)** de las horas-núcleo, con la caché de vectores de estado apagada (decisión 3).
- Inferencia: ≈ 14 ms por flujo para el QSVC (simulado) contra 0,002–0,025 ms de los otros tres modelos.
- La convergencia de RF y XGBoost (fracción del máximo de árboles/rondas) no es comparable con la de los SVC (iteraciones de libsvm sobre `max_iter` = 100.000): cada fracción se lee dentro de su modelo.
- Figuras: `fig_7_5_costo.png`, `fig_7_5_convergencia.png`.

## 7. Grilla extendida vs. original (anexo)

Pareado por unidad (mismas submuestras y pliegues), F1 macro de prueba:

| Tarea | Modelo | Unidades | Suben | Bajan | Iguales | Mediana extendida − original | Media |
|---|---|---:|---:|---:|---:|---:|---:|
| Binaria | QSVC (simulado) | 100 | 57 | 31 | 12 | 0,0033 | 0,0017 |
| Binaria | SVM clásico (control) | 100 | 69 | 28 | 3 | 0,0174 | 0,0135 |
| Multiclase | QSVC (simulado) | 40 | 32 | 6 | 2 | 0,0374 | 0,0537 |
| Multiclase | SVM clásico (control) | 40 | 33 | 6 | 1 | 0,0359 | 0,0577 |

Figura: `fig_grilla_extendida.png`. La extensión ayuda a los dos modelos de kernel en una medida parecida y bastante más en la multiclase. **Esto se muestra por transparencia; la decisión de extender se tomó por la CV, no por la prueba.**

## 8. Archivos

- **Estadística (`make stats`):** `results/estadistica_{friedman, nemenyi, wilcoxon, bayes, tost, mcnemar, mcnemar_recuento, bootstrap_f1, bootstrap_f1_recuento, interaccion_anova, interaccion_correlaciones, desbalance_pares, desbalance_wilcoxon}.csv`.
- **Informe (`make report`):** `results/tabla_7_2_desempeno.csv`, `inviables.csv` (vacío: 0 inviables) y cada figura `fig_*.png` con su `fig_*.csv` del mismo nombre. 300 dpi, etiquetas en español, coma decimal en las figuras (los CSV conservan el punto, como el resto de `results/`).
- **Presentación:** `results/figuras_presentacion/p1_desempeno_general.png`, `p2_volumen.png`, `p3_desbalance.png`, `p4_costo.png`, `p5_equivalencia.png` (16:9, letra grande).
- **Resumen descriptivo:** `results/resumen_grilla_f1.csv` y `results/resumen_grilla_tiempos.csv` (regenerados con la grilla extendida).
- **Comandos:** `make grid-summary && make stats && make report` (≈ 1 min y ≈ 30 s con 7 procesos).

## 9. Análisis complementario de desbalance

**Qué corrió:** `make kernel-step STEP=imbalance`, 18/11 11:11 → 12:23 (**1 h 12 min**, 7 procesos), 30/30 unidades (6 condiciones × 5 repeticiones, cada unidad con los 4 modelos), **0 fallas**, 0 inviables. Resultados en `runs_balanceado/` (no versionado, sin artefactos ni líneas de base). La estimación del plan era ≈ 1,0–1,3 h con la grilla original y ≈ 1,8–2 h con la extendida; tardó menos.

**Diseño (punto 7 de `3-plan.md`):** `class_weight="balanced"` en Random Forest, SVM clásico (control) y el SVC del QSVC (simulado); `sample_weight` balanceado en XGBoost, también en el early stopping. Mismas submuestras, pliegues y grilla de hiperparámetros (extendida para QSVC y SVM) que la comparación principal; los hiperparámetros se vuelven a elegir por CV con los pesos. La comparación es **pareada** (misma condición y repetición) contra la grilla principal sin ponderar. Condiciones: las cinco binarias con 5 % de ataque y la multiclase n = 2000 con 5 %.

**Suite después de este análisis:** 149 pruebas del módulo experimental en verde (se agregó la prueba sintética del Wilcoxon de desbalance).

**Aviso de scikit-learn:** el log trae el `UserWarning` de Random Forest sobre `class_weight="balanced"` con `warm_start`. No afecta los resultados: `warm_start` solo se usa para medir la convergencia, agregando árboles sobre el **mismo** pliegue (`rf.py`, línea 85), así que los pesos calculados para ese pliegue no cambian. El ajuste final (línea 117) no usa `warm_start`.

### 9.1 Ponderado vs. sin ponderar, por condición (media ± desvío entre las 5 repeticiones)

Diferencia = ponderado − sin ponderar (positiva: los pesos ayudan). En la multiclase, "recall de ataque" es el promedio del recall de las 6 familias de ataque.

| Tarea | Condición | Modelo | F1 macro sin ponderar | F1 macro ponderado | Diferencia (media ± desvío) | Recall de ataque sin ponderar | Recall de ataque ponderado | Diferencia (media ± desvío) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Binaria | binary_n0250_p05 | Random Forest | 0,8457 | 0,8490 | +0,0033 ± 0,0102 | 0,5992 | 0,6515 | +0,0523 ± 0,0109 |
| Binaria | binary_n0250_p05 | XGBoost | 0,7403 | 0,8145 | +0,0742 ± 0,1151 | 0,4130 | 0,6506 | +0,2376 ± 0,2920 |
| Binaria | binary_n0250_p05 | QSVC (simulado) | 0,6822 | 0,6514 | −0,0308 ± 0,0668 | 0,3056 | 0,2760 | −0,0295 ± 0,1123 |
| Binaria | binary_n0250_p05 | SVM clásico (control) | 0,8015 | 0,7333 | −0,0682 ± 0,1301 | 0,5231 | 0,4837 | −0,0394 ± 0,2698 |
| Binaria | binary_n0500_p05 | Random Forest | 0,8362 | 0,8590 | +0,0228 ± 0,0465 | 0,5891 | 0,6909 | +0,1018 ± 0,1100 |
| Binaria | binary_n0500_p05 | XGBoost | 0,8199 | 0,8439 | +0,0240 ± 0,0849 | 0,5649 | 0,7537 | +0,1888 ± 0,1433 |
| Binaria | binary_n0500_p05 | QSVC (simulado) | 0,7179 | 0,6743 | −0,0436 ± 0,0400 | 0,3761 | 0,3336 | −0,0425 ± 0,0543 |
| Binaria | binary_n0500_p05 | SVM clásico (control) | 0,7120 | 0,6868 | −0,0252 ± 0,0589 | 0,3614 | 0,3660 | +0,0046 ± 0,1065 |
| Binaria | binary_n1000_p05 | Random Forest | 0,9025 | 0,9200 | +0,0176 ± 0,0131 | 0,7368 | 0,8045 | +0,0677 ± 0,0366 |
| Binaria | binary_n1000_p05 | XGBoost | 0,9009 | 0,8966 | −0,0044 ± 0,0193 | 0,7392 | 0,7978 | +0,0587 ± 0,0190 |
| Binaria | binary_n1000_p05 | QSVC (simulado) | 0,8025 | 0,7728 | −0,0297 ± 0,0391 | 0,5315 | 0,4835 | −0,0479 ± 0,0875 |
| Binaria | binary_n1000_p05 | SVM clásico (control) | 0,8044 | 0,7913 | −0,0130 ± 0,0540 | 0,5288 | 0,5247 | −0,0041 ± 0,1236 |
| Binaria | binary_n2000_p05 | Random Forest | 0,9327 | 0,9424 | +0,0097 ± 0,0097 | 0,8121 | 0,8626 | +0,0505 ± 0,0234 |
| Binaria | binary_n2000_p05 | XGBoost | 0,9378 | 0,9239 | −0,0139 ± 0,0063 | 0,8303 | 0,8729 | +0,0426 ± 0,0185 |
| Binaria | binary_n2000_p05 | QSVC (simulado) | 0,8500 | 0,8062 | −0,0438 ± 0,0427 | 0,6369 | 0,5714 | −0,0655 ± 0,0905 |
| Binaria | binary_n2000_p05 | SVM clásico (control) | 0,8645 | 0,8401 | −0,0244 ± 0,0429 | 0,6578 | 0,6393 | −0,0185 ± 0,0941 |
| Binaria | binary_n4000_p05 | Random Forest | 0,9470 | 0,9552 | +0,0082 ± 0,0075 | 0,8518 | 0,8883 | +0,0365 ± 0,0194 |
| Binaria | binary_n4000_p05 | XGBoost | 0,9516 | 0,9472 | −0,0044 ± 0,0045 | 0,8669 | 0,9051 | +0,0381 ± 0,0155 |
| Binaria | binary_n4000_p05 | QSVC (simulado) | 0,8848 | 0,9022 | +0,0174 ± 0,0282 | 0,7127 | 0,7911 | +0,0784 ± 0,0629 |
| Binaria | binary_n4000_p05 | SVM clásico (control) | 0,8925 | 0,8936 | +0,0012 ± 0,0314 | 0,7221 | 0,7510 | +0,0289 ± 0,0816 |
| Multiclase | multiclass_n2000_p05 | Random Forest | 0,8366 | 0,8168 | −0,0197 ± 0,0104 | 0,7560 | 0,8237 | +0,0677 ± 0,0417 |
| Multiclase | multiclass_n2000_p05 | XGBoost | 0,8206 | 0,7797 | −0,0408 ± 0,0304 | 0,7325 | 0,7744 | +0,0419 ± 0,0254 |
| Multiclase | multiclass_n2000_p05 | QSVC (simulado) | 0,8031 | 0,7575 | −0,0456 ± 0,0237 | 0,7590 | 0,7772 | +0,0182 ± 0,0255 |
| Multiclase | multiclass_n2000_p05 | SVM clásico (control) | 0,7967 | 0,7736 | −0,0231 ± 0,0398 | 0,7491 | 0,7662 | +0,0171 ± 0,0751 |

### 9.2 Wilcoxon exacto por modelo (N = 6 condiciones, poca potencia)

Cada condición entra con la media de sus 5 repeticiones; se juntan las 6 condiciones de las dos tareas, como fijaba el plan. **Con N = 6, el p exacto mínimo posible es 2/2⁶ ≈ 0,031**, y con Holm sobre los 4 modelos (por métrica) el mínimo sube a 0,125. Ninguna prueba puede salir significativa después de Holm, así que esta tabla se lee como **dirección y consistencia**, no como confirmación.

| Modelo | Métrica | N | Ponderado mejor en | Sin ponderar mejor en | Mediana de la diferencia | p exacto | p Holm | Rango-biserial |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Random Forest | F1 macro | 6 | 5 | 1 | 0,0089 | 0,3125 | 0,6250 | 0,524 |
| Random Forest | Recall de ataque | 6 | 6 | 0 | 0,0600 | 0,0312 | 0,1250 | 1,000 |
| XGBoost | F1 macro | 6 | 2 | 4 | −0,0044 | 1,0000 | 1,0000 | −0,048 |
| XGBoost | Recall de ataque | 6 | 6 | 0 | 0,0506 | 0,0312 | 0,1250 | 1,000 |
| QSVC (simulado) | F1 macro | 6 | 1 | 5 | −0,0372 | 0,0625 | 0,2500 | −0,905 |
| QSVC (simulado) | Recall de ataque | 6 | 2 | 4 | −0,0360 | 0,5625 | 1,0000 | −0,333 |
| SVM clásico (control) | F1 macro | 6 | 1 | 5 | −0,0238 | 0,0625 | 0,2500 | −0,905 |
| SVM clásico (control) | Recall de ataque | 6 | 3 | 3 | 0,0002 | 1,0000 | 1,0000 | −0,048 |

### 9.3 Recall por familia en la binaria (diferencia media ponderado − sin ponderar, 5 condiciones × 5 repeticiones)

| Modelo | DoS | DDoS | PortScan | FuerzaBruta | Web | Botnet |
|---|---:|---:|---:|---:|---:|---:|
| Random Forest | +0,031 | +0,087 | +0,124 | +0,065 | +0,093 | +0,089 |
| XGBoost | +0,105 | +0,121 | +0,157 | +0,092 | +0,142 | +0,082 |
| QSVC (simulado) | −0,092 | +0,016 | −0,008 | +0,089 | +0,181 | +0,050 |
| SVM clásico (control) | −0,076 | +0,003 | +0,044 | +0,097 | +0,308 | +0,091 |

### 9.4 Lectura

- **Random Forest y XGBoost:** los pesos suben el recall de ataque en **las 6 condiciones** (mediana +0,06 y +0,05; p exacto 0,031, el mínimo posible; Holm 0,125) y en las 6 familias. El F1 macro casi no cambia: Random Forest sube un poco (mediana +0,009), XGBoost queda mixto (2 a favor, 4 en contra). Es lo esperado: los pesos cambian precisión por recall.
- **QSVC (simulado) y SVM clásico (control):** los pesos **empeoran** el F1 macro en 5 de 6 condiciones (medianas −0,037 y −0,024; p 0,0625) y no mejoran el recall de ataque de forma consistente. La excepción es n = 4000, donde el QSVC mejora (+0,017 en F1, +0,078 en recall). En la binaria, los dos métodos de kernel pierden recall en DoS (−0,09 y −0,08) y ganan en Web (+0,18 y +0,31): los pesos redistribuyen entre familias en vez de subir el recall en todas.
- **Hipótesis, no verificada:** con `class_weight="balanced"`, el SVC multiplica C por el peso de la clase (≈ 10 para el ataque al 5 %). Como C ya queda muchas veces en 1000 (sección 2), la clase minoritaria queda cerca de margen duro, lo que puede sobreajustar. Comprobarlo requeriría mirar los hiperparámetros elegidos con pesos; no se hizo.
- **Multiclase (n = 2000, 5 %):** los pesos bajan el F1 macro de los 4 modelos (entre −0,020 y −0,046) y suben el recall medio de ataque (entre +0,017 y +0,068).
- **¿Cambia la conclusión principal?** No. Con pesos, el QSVC sigue por debajo de Random Forest y de XGBoost en **las 6 condiciones** (F1 macro ponderado de la tabla 9.1), y como los pesos ayudan a los árboles y perjudican a los métodos de kernel, la brecha a 5 % de ataque **se agranda en 5 de 6 condiciones** (todas menos binaria n = 4000), tanto frente a Random Forest como frente a XGBoost. La desventaja del QSVC con pocos ataques (sección 5) no se explica por no haber ponderado las clases.
- **Figura:** `results/fig_desbalance_ponderado.png` (+ `.csv`). Pruebas: `results/estadistica_desbalance_pares.csv` (120 pares unidad × modelo) y `results/estadistica_desbalance_wilcoxon.csv`.

## 10. Pendiente para cerrar el incremento 3

- Punto de control de cierre `docs/checkpoints/3-cierre-incremento.md` y confirmación para pasar al incremento 4.
