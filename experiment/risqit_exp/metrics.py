"""Metrics (task 2.4): same definitions for CV folds, the test set and the baselines."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    precision_recall_fscore_support,
)

from risqit_exp.labels import ATTACK, BENIGN, MULTICLASS_FAMILIES

SCALARS = (
    "accuracy",
    "precision_macro",
    "recall_macro",
    "f1_macro",
    "precision_micro",
    "recall_micro",
    "f1_micro",
)


def classification_metrics(y_true, y_pred, classes) -> dict:
    classes = list(classes)
    out = {"accuracy": float(accuracy_score(y_true, y_pred)), "n": int(len(y_true))}
    for avg in ("macro", "micro"):
        p, r, f, _ = precision_recall_fscore_support(
            y_true, y_pred, labels=classes, average=avg, zero_division=0
        )
        out |= {f"precision_{avg}": float(p), f"recall_{avg}": float(r), f"f1_{avg}": float(f)}
    p, r, f, s = precision_recall_fscore_support(
        y_true, y_pred, labels=classes, average=None, zero_division=0
    )
    out["per_class"] = {
        c: {
            "precision": float(p[i]),
            "recall": float(r[i]),
            "f1": float(f[i]),
            "support": int(s[i]),
        }
        for i, c in enumerate(classes)
    }
    out["confusion_matrix"] = {
        "labels": classes,  # rows = true class, columns = predicted class
        "matrix": confusion_matrix(y_true, y_pred, labels=classes).tolist(),
    }
    return out


def cv_summary(fold_metrics: list[dict]) -> dict:
    """Mean ± standard deviation across folds (population std, ddof=0)."""
    out = {}
    for key in SCALARS:
        vals = np.array([m[key] for m in fold_metrics])
        out[key] = {"mean": float(vals.mean()), "std": float(vals.std())}
    classes = fold_metrics[0]["per_class"]
    out["per_class"] = {
        c: {
            stat: {
                "mean": float(np.mean([m["per_class"][c][stat] for m in fold_metrics])),
                "std": float(np.std([m["per_class"][c][stat] for m in fold_metrics])),
            }
            for stat in ("precision", "recall", "f1")
        }
        for c in classes
    }
    return out


def recall_by_family(y_pred, families) -> dict:
    """Binary task: share of each attack family's test flows predicted as "Ataque" (P18).

    Benign is reported as its specificity (share predicted "Benigno") for completeness.
    """
    y_pred, families = np.asarray(y_pred), np.asarray(families)
    out = {}
    for fam in (BENIGN, *MULTICLASS_FAMILIES):
        mask = families == fam
        if not mask.any():
            continue
        target = BENIGN if fam == BENIGN else ATTACK
        out[fam] = {
            "n": int(mask.sum()),
            "recall" if fam != BENIGN else "specificity": float(np.mean(y_pred[mask] == target)),
        }
    return out


def pr_curve(y_true, score_attack, max_points: int = 200) -> dict:
    """Binary PR curve with "Ataque" as positive class, built from the model's own scores
    (probability or decision margin: only the ordering matters). Down-sampled for storage."""
    y = (np.asarray(y_true) == ATTACK).astype(int)
    precision, recall, thresholds = precision_recall_curve(y, score_attack)
    idx = np.unique(np.linspace(0, len(precision) - 1, min(max_points, len(precision))).astype(int))
    return {
        "positive_class": ATTACK,
        "average_precision": float(average_precision_score(y, score_attack)),
        "precision": precision[idx].tolist(),
        "recall": recall[idx].tolist(),
        "points": int(len(idx)),
    }
