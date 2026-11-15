# Versiones fijadas

Verificadas el 14/11/2026 con **Python 3.12.16** (gestionado por `uv`; el Python del sistema, 3.14, no se usa).

## Bibliotecas compartidas (`constraints.txt`)

Tienen que ser **idénticas** en `experiment/` y `backend/`, porque los modelos se entrenan en un entorno y se deserializan en el otro (joblib/pickle no garantiza compatibilidad entre versiones).

| Biblioteca | Versión | Nota |
|---|---|---|
| numpy | 2.5.4 | Requerido ≥ 2.0 por qiskit-machine-learning 0.9 |
| scipy | 1.18.1 | |
| pandas | 3.1.1 | |
| pyarrow | 26.0.1 | Parquet |
| joblib | 1.6.0 | Serialización de artefactos |
| scikit-learn | 1.9.1 | qiskit-machine-learning 0.9.1 pide ≥ 1.2 |
| xgboost-cpu | 3.4.1 | Wheel oficial **solo CPU** de XGBoost (mismo código que `xgboost`). Evita bajar ~300 MB de NCCL/CUDA y garantiza que no se use la GPU |
| qiskit | 2.6.2 | Línea 2.x |
| qiskit-machine-learning | 0.9.1 | Línea compatible con Qiskit 2.x (pide `qiskit>=2.0`). Los mapas de características son funciones (`zz_feature_map`) |

### Verificación realizada

Además de resolver las dependencias sin conflictos, en un entorno limpio con estas versiones se corrió una prueba de humo:

- `zz_feature_map(8, reps=2, entanglement="linear")` devuelve un `QuantumCircuit` con 8 parámetros.
- `FidelityStatevectorKernel(feature_map=...)` calcula la matriz de entrenamiento y la de prueba contra entrenamiento, sin advertencias de deprecación.
- `SVC(kernel="precomputed", max_iter=..., decision_function_shape="ovr")` entrena con la matriz y expone `n_iter_`.
- `XGBClassifier(device="cpu", tree_method="hist", nthread=1, early_stopping_rounds=...)` expone `best_iteration`.
- statsmodels, scikit-posthocs, matplotlib, PyYAML y pyarrow importan sin errores.

## Cómo cambiar una versión compartida

1. Editar `constraints.txt`.
2. `make lock` (copia los pines a `[tool.uv] constraint-dependencies` de ambos `pyproject.toml` y regenera los dos `uv.lock`).
3. `make test`: `experiment/tests/test_shared_versions.py` falla si `constraints.txt`, los dos `pyproject.toml` y los dos `uv.lock` no coinciden.

## Resto de las dependencias directas

Fijadas con `==` en cada `pyproject.toml`; las transitivas, en `uv.lock`.

- **Experimental:** statsmodels 0.15.0, scikit-posthocs 0.18.0, matplotlib 3.11.2, PyYAML 6.0.3.
- **Servicio:** FastAPI 0.163.0, uvicorn 0.54.0, Pydantic 2.14.3, pydantic-settings 2.16.3, SQLAlchemy 2.1.8, Alembic 1.20.1, psycopg 3.3.9 (binary), argon2-cffi 25.1.0, python-multipart 0.0.33.
- **Desarrollo:** pytest 9.2.0, httpx 0.28.1, ruff 0.17.5.

## Frontend (npm, `frontend/package.json` + `package-lock.json`)

Solo versiones con más de dos semanas de publicadas.

| Paquete | Versión | Nota |
|---|---|---|
| react / react-dom | 19.3.1 | |
| vite | 7.3.7 | Se usa Vite 7 y no 8 (ver abajo) |
| @vitejs/plugin-react | 5.2.0 | Compatible con Vite 7 |
| vitest | 4.0.18 | |
| typescript | 5.9.3 | `openapi-typescript` (incremento 7) exige TypeScript `^5.x`; TS 6/7 quedan descartados |
| jsdom | 30.1.3 | Entorno de Vitest |
| @testing-library/react / dom | 16.3.3 / 10.4.2 | `dom` es una peer dependency obligatoria de `react` |

**Por qué Vite 7:** la combinación Vite 8 + Vitest ≥ 4.1 dispara un error interno de npm 10.9 (`Cannot read properties of null (reading 'edgesOut')`) al resolver las peer dependencies de Vitest. La imagen `node:22` trae la misma versión de npm, así que el error se repetiría en Docker. Vitest 4.0.18 instala bien, pero solo admite Vite ≤ 7, y mezclar dos versiones de Vite rompe los tipos. Vite 7 + Vitest 4.0 es la combinación estable.

## Imágenes base

| Imagen | Uso |
|---|---|
| `python:3.12.16-slim` | backend (api, worker, migrate, tests) y perfil `experiment` |
| `ghcr.io/astral-sh/uv:0.13.8` | binario de uv (misma versión que la local) |
| `node:22.23.0-alpine` | etapa de build del frontend |
| `nginxinc/nginx-unprivileged:1.28.0-alpine` | sirve la SPA y hace de proxy, sin root |
| `postgres:16-alpine` | base de datos (16.16 al 14/11/2026) |
