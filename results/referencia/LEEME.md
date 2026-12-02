# Resultados del experimento de referencia (sin los modelos)

`manifiestos.json.gz` contiene los 112 manifiestos de la repetición 0 del experimento de la tesis
(28 condiciones × 4 modelos), tal como los escribió el módulo experimental en
`artifacts/<version_id>/manifest.json`, en un JSON comprimido de forma determinista
(formato `risqit-reference/1`). Con este archivo, un clon limpio del repositorio muestra el
experimento de referencia en el Panel aunque no tenga `artifacts/` (modelos «solo resultados»;
README, sección 3).

- Tamaño: 554.722 bytes.
- SHA-256: `47f2163995d20cb36c0ff3a3d7c823bd3182fdf18c2038b90d6365fda8b6a668`
- Regenerarlo desde `./artifacts`: `make reference-snapshot` (los mismos artefactos dan los mismos bytes).

No contiene los modelos (`model.joblib`) ni las predicciones de prueba: solo métricas, matrices de
confusión, curvas PR, importancia de atributos, tiempos, hiperparámetros, versiones y huellas.
