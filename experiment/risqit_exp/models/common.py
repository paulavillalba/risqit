"""Types shared by the four models and score helpers.

Every model exposes: KEY, DISPLAY, SCORE_LABEL, search(), fit_final(), predict().
The final model is a plain dict of sklearn/xgboost/numpy objects (no reference to this
package), so the backend can load it without risqit_exp installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from risqit_exp.labels import ATTACK

PROBA_LABEL = "Probabilidad (no calibrada)"


def class_weight(cfg) -> str | None:
    """Class weighting for the complementary imbalance analysis (P27); None in the main grid."""
    return cfg.raw.get("class_weighting")


MARGIN_LABEL = "Margen de decisión"


@dataclass
class SearchResult:
    best_params: dict
    table: list[dict]  # every candidate with its fold scores
    best_fold_preds: list[np.ndarray]  # validation predictions of the chosen candidate
    fold_info: list[dict]  # per-fold details of the chosen candidate
    convergence: dict
    cv_s: float
    kernel_s: float | None = None  # total kernel-matrix time inside the CV (QSVC only)


@dataclass
class Final:
    payload: dict[str, Any]
    train_s: float  # model fit only (the pipeline is timed separately)
    kernel_s: float | None = None
    info: dict = field(default_factory=dict)


@dataclass
class Prediction:
    y_pred: np.ndarray
    score: np.ndarray  # score of the predicted class (shown in the app)
    score_attack: np.ndarray | None  # binary only: higher = more likely "Ataque" (PR curve)
    predict_s: float
    kernel_s: float | None = None


def proba_scores(proba: np.ndarray, model_classes, y_pred) -> tuple[np.ndarray, np.ndarray | None]:
    classes = list(model_classes)
    idx = np.array([classes.index(c) for c in y_pred])
    score = proba[np.arange(len(y_pred)), idx]
    attack = proba[:, classes.index(ATTACK)] if ATTACK in classes and len(classes) == 2 else None
    return score, attack


def margin_scores(
    decision: np.ndarray, model_classes, y_pred
) -> tuple[np.ndarray, np.ndarray | None]:
    """Decision-function value of the predicted class.

    Binary: sklearn returns one column, positive towards classes_[1]; the predicted class's
    margin is its absolute value, and the attack-oriented score flips the sign if needed.
    Multiclass (decision_function_shape="ovr"): the column of the predicted class.
    """
    classes = list(model_classes)
    if decision.ndim == 1:
        attack = decision if classes[1] == ATTACK else -decision
        return np.abs(decision), attack
    idx = np.array([classes.index(c) for c in y_pred])
    return decision[np.arange(len(y_pred)), idx], None
