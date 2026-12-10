"""Training and classifying with user datasets, using the EXPERIMENT's own code (risqit_exp).

Same pipeline (float64 → StandardScaler → PCA → MinMaxScaler(0, π) with clipping), same
stratified 5-fold CV (seed 42), same grids and selection rule (mean validation macro F1; ties →
first in grid order), same `search`/`fit_final` of RF, XGBoost, QSVC and the classical SVM
control, on the same rows. Only two things are derived, as in the imbalance analysis (P27):
PCA components = qubits = min(8, attributes) with a minimum of 2, and the QSVC bandwidths that
the main grid only reused from stored scores are dropped (there are no stored scores here).

These functions run in a child process of the trainer service; they never touch the database.
"""

import copy
import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from app.lab.analysis import LABEL, ROW

MODEL_ORDER = ("rf", "xgb", "qsvc", "svm")
CLASSICAL = ("rf", "xgb", "svm")
LAB_FORMAT = "risqit-lab/1"


def components_for(n_attributes: int) -> int:
    return max(2, min(8, n_attributes))


def lab_config(path: str, n_components: int):
    from risqit_exp.config import config_from_dict, load_config

    cfg = load_config(path)
    raw = copy.deepcopy(cfg.raw)
    raw["pipeline"]["pca_components"] = int(n_components)
    raw.pop("class_weighting", None)
    qsvc = raw["models"]["qsvc"]
    reuse = qsvc.get("reuse_cv") or {}
    if reuse.get("enabled"):
        dropped = {float(b) for b in reuse["bandwidth"]}
        qsvc["bandwidth"] = [b for b in qsvc["bandwidth"] if float(b) not in dropped]
        qsvc["reuse_cv"] = {**reuse, "enabled": False}
    return config_from_dict(raw, cfg.root)


def jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    return obj


def fold_ids(y: np.ndarray, n_splits: int, seed: int) -> np.ndarray:
    """Exactly as risqit_exp.splits.make_condition_split assigns folds."""
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    folds = np.full(len(y), -1, dtype=np.int8)
    for k, (_, val_idx) in enumerate(skf.split(np.zeros(len(y)), y)):
        folds[val_idx] = k
    return folds


def train(
    frame: pd.DataFrame,
    features: list[str],
    config_path: str,
    keys: tuple[str, ...] = MODEL_ORDER,
) -> list[tuple[str, dict, dict]]:
    """Returns [(model type, joblib-ready model dict, manifest)] for `keys` (default: the 4
    models; the retraining of contract 5.0.0, phase 2 asks for rf, xgb and optionally qsvc)."""
    from risqit_exp.cv import build_folds
    from risqit_exp.metrics import classification_metrics, cv_summary
    from risqit_exp.models import CONTROLS, MODELS
    from risqit_exp.pipeline import pipeline_from_config

    n_components = components_for(len(features))
    cfg = lab_config(config_path, n_components)
    x = frame[features].to_numpy(dtype=np.float64)
    y = frame[LABEL].astype(str).to_numpy()
    classes = tuple(sorted(np.unique(y)))
    task = "binary" if len(classes) == 2 else "multiclass"
    folds = build_folds(x, y, fold_ids(y, int(cfg["cv"]["n_splits"]), cfg.seed), cfg)
    pipe = pipeline_from_config(cfg)
    z = pipe.fit_transform(x)
    out = []
    for key in (k for k in MODEL_ORDER if k in keys):
        model = MODELS[key]
        search = model.search(folds, classes, cfg)
        final = model.fit_final(z, y, search.best_params, classes, cfg)
        fold_metrics = [
            classification_metrics(f.y_val, p, classes)
            for f, p in zip(folds, search.best_fold_preds, strict=True)
        ]
        flags = {
            "flag_no_convergio": bool(search.convergence.get("flag_no_convergio", False))
            or bool(final.info.get("no_convergio", False))
        }
        if key == "qsvc":
            flags["flag_kernel_concentrado"] = bool(final.info["flag_kernel_concentrado"])
        manifest = {
            "format": LAB_FORMAT,
            "origen": "usuario",
            "algorithm": key,
            "display_name": model.DISPLAY,
            "role": "control" if key in CONTROLS else "compared",
            "score_label": model.SCORE_LABEL,
            "task": task,
            "classes": list(classes),
            "data": {
                "features": features,
                "n_features": len(features),
                "rows": len(y),
                "class_counts": {c: int((y == c).sum()) for c in classes},
            },
            "pipeline": {"pca_components": n_components, "qubits": n_components},
            "seeds": {"base": cfg.seed, "folds": cfg.seed, "models": cfg.seed},
            "grid": jsonable(cfg["models"][key] if key != "svm" else cfg["models"]["svm"]),
            "hyperparameters": search.best_params,
            "cv": {
                "selection": "F1 macro medio de validación; empate → primero de la grilla (P21)",
                "candidates": search.table,
                "folds": [
                    {"fold": f.k, "metrics": m} for f, m in zip(folds, fold_metrics, strict=True)
                ],
                "summary": cv_summary(fold_metrics),
            },
            "timing": {
                "cv_search_s": search.cv_s,
                "cv_kernel_s": search.kernel_s,
                "train_s": final.train_s,
                "train_kernel_s": final.kernel_s,
            },
            "convergence": search.convergence,
            "final_fit": {k: v for k, v in final.info.items() if k != "circuit"},
            "flags": flags,
        }
        if key == "qsvc":
            manifest["circuit"] = final.info["circuit"]
        model_obj = {
            "format": "risqit-model/1",
            "algorithm": key,
            "task": task,
            "classes": list(classes),
            "features": list(features),
            "pipeline": pipe,
            "model": final.payload,
        }
        out.append((key, model_obj, jsonable(manifest)))
    return out


def classify(frame: pd.DataFrame, models: dict[str, dict]) -> pd.DataFrame:
    """Predict every row with the 4 models; per-model time per flow in a constant column."""
    from app.registry.inference import QuantumKernelCache, predict

    features = models["rf"]["features"]
    missing = [f for f in features if f not in frame.columns]
    if missing:
        raise ValueError(f"faltan atributos del modelo: {', '.join(missing[:10])}")
    x = frame[features].to_numpy(dtype=np.float64)
    keep = [c for c in frame.columns if c == ROW or c == LABEL or c.startswith("__seud__")]
    result = frame[keep].copy()
    for key in MODEL_ORDER:
        obj = models[key]
        t0 = time.perf_counter()
        cache = QuantumKernelCache(obj["model"]) if key == "qsvc" else None
        out = predict(obj, x, kernel_cache=cache)
        elapsed_ms = (time.perf_counter() - t0) * 1000 / max(len(x), 1)
        result[f"pred_{key}"] = out.predicted
        result[f"score_{key}"] = out.score
        result[f"tiempo_ms_{key}"] = elapsed_ms
    return result
