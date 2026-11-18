"""Reference run (task 2.9): RF and XGBoost on the FULL training pool with ALL features.

Reported separately and NOT part of the comparison (no PCA, no subsampling, no CV
selection, multithreaded). It answers "what do the classical models reach with all the
data and all the attributes?", as a ceiling for the subsampled protocol.

Hyperparameters are fixed in config `reference:` (no grid search on 2.2 M rows). XGBoost
uses early stopping on a stratified validation split of the pool (never the test set).
Excluded families (Infiltration, Heartbleed) have no task label and are left out.

A subset of (task, model) pairs can be rerun; the other rows of the CSV are kept.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier

from risqit_exp.config import Config
from risqit_exp.data import feature_names, load_test
from risqit_exp.metrics import classification_metrics, recall_by_family
from risqit_exp.splits import task_classes, task_label

TASKS = ("binary", "multiclass")
MODELS = ("rf", "xgb")
DISPLAY = {"rf": "Random Forest", "xgb": "XGBoost"}
CSV_NAME = "referencia_pool_completo.csv"


def _pool(cfg: Config, features: list[str]) -> pd.DataFrame:
    pool = pd.read_parquet(
        cfg.path("processed_dir") / "pool.parquet",
        columns=["family", "label_multiclass", *features],
    )
    return pool[pool["label_multiclass"].notna()].reset_index(drop=True)


def _evaluate(task: str, y_test, y_pred, family_test, classes) -> dict:
    out = {"metrics": classification_metrics(y_test, y_pred, classes)}
    if task == "binary":
        out["recall_by_family"] = recall_by_family(y_pred, family_test)
    return out


def _fit_rf(cfg, spec, x, y, x_test):
    rf_spec = spec["rf"]
    rf = RandomForestClassifier(
        n_estimators=int(rf_spec["n_estimators"]),
        max_depth=rf_spec["max_depth"],
        min_samples_leaf=int(rf_spec["min_samples_leaf"]),
        n_jobs=int(spec["n_jobs"]),
        random_state=cfg.seed,
    )
    t0 = time.perf_counter()
    rf.fit(x, y)
    train_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    pred = rf.predict(x_test)
    return dict(rf_spec), train_s, time.perf_counter() - t0, pred


def _fit_xgb(cfg, spec, x, y, x_test, classes):
    xgb_spec = spec["xgb"]
    enc = LabelEncoder().fit(list(classes))
    x_tr, x_va, y_tr, y_va = train_test_split(
        x,
        y,
        test_size=float(xgb_spec["validation_fraction"]),
        stratify=y,
        random_state=cfg.seed,
    )
    xgb = XGBClassifier(
        n_estimators=int(xgb_spec["max_rounds"]),
        max_depth=int(xgb_spec["max_depth"]),
        learning_rate=float(xgb_spec["learning_rate"]),
        early_stopping_rounds=int(xgb_spec["early_stopping_rounds"]),
        tree_method="hist",
        device="cpu",
        n_jobs=int(spec["n_jobs"]),
        random_state=cfg.seed,
        eval_metric="logloss" if len(classes) == 2 else "mlogloss",
    )
    t0 = time.perf_counter()
    xgb.fit(x_tr, enc.transform(y_tr), eval_set=[(x_va, enc.transform(y_va))], verbose=False)
    train_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    pred = enc.inverse_transform(xgb.predict(x_test))
    best = int(xgb.best_iteration)
    params = {
        **xgb_spec,
        "best_iteration": best,
        # Early stopping fired only if the best round left room for the patience window.
        "early_stopping_fired": best + int(xgb_spec["early_stopping_rounds"])
        < int(xgb_spec["max_rounds"]),
    }
    return params, train_s, time.perf_counter() - t0, pred


def run_reference(cfg: Config, tasks=TASKS, models=MODELS) -> pd.DataFrame:
    """Train the requested (task, model) pairs; rows for other pairs in the CSV are kept."""
    spec = cfg["reference"]
    feats = feature_names(cfg)
    pool = _pool(cfg, feats)
    test = load_test(cfg, feats)
    x, x_test = pool[feats].to_numpy(np.float32), test[feats].to_numpy(np.float32)
    out_dir = Path(cfg.path("runs_dir")) / "reference"
    new_rows = []
    for task in tasks:
        classes = task_classes(task)
        y = task_label(task, pool["family"]).to_numpy(str)
        y_test = task_label(task, test["family"]).to_numpy(str)
        fam_test = test["family"].to_numpy(str)
        for key in models:
            if key == "rf":
                params, train_s, pred_s, pred = _fit_rf(cfg, spec, x, y, x_test)
            else:
                params, train_s, pred_s, pred = _fit_xgb(cfg, spec, x, y, x_test, classes)
            result = _evaluate(task, y_test, pred, fam_test, classes)
            record = {
                "kind": "referencia_pool_completo",
                "note": "Fuera de la comparación: pool completo, todos los atributos, sin PCA, "
                "hiperparámetros fijos, multihilo.",
                "algorithm": key,
                "task": task,
                "n_train": int(len(pool)),
                "n_features": len(feats),
                "hyperparameters": params,
                "n_jobs": int(spec["n_jobs"]),
                "timing": {"train_s": train_s, "predict_test_s": pred_s},
                "test": result,
            }
            path = out_dir / task / key / "result.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(record, indent=2, ensure_ascii=False, default=float)
            path.write_text(text + "\n")
            m = result["metrics"]
            new_rows.append(
                {
                    "modelo": DISPLAY[key],
                    "tarea": task,
                    "n_entrenamiento": len(pool),
                    "atributos": len(feats),
                    "f1_macro_prueba": m["f1_macro"],
                    "accuracy_prueba": m["accuracy"],
                    "entrenamiento_s": train_s,
                    "n_jobs": int(spec["n_jobs"]),
                }
            )
    return _merge_csv(cfg.path("results_dir") / CSV_NAME, pd.DataFrame(new_rows))


def _merge_csv(path: Path, new: pd.DataFrame) -> pd.DataFrame:
    """Replace the (modelo, tarea) rows just run; keep the rest; stable task/model order."""
    if path.exists():
        old = pd.read_csv(path)
        keys = set(zip(new["modelo"], new["tarea"], strict=True))
        keep = [(m, t) not in keys for m, t in zip(old["modelo"], old["tarea"], strict=True)]
        new = pd.concat([old[keep], new], ignore_index=True)
    task_rank = {t: i for i, t in enumerate(TASKS)}
    model_rank = {DISPLAY[k]: i for i, k in enumerate(MODELS)}
    new = new.assign(_t=new["tarea"].map(task_rank), _m=new["modelo"].map(model_rank))
    new = new.sort_values(["_t", "_m"]).drop(columns=["_t", "_m"]).reset_index(drop=True)
    new.to_csv(path, index=False)
    return new
