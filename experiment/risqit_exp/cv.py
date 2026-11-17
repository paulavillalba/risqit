"""Cross-validation folds with the common pipeline fitted once per fold.

All models of a condition share these fitted pipelines, so they see exactly the same
transformed features (this is what makes the pipeline "common").
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
from sklearn.metrics import f1_score
from sklearn.pipeline import Pipeline

from risqit_exp.config import Config
from risqit_exp.pipeline import clipping_stats, pipeline_from_config


@dataclass
class Fold:
    k: int
    pipeline: Pipeline
    z_train: np.ndarray
    y_train: np.ndarray
    z_val: np.ndarray
    y_val: np.ndarray
    clipping: dict
    pipeline_s: float


def build_folds(x: np.ndarray, y: np.ndarray, fold_ids: np.ndarray, cfg: Config) -> list[Fold]:
    folds = []
    for k in sorted(np.unique(fold_ids)):
        tr, va = fold_ids != k, fold_ids == k
        t0 = time.perf_counter()
        pipe = pipeline_from_config(cfg)
        z_train = pipe.fit_transform(x[tr])
        z_val = pipe.transform(x[va])
        elapsed = time.perf_counter() - t0
        folds.append(
            Fold(int(k), pipe, z_train, y[tr], z_val, y[va], clipping_stats(pipe, x[va]), elapsed)
        )
    return folds


def macro_f1(y_true, y_pred, classes) -> float:
    return float(f1_score(y_true, y_pred, labels=list(classes), average="macro", zero_division=0))


def select_best(candidates: list[dict], fold_preds: dict[int, list[np.ndarray]], folds, classes):
    """Highest mean validation macro F1; ties -> first candidate in grid order (P21).

    Returns (best_index, per-candidate table with fold scores).
    """
    table = []
    for i, params in enumerate(candidates):
        scores = [macro_f1(f.y_val, p, classes) for f, p in zip(folds, fold_preds[i], strict=True)]
        table.append(
            {"params": params, "f1_macro_folds": scores, "f1_macro_mean": float(np.mean(scores))}
        )
    best = max(range(len(table)), key=lambda i: (table[i]["f1_macro_mean"], -i))
    return best, table
