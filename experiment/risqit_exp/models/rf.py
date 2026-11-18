"""Random Forest (task 2.1).

Grid search and the convergence curve share one pass per (max_depth, min_samples_leaf):
trees are added 25 at a time with warm_start, and the forest at 100 and 200 trees is
identical to one fitted directly with that many trees (sklearn advances the RNG on
warm start), so the n_estimators candidates are read off the same curve.
"""

from __future__ import annotations

import itertools
import time

import numpy as np
from sklearn.ensemble import RandomForestClassifier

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

KEY = "rf"
DISPLAY = "Random Forest"
SCORE_LABEL = PROBA_LABEL


def convergence_trees(curve: list[tuple[int, float]], tolerance: float) -> int:
    """Smallest t such that |err(t') - err(final)| <= tolerance for every t' >= t (P7)."""
    final = curve[-1][1]
    t_conv = curve[-1][0]
    for t, err in reversed(curve):
        if abs(err - final) > tolerance:
            break
        t_conv = t
    return t_conv


def _forest(params: dict, seed: int, weight: str | None = None, **extra) -> RandomForestClassifier:
    return RandomForestClassifier(
        max_depth=params["max_depth"],
        min_samples_leaf=params["min_samples_leaf"],
        class_weight=weight,
        n_jobs=1,
        random_state=seed,
        **extra,
    )


def search(folds: list[Fold], classes, cfg: Config) -> SearchResult:
    spec = cfg["models"]["rf"]
    grid, step, tol = (
        spec["grid"],
        int(spec["convergence"]["step"]),
        spec["convergence"]["tolerance"],
    )
    n_options = sorted(grid["n_estimators"])
    t_max = max(max(n_options), 200)  # P7: at least 200 trees to have a curve
    shapes = list(itertools.product(grid["max_depth"], grid["min_samples_leaf"]))
    candidates = [
        {"n_estimators": n, "max_depth": d, "min_samples_leaf": m}
        for d, m in shapes
        for n in n_options
    ]
    preds = {i: [] for i in range(len(candidates))}
    curves: dict[tuple, list[list[tuple[int, float]]]] = {}
    t0 = time.perf_counter()
    for d, m in shapes:
        curves[(d, m)] = []
        for fold in folds:
            rf = _forest(
                {"max_depth": d, "min_samples_leaf": m},
                cfg.seed,
                class_weight(cfg),
                warm_start=True,
            )
            curve = []
            for t in range(step, t_max + 1, step):
                rf.set_params(n_estimators=t)
                rf.fit(fold.z_train, fold.y_train)
                y_hat = rf.predict(fold.z_val)
                curve.append((t, float(np.mean(y_hat != fold.y_val))))
                if t in n_options:
                    i = candidates.index({"n_estimators": t, "max_depth": d, "min_samples_leaf": m})
                    preds[i].append(y_hat)
            curves[(d, m)].append(curve)
    cv_s = time.perf_counter() - t0
    best, table = select_best(candidates, preds, folds, classes)
    params = candidates[best]
    best_curves = curves[(params["max_depth"], params["min_samples_leaf"])]
    conv = [convergence_trees(c, tol) for c in best_curves]
    fold_info = [
        {"fold": f.k, "error_curve": c, "convergence_trees": t}
        for f, c, t in zip(folds, best_curves, conv, strict=True)
    ]
    convergence = {
        "indicator": "convergence_trees",
        "criterion": f"menor t tal que |err(t') - err({t_max})| <= {tol} para todo t' >= t",
        "error": "1 - accuracy de validación",
        "max": t_max,
        "mean": float(np.mean(conv)),
        "std": float(np.std(conv)),
        "fraction_mean": float(np.mean(conv) / t_max),
        "fraction_std": float(np.std(conv) / t_max),
    }
    return SearchResult(params, table, preds[best], fold_info, convergence, cv_s)


def fit_final(z: np.ndarray, y: np.ndarray, params: dict, classes, cfg: Config) -> Final:
    rf = _forest(params, cfg.seed, class_weight(cfg), n_estimators=params["n_estimators"])
    t0 = time.perf_counter()
    rf.fit(z, y)
    return Final({"estimator": rf}, time.perf_counter() - t0)


def predict(payload: dict, z: np.ndarray) -> Prediction:
    rf = payload["estimator"]
    t0 = time.perf_counter()
    proba = rf.predict_proba(z)
    y_pred = rf.classes_[proba.argmax(axis=1)]
    elapsed = time.perf_counter() - t0
    score, attack = proba_scores(proba, rf.classes_, y_pred)
    return Prediction(y_pred, score, attack, elapsed)
