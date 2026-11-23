# Punto de control — cierre del incremento 3 (estadística y exportación)

**Fecha:** 23/11/2026 · **Estado:** cerrado. Las cifras completas están en [`3-resultados.md`](3-resultados.md); este documento no repite ninguna tabla.

## Qué se hizo

- **Grilla extendida de kernel (P25–P27):** etapa A (r = 0, 28 unidades) y etapa B (r = 1..4, 112 unidades) del QSVC (simulado) y el SVM clásico (control), 0 fallas. RF, XGBoost y las líneas de base conservan la grilla original. La grilla original de kernel quedó archivada en `runs_archive/grilla-original-kernel/` (anexo).
- **`make stats`** (P28): Friedman + Iman–Davenport, Wilcoxon exacto + Holm con efectos, signed-rank bayesiano con sensibilidad al ROPE, Nemenyi y diferencia crítica (descriptivos), McNemar exacto + Holm y bootstrap pareado de F1 macro por repetición, interacción exploratoria, TOST en un anexo.
- **`make report`:** CSV + PNG de 300 dpi para 7.2–7.5, mapa de calor binario, brechas, equivalencia, costo y convergencia, techo de referencia y figuras de presentación (`results/figuras_presentacion/`).
- **Análisis complementario de desbalance (P27):** 30/30 unidades con ponderación de clases en `runs_balanceado/`, comparación pareada con la grilla principal, Wilcoxon por modelo y figura (`3-resultados.md`, sección 9).
- **Suite completa al cierre (23/11):** experimental 149 ✓, servicio 5 ✓, interfaz 1 ✓.

## Resultados en una línea

El QSVC (simulado) queda por debajo de Random Forest y XGBoost en las 28 condiciones de las dos tareas, y prácticamente empatado con el SVM clásico (control), con un costo de cómputo varias órdenes de magnitud mayor. Las cifras, las pruebas y su lectura están en `3-resultados.md` (secciones 3–6 y 9).

## Limitaciones conocidas (para el capítulo 7)

1. **C en el borde de la grilla.** Después de la etapa B, el 55,7 % de las unidades del QSVC y el 69,3 % de las del SVM clásico (control) eligen un valor de borde, casi siempre C = 1000. Por la regla fijada antes de la etapa A no se extiende más: afecta a los dos modelos de kernel por igual (no sesga QSVC vs. SVM), pero la brecha contra los árboles podría estar levemente sobreestimada (`3-resultados.md`, sección 2).
2. **Una unidad sin converger** (QSVC, `binary_n4000_p20`, r = 0, ajuste final en el tope de 100.000 iteraciones). Su artefacto es el que expone la aplicación para esa condición.
3. **Bloques no independientes:** las 28 condiciones son submuestras del mismo CIC-IDS2017 evaluadas en la misma prueba de 10.000 flujos; la inferencia vale para "estas condiciones de CIC-IDS2017".
4. **Multiclase con poca potencia** (N = 8 en Wilcoxon, N = 4 en el eje de desbalance) y desbalance complementario con N = 6 (ningún p puede sobrevivir a Holm); se leen como dirección.
5. **Interacción exploratoria:** la hipótesis surgió de los descriptivos; nada de la sección 5.3 es confirmatorio.
6. **Early stopping de XGBoost sobre el pliegue de validación** (P12): sesgo optimista leve, igual en todas las condiciones.
7. **Hipótesis no verificada** sobre por qué los pesos de clase empeoran a los métodos de kernel (C × peso ≈ margen duro); no se comprobó.
8. Simulación exacta por vector de estado, **sin ruido**: no dice nada del hardware cuántico real.

## Qué pasa a la aplicación

- **112 artefactos** en `artifacts/` (solo r = 0): 28 condiciones × {RF, XGBoost, QSVC (simulado), SVM clásico (control)}. Los del QSVC y el SVM son los de la **grilla extendida** (`version_id` terminado en `8015d1e7`); los de RF y XGBoost, los de la grilla original (`7ab35dc2`). Los 112 SHA-256 verifican.
- Cada artefacto trae `model.joblib`, `manifest.json` (métricas de CV y prueba, matriz de confusión, curva PR binaria, recall por familia, tiempos, convergencia, flags, recorte, importancia por permutación de RF y XGBoost) y `test_predictions.parquet` (`flow_id`, `family`, `y_true`, `y_pred`, `score` y, en la binaria, `score_attack`), que es lo que usa la clasificación instantánea de los flujos de prueba.
- `data/processed/schema.json`: 68 atributos en orden, clases por tarea y familias; es el contrato del validador del registro manual.
- `results/resumen_grilla_f1.csv` y `results/resumen_grilla_tiempos.csv`: media ± desvío entre las 5 repeticiones, para el tablero (decisión pendiente en `docs/db-schema.md`).
- **Requisito nuevo para el incremento 4 (23/11):** perfiles configurables con permisos en lugar de roles fijos (ver `docs/PLAN.md`, P29).
