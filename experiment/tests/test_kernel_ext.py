"""Extended kernel grid (P25-P27) on SYNTHETIC data: score reuse (pruning rule), archive and
selective rerun, stopping rule, and the class-weighted imbalance config. No real numbers."""

import copy
import json

import numpy as np
import pytest

from risqit_exp.config import Condition, config_from_dict
from risqit_exp.export import MANIFEST, RESULT
from risqit_exp.harness import model_complete, run_grid, unit_dir
from risqit_exp.kernel_ext import (
    _at_boundary,
    archive_original_kernel,
    imbalance_config,
    kernel_check,
)
from risqit_exp.models import qsvc, rf, svm, xgb
from risqit_exp.prepare import run_prepare
from tests.model_fixtures import small_config, synthetic_folds
from tests.synthetic import synthetic_config

CLASSES = ("Benigno", "Ataque")


def _qsvc_cfg(bandwidth, c_values, reuse=None):
    cfg = small_config(pca_components=2, qsvc={"bandwidth": bandwidth, "C": c_values})
    cfg.raw["models"]["qsvc"]["reuse_cv"] = reuse or {"enabled": False}
    return cfg


def _scores(table):
    return {(r["params"]["bandwidth"], r["params"]["C"]): r["f1_macro_folds"] for r in table}


@pytest.fixture(scope="module")
def full_search():
    cfg = _qsvc_cfg([0.25, 0.5, 1.0], [1, 10, 100])
    folds, _, _ = synthetic_folds(cfg, n_per_class=12)
    return folds, qsvc.search(folds, CLASSES, cfg)


def test_reuse_gives_the_same_scores_and_choice_as_recomputing(full_search):
    folds, full = full_search
    reuse = {
        "enabled": True,
        "bandwidth": [0.25],
        "C": [1, 10],
        "check": {"bandwidth": [0.5], "C": [1, 10]},
    }
    cfg = _qsvc_cfg([0.25, 0.5, 1.0], [1, 10, 100], reuse)
    res = qsvc.search(folds, CLASSES, cfg, stored_cv=full.table)
    got, ref = _scores(res.table), _scores(full.table)
    assert (0.25, 100.0) not in got  # pruned: never evaluated
    assert len(got) == len(ref) - 1 and all(got[k] == ref[k] for k in got)
    sources = {(r["params"]["bandwidth"], r["params"]["C"]): r["source"] for r in res.table}
    assert sources[(0.25, 1.0)] == "reutilizado" and sources[(0.5, 1.0)] == "calculado"
    assert res.convergence["cv_reuse"]["exact_match"] is True
    if full.best_params["bandwidth"] != 0.25 or full.best_params["C"] != 100.0:
        assert res.best_params == full.best_params


def test_reused_winner_is_recomputed_and_must_match(full_search):
    folds, full = full_search
    best_bw = full.best_params["bandwidth"]
    others = [b for b in (0.25, 0.5, 1.0) if b != best_bw]
    reuse = {
        "enabled": True,
        "bandwidth": [best_bw],
        "C": [1, 10, 100],  # nothing pruned: the winner itself is a reused candidate
        "check": {"bandwidth": others[:1], "C": [1]},
    }
    cfg = _qsvc_cfg([0.25, 0.5, 1.0], [1, 10, 100], reuse)
    res = qsvc.search(folds, CLASSES, cfg, stored_cv=full.table)
    assert res.best_params == full.best_params
    for a, b in zip(res.best_fold_preds, full.best_fold_preds, strict=True):
        assert np.array_equal(a, b)
    checked = res.convergence["cv_reuse"]["checked"]
    assert {"bandwidth": best_bw, "C": full.best_params["C"]} in checked


def test_tampered_stored_score_stops_the_search(full_search):
    folds, full = full_search
    stored = copy.deepcopy(full.table)
    for row in stored:
        if row["params"] == {"bandwidth": 0.5, "C": 1.0}:
            row["f1_macro_folds"][0] += 1e-12  # tiny change: must still be caught
    reuse = {
        "enabled": True,
        "bandwidth": [0.25],
        "C": [1, 10],
        "check": {"bandwidth": [0.5], "C": [1]},
    }
    cfg = _qsvc_cfg([0.25, 0.5, 1.0], [1, 10, 100], reuse)
    with pytest.raises(qsvc.ReuseMismatchError):
        qsvc.search(folds, CLASSES, cfg, stored_cv=stored)


