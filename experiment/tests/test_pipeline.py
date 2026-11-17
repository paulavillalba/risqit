"""Common pipeline: fitted on the training fold only (no leakage). SYNTHETIC data."""

import math
from pathlib import Path

import numpy as np
import pytest
from sklearn.base import clone

from risqit_exp.config import load_config
from risqit_exp.pipeline import (
    build_pipeline,
    clipping_stats,
    fit_transform_fold,
    pipeline_from_config,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def folds():
    # SYNTHETIC: validation is deliberately shifted so leaked statistics would show.
    rng = np.random.default_rng(1)
    x_train = rng.normal(0, 1, (300, 20)).astype(np.float32)
    x_val = rng.normal(5, 3, (100, 20)).astype(np.float32)
    return x_train, x_val


def test_steps_and_parameters_follow_the_spec():
    pipe = pipeline_from_config(load_config(ROOT / "config" / "experiment.yaml"))
    assert [name for name, _ in pipe.steps] == ["float64", "scaler", "pca", "minmax"]
    assert pipe.named_steps["pca"].n_components == 8
    lo, hi = pipe.named_steps["minmax"].feature_range
    assert lo == 0 and math.isclose(hi, math.pi)
    assert pipe.named_steps["minmax"].clip is True


def test_statistics_come_from_the_training_fold_only(folds):
    x_train, x_val = folds
    pipe = build_pipeline()
    fit_transform_fold(pipe, x_train, x_val)
    np.testing.assert_allclose(pipe.named_steps["scaler"].mean_, x_train.mean(axis=0), rtol=1e-5)
    leaked = np.vstack([x_train, x_val]).mean(axis=0)
    assert not np.allclose(pipe.named_steps["scaler"].mean_, leaked, atol=0.1)


def test_pca_and_minmax_match_a_fit_on_train_alone(folds):
    x_train, x_val = folds
    pipe = build_pipeline()
    fit_transform_fold(pipe, x_train, x_val)
    ref = build_pipeline().fit(x_train)
    np.testing.assert_allclose(
        np.abs(pipe.named_steps["pca"].components_), np.abs(ref.named_steps["pca"].components_)
    )
    np.testing.assert_allclose(
        pipe.named_steps["minmax"].data_min_, ref.named_steps["minmax"].data_min_
    )


def test_transforming_validation_does_not_refit(folds):
    x_train, x_val = folds
    pipe = build_pipeline().fit(x_train)
    before = clone(pipe).fit(x_train).named_steps["scaler"].mean_.copy()
    pipe.transform(x_val)
    np.testing.assert_array_equal(pipe.named_steps["scaler"].mean_, before)


def test_training_output_is_in_zero_pi_with_eight_components(folds):
    x_train, x_val = folds
    z_train, z_val = fit_transform_fold(build_pipeline(), x_train, x_val)
    assert z_train.shape == (300, 8) and z_val.shape == (100, 8)
    assert z_train.dtype == np.float64
    assert z_train.min() >= -1e-9 and z_train.max() <= math.pi + 1e-9
    # Clipped (17/11): even the shifted validation fold stays inside [0, pi].
    assert z_val.min() >= 0 and z_val.max() <= math.pi


def test_unclipped_validation_falls_outside_range(folds):
    # Without clipping, the shifted fold leaves [0, pi]: proof it was not used to fit.
    x_train, x_val = folds
    _, z_val = fit_transform_fold(build_pipeline(clip=False), x_train, x_val)
    assert z_val.min() < 0 or z_val.max() > math.pi


def test_clipping_stats_count_exactly_the_out_of_range_values(folds):
    x_train, x_val = folds
    clipped = build_pipeline(clip=True).fit(x_train)
    raw = build_pipeline(clip=False).fit(x_train).transform(x_val)
    stats = clipping_stats(clipped, x_val)
    assert stats["below"] == int((raw < -1e-9).sum())
    assert stats["above"] == int((raw > math.pi + 1e-9).sum())
    assert stats["values"] == raw.size
    assert math.isclose(stats["clipped_pct"], 100 * stats["clipped"] / raw.size)


def test_training_fold_has_no_clipping(folds):
    x_train, _ = folds
    pipe = build_pipeline().fit(x_train)
    assert clipping_stats(pipe, x_train)["clipped"] == 0


def test_pipeline_is_deterministic(folds):
    x_train, x_val = folds
    a = fit_transform_fold(build_pipeline(), x_train, x_val)
    b = fit_transform_fold(build_pipeline(), x_train, x_val)
    for u, v in zip(a, b, strict=True):
        np.testing.assert_array_equal(u, v)


def test_fitted_pipeline_pickles_without_the_experiment_package(folds, tmp_path):
    # The backend loads artifacts without risqit_exp installed: no reference to it allowed.
    import pickle

    pipe = build_pipeline().fit(folds[0])
    assert b"risqit_exp" not in pickle.dumps(pipe)
