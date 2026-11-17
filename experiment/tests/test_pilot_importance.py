"""Pilot estimation helpers and permutation importance (SYNTHETIC data, timings only)."""

from pathlib import Path

import numpy as np
import pandas as pd

from risqit_exp.config import load_config
from risqit_exp.importance import permutation_importances
from risqit_exp.models import rf
from risqit_exp.pilot import _interp, estimate, lpt_makespan
from tests.model_fixtures import small_config, synthetic_folds

ROOT = Path(__file__).resolve().parents[2]


def test_lpt_makespan():
    assert lpt_makespan([4, 3, 3, 2], 2) == 6
    assert lpt_makespan([10, 1, 1], 4) == 10


def test_interp_is_exact_at_measured_sizes():
    ns, secs = np.array([250, 500, 1000]), np.array([1.0, 4.0, 16.0])
    assert np.isclose(_interp(ns, secs, 500), 4.0)
    assert np.isclose(_interp(ns, secs, 707), 8.0, rtol=0.01)  # log-log midpoint


def test_estimate_sums_conditions():
    cfg = load_config(ROOT / "config" / "experiment.yaml")
    rows = [
        {"task": t, "n": n, "model": "m", "phase": "cv_search", "seconds": 1.0}
        for t in ("binary", "multiclass")
        for n in (250, 500, 1000, 2000, 4000)
    ]
    est = {
        e["scenario"][:1] + str(e["repetitions"]): e for e in estimate(cfg, pd.DataFrame(rows), 4)
    }
    assert est["A1"]["conditions"] == 23 and np.isclose(est["A1"]["serial_hours"], 23 / 3600)
    assert est["B1"]["conditions"] == 28 and est["B5"]["units"] == 140
    assert np.isclose(est["B5"]["serial_hours"], 5 * est["B1"]["serial_hours"])


def test_permutation_importance_reports_every_raw_feature():
    cfg = small_config()
    cfg.raw["permutation_importance"]["sample_size"] = 40
    folds, x, y = synthetic_folds(cfg)
    pipe = folds[0].pipeline
    z = pipe.fit_transform(x)
    final = rf.fit_final(
        z, y, {"n_estimators": 25, "max_depth": None, "min_samples_leaf": 1}, None, cfg
    )
    feats = [f"f{i}" for i in range(x.shape[1])]
    imp = permutation_importances(pipe, rf, final.payload, x, y, feats, cfg)
    assert {f["name"] for f in imp["features"]} == set(feats)
    assert imp["sample_size"] == 40 and imp["n_repeats"] == 5
    means = [f["mean"] for f in imp["features"]]
    assert means == sorted(means, reverse=True)
    assert all(f["std"] >= 0 for f in imp["features"])


def test_vectorized_measurement_matches_qiskit_kernel():
    # The measurement-only variant must give the same matrix as FidelityStatevectorKernel.
    from risqit_exp.models import qsvc
    from risqit_exp.pilot import vectorized_fidelity

    cfg = small_config(pca_components=3)
    rng = np.random.default_rng(0)
    x, y = rng.uniform(0, np.pi, (12, 3)), rng.uniform(0, np.pi, (5, 3))
    kernel, circuit = qsvc.make_kernel(qsvc.feature_map_config(3, cfg))
    k_q, _ = qsvc.kernel_matrix(kernel, y, x)
    k_v, _ = vectorized_fidelity(circuit, y, x)
    np.testing.assert_allclose(k_v, k_q, atol=1e-12)