def test_boundary_detection():
    b = {"qsvc": {"bandwidth": 3.0, "C": 1000}, "svm": {"gamma": 100, "C": 1000}}
    assert _at_boundary("qsvc", {"bandwidth": 3.0, "C": 10.0}, b)
    assert _at_boundary("qsvc", {"bandwidth": 1.5, "C": 1000.0}, b)
    assert not _at_boundary("qsvc", {"bandwidth": 2.0, "C": 100.0}, b)
    assert _at_boundary("svm", {"gamma": 100.0, "C": 1.0}, b)
    assert not _at_boundary("svm", {"gamma": "scale", "C": 100.0}, b)


# ------------------------------------------------------------ archive + selective rerun

COND = Condition("binary", 60, 0.5)


def _fast(cfg):
    m = cfg.raw["models"]
    m["rf"]["grid"] = {"n_estimators": [100], "max_depth": [None], "min_samples_leaf": [1]}
    m["xgb"]["grid"] = {"max_depth": [3], "learning_rate": [0.1]}
    m["xgb"]["max_rounds"], m["xgb"]["early_stopping_rounds"] = 40, 5
    m["qsvc"]["bandwidth"], m["qsvc"]["C"] = [0.5, 1.0], [1, 10]
    m["svm"]["gamma"] = ["scale"]
    cfg.raw["pipeline"]["pca_components"] = 3
    cfg.raw["permutation_importance"]["sample_size"] = 40
    return cfg


@pytest.fixture(scope="module")
def extended(tmp_path_factory):
    original = _fast(synthetic_config(tmp_path_factory.mktemp("ext")))
    run_prepare(original)
    run_grid(original, [COND], 1, n_jobs=1, echo=lambda *_: None)
    rf_result = unit_dir(original, COND, 0) / "rf" / RESULT
    before = {"rf_mtime": rf_result.stat().st_mtime_ns, "rf_text": rf_result.read_text()}
    old_q = json.loads((unit_dir(original, COND, 0) / "qsvc" / RESULT).read_text())

    raw = copy.deepcopy(original.raw)
    raw["models"]["qsvc"]["bandwidth"] = [0.5, 1.0, 1.5]
    raw["models"]["qsvc"]["C"] = [1, 10, 100]
    raw["models"]["qsvc"]["reuse_cv"] = {
        "enabled": True,
        "bandwidth": [0.5],
        "C": [1, 10],
        "check": {"bandwidth": [1.0], "C": [1, 10]},
    }
    raw["models"]["svm"]["gamma"] = ["scale", 30]
    raw["kernel_grid_check"] = {
        "boundary": {"qsvc": {"bandwidth": 1.5, "C": 100}, "svm": {"gamma": 30, "C": 100}},
        "max_share": 0.25,
    }
    new = config_from_dict(raw, original.root)
    archived = archive_original_kernel(new)
    rf_still_done = model_complete(new, COND, 0, "rf")
    summary = run_grid(new, [COND], 1, keys=("qsvc", "svm"), n_jobs=1, echo=lambda *_: None)
    return original, new, archived, summary, before, old_q, rf_still_done


def test_archive_moves_only_kernel_results_and_artifacts(extended):
    original, new, archived, *_ = extended
    assert archived["runs"] == 2 and archived["artifacts"] == 2
    arch = new.path("original_kernel_runs") / COND.id / "r0"
    assert (arch / "qsvc" / RESULT).exists() and (arch / "svm" / RESULT).exists()
    assert not (arch / "rf").exists()
    assert len(list((arch.parents[2] / "artifacts").iterdir())) == 2
    assert archive_original_kernel(new)["runs"] == 0  # idempotent


def test_rf_is_not_retrained_after_the_kernel_grid_changes(extended):
    _, new, _, summary, before, _, rf_still_done = extended
    assert rf_still_done  # completeness uses the record's own version_id
    rf_result = unit_dir(new, COND, 0) / "rf" / RESULT
    assert rf_result.stat().st_mtime_ns == before["rf_mtime"]
    assert rf_result.read_text() == before["rf_text"]
    assert summary["ran"] == 1 and not summary["failed"]


