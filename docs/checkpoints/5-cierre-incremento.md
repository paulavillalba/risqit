# Punto de control — cierre del incremento 5 (registro de modelos, métricas y contrato)

**Fecha:** 23/11/2026 · **Estado:** cerrado. Se trabajó de corrido con el incremento 6; el contrato OpenAPI se congeló una sola vez, al final del 6 (`6-cierre-incremento.md`), y **espera tu revisión**.

## Qué quedó

- **Registro de artefactos** (`backend/app/registry/`): al iniciar la API y con `POST /api/models/scan`, cada carpeta nueva de `/artifacts` se registra solo si su manifiesto es válido y los SHA-256 de `model.joblib` y `test_predictions.parquet` coinciden con el manifiesto. Si no, no se registra y queda un evento `rechazo_artefacto` con el motivo. Un bloqueo consultivo evita dos escaneos simultáneos.
- **Verificación antes de cada carga (RNF-02):** toda carga posterior (API al arrancar, cambio de modelo activo, trabajador) compara el archivo con el `hashModelo` **registrado en la base**, antes de `joblib.load`. Un artefacto alterado no se deserializa: se audita (`etapa: carga` o `trabajador`) y el modelo queda "no disponible" con el motivo (`GET /api/config/active`). Hay una prueba que verifica que `joblib.load` ni siquiera se llama.
- **`metricaModelo`:** por modelo, la prueba de r = 0 (globales, por clase y tiempos), la CV de r = 0 (media ± desvío entre los 5 pliegues) y `prueba_repeticiones` (F1 macro y tiempos, media ± desvío entre las 5 repeticiones) desde `results/resumen_grilla_f1.csv` y `results/resumen_grilla_tiempos.csv`, con `./results` montado de solo lectura en `api`. Con los datos reales: **112 modelos y 5.096 filas**.
- **Modelos activos iniciales** (decisión 5 de `db-schema.md`): binaria n = 4000 / 0,20 y multiclase n = 4000 / 0,50 para RF, XGBoost y QSVC. El SVM clásico (control) no tiene modelo activo (no clasifica).
- **Cambio de modelo activo atómico:** primero se carga y verifica el artefacto nuevo, después una transacción apaga el anterior y prende el nuevo, y recién después del commit se cambia la memoria. Pruebas: si falla la escritura en la base, la memoria no cambia; si el artefacto nuevo está alterado, no cambia nada (503, auditado).
- **Rutas:** `GET /api/models`, `GET /api/models/{version}`, `POST /api/models/scan`, `GET/PUT /api/config/active`, `GET/PUT /api/config/settings`, `GET /api/metrics/conditions`, `/summary`, `/grid`, `/curves`, `/{version}`, `/{version}/importance`.
- **Inferencia del servicio** (`app/registry/inference.py`) sin importar `risqit_exp`: reconstruye el mapa ZZ y el `FidelityStatevectorKernel` desde la configuración guardada (no se deserializa ningún objeto de Qiskit).

## Verificado

- **Paridad de la inferencia** (`backend/scripts/check_inference_parity.py`, local): 24 artefactos reales (los 4 algoritmos, las 6 condiciones con n = 4000 y la 250/0,05) × 300 flujos reales de la prueba: **mismas clases en el 100 % y diferencia máxima de puntaje 0** contra lo que guardó el experimento.
- **Aplicación levantada:** al arrancar registró los 112 artefactos en tu base y activó los 6 modelos iniciales (`registro_modelo` × 112, `cambio_modelo_activo` × 6).

## Decisiones tomadas (avisame si querés otra cosa)

1. **Escaneo automático al iniciar la API**, además de `POST /api/models/scan`. Los eventos del arranque quedan sin usuario (`idUsuario` nulo). Así, si se agregan artefactos y se reinicia, se registran solos.
2. **Permisos de los artefactos:** el experimento los escribía con modo 0700 (`mkdtemp`) y el contenedor (otro usuario) no podía leerlos. `export.py` ahora deja 0755/0644 (con prueba) y **corregí los permisos de `artifacts/` y `results/` existentes** (`chmod -R a+rX`). No cambia ningún byte de los archivos ni sus huellas.
3. **Alcance `prueba` incluye los tiempos de r = 0** (búsqueda CV, entrenamiento, inferencia por flujo), porque son de la misma corrida que el artefacto.
4. **Rutas agregadas al contrato** que la especificación no nombraba: `/api/metrics/conditions` (filtros del tablero), `/api/metrics/grid` (mapa de calor), `GET/PUT /api/config/settings`, y el **lote (`POST /api/classify/batch`) ya implementado en el servicio** (era del incremento 8), para que el contrato congelado no tenga que cambiar después. En el 8 queda solo su pantalla.
5. **`GET /api/config/settings`** lo pueden leer "ver panel", "clasificar flujos" o "modificar configuración" (la pantalla de lote necesita el tope); solo "modificar configuración" lo cambia.
6. **Errores documentados** en el contrato con un único esquema `{"detail": "..."}`: 401 y 403 en toda ruta no pública, y 404, 409, 413 y 503 donde corresponden. Las 422 de validación de filas traen la lista de atributos con problemas.

## Comandos

```bash
make test-backend                                         # 100 pruebas del servicio
cd backend && uv run python scripts/check_inference_parity.py   # paridad con los artefactos reales
```
