"""Metrics on SYNTHETIC hand-made predictions with known answers."""

import numpy as np
import pytest

from risqit_exp.metrics import classification_metrics, cv_summary, pr_curve, recall_by_family

CLASSES = ["Benigno", "DoS", "Web"]


def test_known_values():
    y_true = ["Benigno", "Benigno", "DoS", "DoS", "Web", "Web"]
    y_pred = ["Benigno", "DoS", "DoS", "DoS", "Web", "Benigno"]
    m = classification_metrics(y_true, y_pred, CLASSES)
    assert m["accuracy"] == pytest.approx(4 / 6)
    assert m["per_class"]["DoS"] == {"precision": 2 / 3, "recall": 1.0, "f1": 0.8, "support": 2}
    assert m["per_class"]["Web"]["recall"] == 0.5
    assert m["recall_macro"] == pytest.approx((0.5 + 1 + 0.5) / 3)
    assert m["f1_micro"] == pytest.approx(m["accuracy"])  # single-label: micro = accuracy
    assert m["confusion_matrix"]["matrix"] == [[1, 1, 0], [0, 2, 0], [1, 0, 1]]


def test_class_absent_from_predictions_scores_zero_not_error():
    m = classification_metrics(["Benigno", "Web"], ["Benigno", "Benigno"], CLASSES)
    assert m["per_class"]["Web"]["recall"] == 0.0
    assert m["per_class"]["DoS"]["support"] == 0


def test_cv_summary_mean_and_std():
    folds = [
        classification_metrics(["Benigno", "DoS"], ["Benigno", "DoS"], CLASSES),
        classification_metrics(["Benigno", "DoS"], ["DoS", "DoS"], CLASSES),
    ]
    s = cv_summary(folds)
    assert s["accuracy"] == {"mean": 0.75, "std": 0.25}
    assert s["per_class"]["DoS"]["recall"]["mean"] == 1.0


def test_recall_by_family_for_binary():
    fam = np.array(["Benigno", "Benigno", "DoS", "DoS", "Web", "Botnet"])
    pred = np.array(["Benigno", "Ataque", "Ataque", "Benigno", "Ataque", "Benigno"])
    r = recall_by_family(pred, fam)
    assert r["DoS"] == {"n": 2, "recall": 0.5}
    assert r["Web"]["recall"] == 1.0 and r["Botnet"]["recall"] == 0.0
    assert r["Benigno"] == {"n": 2, "specificity": 0.5}
    assert "PortScan" not in r  # absent families are not invented


def test_pr_curve_uses_attack_as_positive_and_only_ordering():
    y = ["Benigno", "Ataque", "Ataque", "Benigno"]
    perfect = pr_curve(y, np.array([0.1, 0.9, 0.8, 0.2]))
    rescaled = pr_curve(y, np.array([-5.0, 40.0, 30.0, -1.0]))  # margins: same order
    assert perfect["average_precision"] == rescaled["average_precision"] == 1.0
    assert pr_curve(y, np.array([0.9, 0.1, 0.2, 0.8]))["average_precision"] < 1.0


def test_pr_curve_is_downsampled():
    rng = np.random.default_rng(0)
    y = np.where(rng.random(5000) < 0.3, "Ataque", "Benigno")
    c = pr_curve(y, rng.random(5000), max_points=50)
    assert c["points"] <= 50 and len(c["precision"]) == len(c["recall"]) == c["points"]
