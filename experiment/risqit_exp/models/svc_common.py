"""SVC fitting shared by the QSVC and the classical SVM control.

Never uses probability=True (Platt): scores come from decision_function.
"""

from __future__ import annotations

import time
import warnings

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.svm import SVC

from risqit_exp.models.common import Prediction, margin_scores


def fit_svc(x, y, max_iter: int, **params) -> tuple[SVC, dict]:
    svc = SVC(max_iter=max_iter, decision_function_shape="ovr", **params)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        t0 = time.perf_counter()
        svc.fit(x, y)
        elapsed = time.perf_counter() - t0
    n_iter = np.atleast_1d(svc.n_iter_).astype(int)
    hit_cap = bool(n_iter.max() >= max_iter) or any(
        issubclass(w.category, ConvergenceWarning) for w in caught
    )
    return svc, {
        "fit_s": elapsed,
        "n_iter": n_iter.tolist(),  # one per one-vs-one pair in multiclass
        "n_iter_max": int(n_iter.max()),
        "no_convergio": hit_cap,
    }


def svc_convergence(infos: list[dict], max_iter: int) -> dict:
    iters = np.array([i["n_iter_max"] for i in infos], dtype=float)
    return {
        "indicator": "n_iter_ (máximo entre los pares uno contra uno)",
        "max": max_iter,
        "mean": float(iters.mean()),
        "std": float(iters.std()),
        "fraction_mean": float(iters.mean() / max_iter),
        "fraction_std": float(iters.std() / max_iter),
        "flag_no_convergio": bool(any(i["no_convergio"] for i in infos)),
    }


def svc_predict(svc: SVC, x, kernel_s: float | None = None) -> Prediction:
    t0 = time.perf_counter()
    decision = svc.decision_function(x)
    y_pred = svc.predict(x)
    elapsed = time.perf_counter() - t0
    score, attack = margin_scores(decision, svc.classes_, y_pred)
    return Prediction(y_pred, score, attack, elapsed, kernel_s)
