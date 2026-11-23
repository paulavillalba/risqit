"""Estimated training time of a lab dataset, from the experiment's REAL measurements.

Source: results/resumen_grilla_tiempos.csv (mean over the 5 repetitions of CV search + final
fit, per model and size, condition with 50 % attacks). The estimate interpolates linearly in
log-log between the measured sizes. The experiment used 8 qubits; with fewer attributes the
QSVC is faster, so the figure is an upper bound. It is labeled "estimación" in the UI.
"""

import csv
import math
from functools import lru_cache
from pathlib import Path

DISPLAY_TO_TYPE = {
    "Random Forest": "rf",
    "XGBoost": "xgb",
    "QSVC (simulado)": "qsvc",
    "SVM clásico (control)": "svm",
}
NOTE = (
    "Estimación a partir de los tiempos reales del experimento (media de 5 repeticiones, "
    "8 qubits, 1 hilo por modelo); con menos atributos el QSVC tarda menos, así que es una "
    "cota superior. Los entrenamientos se hacen de a uno."
)


@lru_cache
def _measurements(path: str) -> dict[tuple[str, str], list[tuple[int, float]]]:
    points: dict[tuple[str, str], list[tuple[int, float]]] = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            model = DISPLAY_TO_TYPE.get(row["modelo"])
            if model is None or abs(float(row["proporcion_ataque"]) - 0.5) > 1e-9:
                continue
            seconds = float(row["busqueda_cv_s_mean"]) + float(row["entrenamiento_final_s_mean"])
            points.setdefault((row["tarea"], model), []).append((int(row["n"]), seconds))
    return {k: sorted(v) for k, v in points.items()}


def _interpolate(points: list[tuple[int, float]], n: int) -> float:
    if n <= points[0][0]:
        (n0, t0), (n1, t1) = points[0], points[1]
    elif n >= points[-1][0]:
        (n0, t0), (n1, t1) = points[-2], points[-1]
    else:
        i = next(i for i, (size, _) in enumerate(points) if size >= n)
        (n0, t0), (n1, t1) = points[i - 1], points[i]
    slope = (math.log(t1) - math.log(t0)) / (math.log(n1) - math.log(n0))
    return math.exp(math.log(t0) + slope * (math.log(n) - math.log(n0)))


def training_seconds(results_dir: Path, task: str, rows: int) -> dict[str, float] | None:
    path = results_dir / "resumen_grilla_tiempos.csv"
    if not path.is_file() or rows < 2:
        return None
    exp_task = "binary" if task == "binaria" else "multiclass"
    data = _measurements(str(path))
    out = {}
    for model in ("rf", "xgb", "qsvc", "svm"):
        points = data.get((exp_task, model))
        if not points or len(points) < 2:
            return None
        out[model] = round(_interpolate(points, rows), 1)
    return out
