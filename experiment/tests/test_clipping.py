"""Clipping report per condition and split on a SYNTHETIC subsample (random features)."""

import math
from pathlib import Path

import numpy as np
import pandas as pd

from risqit_exp.clipping import condition_clipping, task_test_frame
from risqit_exp.config import load_config

ROOT = Path(__file__).resolve().parents[2]


def test_one_row_per_validation_fold_plus_test():
    cfg = load_config(ROOT / "config" / "experiment.yaml")
    rng = np.random.default_rng(3)
    feats = [f"f{i}" for i in range(12)]
    sample = pd.DataFrame(rng.lognormal(0, 2, (200, 12)), columns=feats)  # heavy tails
    sample["fold"] = np.arange(200) % 5
    test = pd.DataFrame(rng.lognormal(0, 2, (80, 12)), columns=feats)
    rows = condition_clipping(cfg, sample, test, feats)
    assert [r["particion"] for r in rows] == [f"validacion_pliegue_{k}" for k in range(5)] + [
        "prueba"
    ]
    for r in rows:
        assert 0 <= r["clipped_pct"] <= 100
        assert r["values"] == (40 if r["particion"] != "prueba" else 80) * 8
        assert math.isclose(r["clipped_pct"], 100 * r["clipped"] / r["values"])


def test_task_test_frame_drops_excluded_families():
    test = pd.DataFrame({"family": ["Benigno", "DoS", "Infiltracion", "Heartbleed", "Web"]})
    assert task_test_frame(test)["family"].tolist() == ["Benigno", "DoS", "Web"]
