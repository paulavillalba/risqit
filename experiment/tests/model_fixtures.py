"""SYNTHETIC data and a reduced config for fast model tests. Not real data, no real metrics."""

from __future__ import annotations

import copy
from pathlib import Path

import numpy as np

from risqit_exp.config import config_from_dict, load_config
from risqit_exp.cv import build_folds

ROOT = Path(__file__).resolve().parents[2]


def small_config(pca_components: int = 4, **model_overrides):
    raw = copy.deepcopy(load_config(ROOT / "config" / "experiment.yaml").raw)
    raw["pipeline"]["pca_components"] = pca_components
    raw["models"]["xgb"]["max_rounds"] = 60
    raw["models"]["xgb"]["early_stopping_rounds"] = 5
    raw["models"]["qsvc"]["bandwidth"] = [0.5, 1.0]
    for key, value in model_overrides.items():
        raw["models"][key] |= value
    return config_from_dict(raw, ROOT)


def synthetic_task(n_per_class=30, classes=("Benigno", "Ataque"), n_features=10, seed=0):
    """Gaussian blobs, one per class, plus noise columns. Labels are strings."""
    rng = np.random.default_rng(seed)
    xs, ys = [], []
    for i, c in enumerate(classes):
        center = np.zeros(n_features)
        center[i % n_features] = 3.0
        xs.append(rng.normal(center, 1.0, (n_per_class, n_features)))
        ys += [c] * n_per_class
    x = np.vstack(xs).astype(np.float32)
    y = np.array(ys)
    # stratified fold ids (round-robin within each class)
    folds = np.empty(len(y), dtype=int)
    for c in classes:
        idx = np.flatnonzero(y == c)
        folds[idx] = np.arange(len(idx)) % 5
    return x, y, folds


def synthetic_folds(cfg, **kw):
    x, y, fold_ids = synthetic_task(**kw)
    return build_folds(x, y, fold_ids, cfg), x, y
