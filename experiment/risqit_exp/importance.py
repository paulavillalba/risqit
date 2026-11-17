"""Permutation importance on the original features through the full pipeline (task 2.7).

Each raw column is permuted and the whole chain (float64 -> scaler -> PCA -> MinMax -> model)
is re-evaluated, with scoring="f1_macro", n_repeats=5 and seed 42, on a stratified sample of
the common test set. RF and XGBoost only.
"""

from __future__ import annotations

import time

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.inspection import permutation_importance
from sklearn.model_selection import train_test_split

from risqit_exp.config import Config


class _FittedChain(ClassifierMixin, BaseEstimator):
    """Transient wrapper (never serialized): raw features -> fitted pipeline -> model."""

    def __init__(self, pipeline=None, model=None, payload=None):
        self.pipeline = pipeline
        self.model = model
        self.payload = payload

    def fit(self, x, y):  # already fitted; permutation_importance only predicts
        return self

    def predict(self, x):
        return self.model.predict(self.payload, self.pipeline.transform(x)).y_pred

    def __sklearn_is_fitted__(self):
        return True


def stratified_sample(x, y, size: int, seed: int):
    if len(y) <= size:
        return x, y
    xs, _, ys, _ = train_test_split(x, y, train_size=size, stratify=y, random_state=seed)
    return xs, ys


def permutation_importances(
    pipeline, model, payload, x_test, y_test, features: list[str], cfg: Config
) -> dict:
    spec = cfg["permutation_importance"]
    xs, ys = stratified_sample(x_test, y_test, int(spec["sample_size"]), cfg.seed)
    chain = _FittedChain(pipeline, model, payload)
    chain.classes_ = np.unique(ys)  # the f1 scorer reads it; predictions use the real model
    t0 = time.perf_counter()
    result = permutation_importance(
        chain,
        xs,
        ys,
        scoring=spec["scoring"],
        n_repeats=int(spec["n_repeats"]),
        random_state=cfg.seed,
        n_jobs=1,
    )
    elapsed = time.perf_counter() - t0
    order = np.argsort(-result.importances_mean)
    return {
        "method": "permutación sobre atributos originales a través del pipeline completo",
        "scoring": spec["scoring"],
        "n_repeats": int(spec["n_repeats"]),
        "sample_size": int(len(ys)),
        "seconds": elapsed,
        "features": [
            {
                "name": features[i],
                "mean": float(result.importances_mean[i]),
                "std": float(result.importances_std[i]),
            }
            for i in order
        ],
    }
