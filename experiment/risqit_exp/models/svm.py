"""Classical SVM control (task 2.3b, P19): SVC(kernel="rbf") on the same pipeline output,
same folds, same C grid and max_iter as the QSVC. It separates "kernel method vs trees"
from "quantum vs classical"; it is a control, not a fourth paradigm.
"""

from __future__ import annotations

import itertools
import time

import numpy as np

from risqit_exp.config import Config
from risqit_exp.cv import Fold, select_best
from risqit_exp.models.common import MARGIN_LABEL, Final, Prediction, SearchResult, class_weight
from risqit_exp.models.svc_common import fit_svc, svc_convergence, svc_predict

KEY = "svm"
DISPLAY = "SVM clásico (control)"
SCORE_LABEL = MARGIN_LABEL


def _gamma(value):
    return value if isinstance(value, str) else float(value)


def search(folds: list[Fold], classes, cfg: Config) -> SearchResult:
    qsvc = cfg["models"]["qsvc"]  # same C grid and iteration cap as the QSVC, by construction
    max_iter = int(qsvc["max_iter"])
    candidates = [
        {"C": float(c), "gamma": _gamma(g)}
        for c, g in itertools.product(qsvc["C"], cfg["models"]["svm"]["gamma"])
    ]
    preds = {i: [] for i in range(len(candidates))}
    infos = {i: [] for i in range(len(candidates))}
    t0 = time.perf_counter()
    for i, params in enumerate(candidates):
        for fold in folds:
            svc, info = fit_svc(
                fold.z_train,
                fold.y_train,
                max_iter,
                kernel="rbf",
                class_weight=class_weight(cfg),
                **params,
            )
            preds[i].append(svc.predict(fold.z_val))
            infos[i].append({"fold": fold.k, **info})
    cv_s = time.perf_counter() - t0
    best, table = select_best(candidates, preds, folds, classes)
    convergence = svc_convergence(infos[best], max_iter)
    return SearchResult(candidates[best], table, preds[best], infos[best], convergence, cv_s)


def fit_final(z: np.ndarray, y: np.ndarray, params: dict, classes, cfg: Config) -> Final:
    max_iter = int(cfg["models"]["qsvc"]["max_iter"])
    svc, info = fit_svc(z, y, max_iter, kernel="rbf", class_weight=class_weight(cfg), **params)
    return Final({"estimator": svc}, info["fit_s"], None, info)


def predict(payload: dict, z: np.ndarray) -> Prediction:
    return svc_predict(payload["estimator"], z)