def test_kernel_rerun_reuses_stored_scores_and_exports_new_artifacts(extended):
    _, new, _, _, _, old_q, _ = extended
    rec = json.loads((unit_dir(new, COND, 0) / "qsvc" / RESULT).read_text())
    assert rec["version_id"] != old_q["version_id"]
    assert (new.path("artifacts_dir") / rec["version_id"] / MANIFEST).exists()
    rows = {(r["params"]["bandwidth"], r["params"]["C"]): r for r in rec["cv"]["candidates"]}
    assert (0.5, 100.0) not in rows  # pruned
    old = {(r["params"]["bandwidth"], r["params"]["C"]): r for r in old_q["cv"]["candidates"]}
    assert rows[(0.5, 1.0)]["source"] == "reutilizado"
    assert rows[(0.5, 1.0)]["f1_macro_folds"] == old[(0.5, 1.0)]["f1_macro_folds"]
    assert rows[(1.0, 10.0)]["f1_macro_folds"] == old[(1.0, 10.0)]["f1_macro_folds"]  # check
    assert rec["convergence"]["cv_reuse"]["exact_match"] is True


def test_kernel_check_reports_the_boundary_share(extended):
    _, new, *_ = extended
    out = kernel_check(new, [0], "A", conditions=[COND])
    assert out["por_modelo"]["qsvc"]["unidades"] == 1 and not out["fallas"]
    assert out["pasa"] == (not out["supera_umbral"])
    assert (new.path("results_dir") / "grilla_extendida_seleccion_A.csv").exists()


def test_reuse_refuses_a_unit_with_different_folds(extended, monkeypatch):
    from risqit_exp import run as run_mod

    _, new, *_ = extended
    with pytest.raises(ValueError, match="folds_sha256"):
        run_mod.stored_cv_table(
            new, COND, 0, {"sample_sha256": _sample_sha(new), "folds_sha256": "otro"}
        )


def _sample_sha(cfg):
    rec = json.loads((unit_dir(cfg, COND, 0) / "qsvc" / RESULT).read_text())
    return rec["data"]["partition"]["sample_sha256"]


# ------------------------------------------------------------------ imbalance analysis


def test_imbalance_config_is_separate_weighted_and_never_exported(tmp_path):
    base = synthetic_config(tmp_path)
    base.raw["models"]["qsvc"]["reuse_cv"]["enabled"] = True
    sub = imbalance_config(base)
    assert sub["paths"]["runs_dir"] == base["imbalance_analysis"]["runs_dir"]
    assert sub["execution"]["export_artifacts"] is False
    assert sub.raw["class_weighting"] == "balanced"
    assert 0.1 not in sub["models"]["qsvc"]["bandwidth"]  # pruned values simply dropped
    assert sub["models"]["qsvc"]["reuse_cv"]["enabled"] is False
    from risqit_exp.run import config_sha256

    assert config_sha256(sub) != config_sha256(base)  # weighting changes the version id


def test_class_weights_reach_every_estimator(monkeypatch):
    cfg = small_config(pca_components=2)
    cfg.raw["class_weighting"] = "balanced"
    cfg.raw["models"]["qsvc"]["reuse_cv"] = {"enabled": False}
    folds, _, _ = synthetic_folds(cfg, n_per_class=12)
    z, y = folds[0].z_train, folds[0].y_train
    assert (
        rf.fit_final(
            z, y, {"n_estimators": 10, "max_depth": None, "min_samples_leaf": 1}, CLASSES, cfg
        )
        .payload["estimator"]
        .class_weight
        == "balanced"
    )
    assert (
        svm.fit_final(z, y, {"C": 1.0, "gamma": "scale"}, CLASSES, cfg)
        .payload["estimator"]
        .class_weight
        == "balanced"
    )
    assert (
        qsvc.fit_final(z, y, {"bandwidth": 1.0, "C": 1.0}, CLASSES, cfg).payload["svc"].class_weight
        == "balanced"
    )

    seen = []
    real_fit = xgb.XGBClassifier.fit

    def spy(self, *a, **k):
        seen.append(k)
        return real_fit(self, *a, **k)

    monkeypatch.setattr(xgb.XGBClassifier, "fit", spy)
    cfg.raw["models"]["xgb"]["grid"] = {"max_depth": [3], "learning_rate": [0.1]}
    cfg.raw["models"]["xgb"]["max_rounds"] = 10
    xgb.search(folds, CLASSES, cfg)
    assert all(k["sample_weight"] is not None for k in seen)
    assert all(k["sample_weight_eval_set"] is not None for k in seen)  # early stopping too
    seen.clear()
    cfg.raw.pop("class_weighting")
    xgb.search(folds, CLASSES, cfg)
    assert all(k["sample_weight"] is None for k in seen)  # main grid: unweighted
