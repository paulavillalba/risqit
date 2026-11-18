"""XGBoost (task 2.2): CPU only, single thread, early stopping on the validation fold.

Convergence = best_iteration. The final model is refitted on the whole subsample with the
mean number of rounds of the chosen candidate (best_iteration + 1, averaged over folds).
Labels are encoded with a LabelEncoder that is persisted with the model.
"""

from __future__ import annotations

import itertools
import time

import numpy as np
from sklearn.preprocessing import LabelEncoder
from sklearn.utils.class_weight import compute_sample_weight
from xgboost import XGBClassifier

from risqit_exp.config import Config
from risqit_exp.cv import Fold, select_best
from risqit_exp.models.common import (
    PROBA_LABEL,
    Final,
    Prediction,
    SearchResult,
    class_weight,
    proba_scores,
)

KEY = "xgb"
DISPLAY = "XGBoost"
SCORE_LABEL = PROBA_LABEL


def _booster(params: dict, n_estimators: int, seed: int, n_classes: int, **extra) -> XGBClassifier:
    return XGBClassifier(
        n_estimators=n_estimators,
        max_depth=params["max_depth"],
        learning_rate=params["learning_rate"],
        tree_method="hist",
        device="cpu",
        n_jobs=1,
        random_state=seed,
        eval_metric="logloss" if n_classes == 2 else "mlogloss",
        **extra,
    )


def _weights(cfg: Config, y) -> np.ndarray | None:
    """Balanced sample weights for the imbalance analysis (P27); None in the main grid."""
    weight = class_weight(cfg)
    if weight is None:
        return None
    if weight != "balanced":
        raise ValueError(f"ponderación no soportada: {weight!r}")
    return compute_sample_weight("balanced", y)


def search(folds: list[Fold], classes, cfg: Config) -> SearchResult:
    spec = cfg["models"]["xgb"]
    max_rounds, patience = int(spec["max_rounds"]), int(spec["early_stopping_rounds"])
    candidates = [
        {"max_depth": d, "learning_rate": lr}
        for d, lr in itertools.product(spec["grid"]["max_depth"], spec["grid"]["learning_rate"])
    ]
    enc = LabelEncoder().fit(list(classes))
    preds = {i: [] for i in range(len(candidates))}
    rounds = {i: [] for i in range(len(candidates))}
    t0 = time.perf_counter()
    for i, params in enumerate(candidates):
        for fold in folds:
            model = _booster(
                params, max_rounds, cfg.seed, len(classes), early_stopping_rounds=patience
            )
            w_tr, w_va = _weights(cfg, fold.y_train), _weights(cfg, fold.y_val)
            model.fit(
                fold.z_train,
                enc.transform(fold.y_train),
                sample_weight=w_tr,
                eval_set=[(fold.z_val, enc.transform(fold.y_val))],
                # early stopping on the same weighting as training (P27)
                sample_weight_eval_set=None if w_va is None else [w_va],
                verbose=False,
            )
            # predict() uses the best iteration when early stopping was active.
            preds[i].append(enc.inverse_transform(model.predict(fold.z_val)))
            rounds[i].append(int(model.best_iteration))
    cv_s = time.perf_counter() - t0
    best, table = select_best(candidates, preds, folds, classes)
    best_it = rounds[best]
    fold_info = [{"fold": f.k, "best_iteration": b} for f, b in zip(folds, best_it, strict=True)]
    n_rounds = int(round(np.mean(np.array(best_it) + 1)))
    params = {**candidates[best], "n_estimators": n_rounds}
    convergence = {
        "indicator": "best_iteration",
        "max": max_rounds,
        "mean": float(np.mean(best_it)),
        "std": float(np.std(best_it)),
        "fraction_mean": float(np.mean(np.array(best_it) + 1) / max_rounds),
        "fraction_std": float(np.std(np.array(best_it) + 1) / max_rounds),
        "final_rounds": n_rounds,
    }
    return SearchResult(params, table, preds[best], fold_info, convergence, cv_s)


def fit_final(z: np.ndarray, y: np.ndarray, params: dict, classes, cfg: Config) -> Final:
    enc = LabelEncoder().fit(list(classes))
    model = _booster(params, params["n_estimators"], cfg.seed, len(classes))
    t0 = time.perf_counter()
    model.fit(z, enc.transform(y), sample_weight=_weights(cfg, y), verbose=False)
    return Final({"estimator": model, "label_encoder": enc}, time.perf_counter() - t0)


def predict(payload: dict, z: np.ndarray) -> Prediction:
    model, enc = payload["estimator"], payload["label_encoder"]
    t0 = time.perf_counter()
    proba = model.predict_proba(z)
    y_pred = enc.classes_[proba.argmax(axis=1)]
    elapsed = time.perf_counter() - t0
    score, attack = proba_scores(proba, enc.classes_, y_pred)
    return Prediction(y_pred, score, attack, elapsed)
