"""Harness, export and baselines end to end on a SYNTHETIC prepared dataset.

Reduced grids keep it fast; every number produced here is synthetic.
"""

import json

import pandas as pd
import pytest

import risqit_exp.run as run_mod
from risqit_exp.config import Condition
from risqit_exp.export import MANIFEST, MANIFEST_KEYS, MODEL, RESULT, verify_artifact
from risqit_exp.harness import run_grid, unit_dir
from risqit_exp.models import MODELS
from risqit_exp.prepare import run_prepare
from risqit_exp.run import ALL_MODELS, version_id
from tests.synthetic import synthetic_config

CONDS = [Condition("binary", 60, 0.5), Condition("multiclass", 120, 0.5)]
REPS = 2


def _fast(cfg):
    m = cfg.raw["models"]
    m["rf"]["grid"] = {"n_estimators": [100], "max_depth": [None], "min_samples_leaf": [1]}
    m["xgb"]["grid"] = {"max_depth": [3], "learning_rate": [0.1]}
    m["xgb"]["max_rounds"], m["xgb"]["early_stopping_rounds"] = 40, 5
    m["qsvc"]["bandwidth"], m["qsvc"]["C"] = [1.0], [1]
    m["svm"]["gamma"] = ["scale"]
    cfg.raw["pipeline"]["pca_components"] = 3
    cfg.raw["permutation_importance"]["sample_size"] = 40
    return cfg


@pytest.fixture(scope="module")
def grid(tmp_path_factory):
    cfg = _fast(synthetic_config(tmp_path_factory.mktemp("grid")))
    run_prepare(cfg)
    summary = run_grid(cfg, CONDS, REPS, n_jobs=1, echo=lambda *_: None)
    return cfg, summary


def _record(cfg, cond, r, key):
    return json.loads((unit_dir(cfg, cond, r) / key / RESULT).read_text())


def test_every_unit_and_model_completes(grid):
    cfg, summary = grid
    assert summary["ran"] == 4 and not summary["failed"] and not summary["inviable"]
    for cond in CONDS:
        for r in range(REPS):
            for key in ALL_MODELS:
                assert (unit_dir(cfg, cond, r) / key / RESULT).exists()
            assert (unit_dir(cfg, cond, r) / "baselines.json").exists()


def test_only_repetition_zero_exports_app_artifacts(grid):
    cfg, _ = grid
    arts = sorted(p.name for p in cfg.path("artifacts_dir").iterdir() if not p.name.startswith("."))
    assert arts == sorted(version_id(k, c, cfg) for c in CONDS for k in ALL_MODELS)
    assert not list(cfg.path("runs_dir").rglob(MODEL))  # no joblib among run results


def test_manifest_is_complete_and_hash_verifies(grid):
    cfg, _ = grid
    for key in ALL_MODELS:
        adir = cfg.path("artifacts_dir") / version_id(key, CONDS[0], cfg)
        manifest = json.loads((adir / MANIFEST).read_text())
        assert set(MANIFEST_KEYS) <= set(manifest), key
        assert manifest["repetition"] == 0 and manifest["seeds"]["subsample_and_folds"] == 42
        assert verify_artifact(adir)


def test_artifacts_are_readable_by_the_service_user(grid):
    """The api/worker containers read /artifacts as another user (mkdtemp would leave 0700)."""
    cfg, _ = grid
    for adir in (p for p in cfg.path("artifacts_dir").iterdir() if not p.name.startswith(".")):
        assert adir.stat().st_mode & 0o777 == 0o755, adir.name
        for f in adir.iterdir():
            assert f.stat().st_mode & 0o004, f.name


def test_tampered_joblib_fails_verification(grid, tmp_path):
    cfg, _ = grid
    src = cfg.path("artifacts_dir") / version_id("rf", CONDS[0], cfg)
    import shutil

    dst = tmp_path / "copy"
    shutil.copytree(src, dst)
    with open(dst / MODEL, "ab") as fh:
        fh.write(b"\x00")
    assert not verify_artifact(dst)


def test_repetitions_use_their_own_seed_and_subsample(grid):
    cfg, _ = grid
    r0, r1 = (_record(cfg, CONDS[1], r, "rf") for r in (0, 1))
    assert (r0["seeds"]["subsample_and_folds"], r1["seeds"]["subsample_and_folds"]) == (42, 43)
    assert r0["data"]["partition"]["sample_sha256"] != r1["data"]["partition"]["sample_sha256"]
    assert r0["data"]["test_content_sha256"] == r1["data"]["test_content_sha256"]


def test_record_contents(grid):
    cfg, _ = grid
    rec = _record(cfg, CONDS[0], 1, "qsvc")
    assert rec["display_name"] == "QSVC (simulado)" and rec["score_label"] == "Margen de decisión"
    assert set(rec["flags"]) == {"flag_no_convergio", "flag_kernel_concentrado"}
    assert rec["circuit"]["depth"] > 0 and rec["timing"]["cv_kernel_s"] > 0
    assert rec["timing"]["inference_per_sample_ms"] > 0
    assert (
        len(rec["clipping"]["validation_folds"]) == 5 and "clipped_pct" in rec["clipping"]["test"]
    )
    assert set(rec["test"]["recall_by_family"]) >= {"DoS", "Web", "Botnet"}  # binary, P18
    assert "pr_curve" in rec["test"]
    assert rec["cv"]["summary"]["f1_macro"].keys() == {"mean", "std"}
    svm = _record(cfg, CONDS[1], 0, "svm")
    assert svm["display_name"] == "SVM clásico (control)" and svm["role"] == "control"
    assert "recall_by_family" not in svm["test"]  # multiclass: per-class recall instead
    assert _record(cfg, CONDS[0], 0, "rf")["importance"]["features"]
    assert _record(cfg, CONDS[0], 0, "svm")["importance"] is None


def test_test_predictions_cover_the_whole_test_set(grid):
    cfg, _ = grid
    preds = pd.read_parquet(unit_dir(cfg, CONDS[0], 1) / "xgb" / "test_predictions.parquet")
    test = pd.read_parquet(cfg.path("processed_dir") / "test.parquet")
    assert len(preds) == len(test) and set(preds["flow_id"]) == set(test["flow_id"])
    assert {"y_true", "y_pred", "score", "score_attack", "family"} <= set(preds.columns)


def test_baselines(grid):
    cfg, _ = grid
    b = json.loads((unit_dir(cfg, CONDS[0], 0) / "baselines.json").read_text())
    mf = b["baselines"]["most_frequent"]
    # most_frequent predicts a single class: attack recall is all-or-nothing.
    assert mf["metrics"]["per_class"]["Ataque"]["recall"] in (0.0, 1.0)
    assert set(mf["recall_by_family"]) >= {"DoS", "Web"}  # binary baselines also by family
    assert set(b["baselines"]) == {"most_frequent", "stratified"}
    assert "pr_curve" not in mf  # no scores: no artifact, no curve


def test_rerun_skips_completed_units(grid):
    cfg, _ = grid
    summary = run_grid(cfg, CONDS, REPS, n_jobs=1, echo=lambda *_: None)
    assert summary["ran"] == 0 and summary["skipped"] == 4


def test_resume_reruns_only_missing_model(grid, monkeypatch):
    cfg, _ = grid
    (unit_dir(cfg, CONDS[1], 1) / "xgb" / RESULT).unlink()
    calls = []
    original = run_mod.run_model
    monkeypatch.setattr(
        "risqit_exp.harness.run_model",
        lambda ctx, key: calls.append((ctx.repetition, key)) or original(ctx, key),
    )
    summary = run_grid(cfg, CONDS, REPS, n_jobs=1, echo=lambda *_: None)
    assert summary["ran"] == 1 and calls == [(1, "xgb")]


def test_failed_model_is_logged_others_continue_and_retry_succeeds(grid, monkeypatch):
    cfg, _ = grid
    cond = CONDS[0]
    for key in ("svm", "rf"):
        (unit_dir(cfg, cond, 1) / key / RESULT).unlink()

    def boom(*a, **k):
        raise RuntimeError("falla inducida (prueba)")

    monkeypatch.setattr(MODELS["svm"], "search", boom)
    summary = run_grid(cfg, CONDS, REPS, n_jobs=1, echo=lambda *_: None)
    assert summary["failed"] == {f"{cond.id}__r1": ["svm"]}
    err = unit_dir(cfg, cond, 1) / "errors" / "svm.json"
    assert "falla inducida" in json.loads(err.read_text())["error"]
    assert (unit_dir(cfg, cond, 1) / "rf" / RESULT).exists()  # the other model still ran
    monkeypatch.undo()
    summary = run_grid(cfg, CONDS, REPS, n_jobs=1, echo=lambda *_: None)
    assert not summary["failed"] and not err.exists()


def test_stratified_dummy_uses_the_repetition_seed(grid):
    cfg, _ = grid
    b0, b1 = (
        json.loads((unit_dir(cfg, CONDS[1], r) / "baselines.json").read_text()) for r in (0, 1)
    )
    assert (b0["seed"], b1["seed"]) == (42, 43)
    m0 = b0["baselines"]["stratified"]["metrics"]["confusion_matrix"]["matrix"]
    m1 = b1["baselines"]["stratified"]["metrics"]["confusion_matrix"]["matrix"]
    assert m0 != m1  # different seed -> different random predictions


def test_grid_status_counts_and_calibration(grid):
    import copy

    from risqit_exp.config import config_from_dict
    from risqit_exp.status import calibration, grid_status

    base, _ = grid
    cfg = config_from_dict(copy.deepcopy(base.raw), base.root)
    cfg.raw["tasks"]["binary"] |= {"sizes": [60], "attack_proportions": [0.5]}
    cfg.raw["tasks"]["multiclass"]["volume_axis"] |= {"sizes": [120]}
    cfg.raw["tasks"]["multiclass"]["imbalance_axis"] |= {"size": 120, "attack_proportions": [0.5]}
    cfg.raw["execution"]["repetitions"] = 3  # r = 2 was never run -> pending
    s = grid_status(cfg)
    assert (s["done"], s["pending"], s["total"]) == (4, 2, 6)
    assert s["eta_seconds"] is None  # no pilot file in this synthetic tree
    assert calibration([(20.0, 10.0), (40.0, 30.0)]) == 1.5
    assert calibration([]) == 1.0


def test_grid_definition_does_not_change_version_ids(grid):
    import copy

    from risqit_exp.config import config_from_dict
    from risqit_exp.run import config_sha256

    base, _ = grid
    cfg = config_from_dict(copy.deepcopy(base.raw), base.root)
    cfg.raw["tasks"]["binary"]["sizes"] = [60, 4000]
    cfg.raw["execution"]["n_jobs"] = 8
    assert config_sha256(cfg) == config_sha256(base)
    cfg.raw["models"]["qsvc"]["C"] = [1, 100]  # this one does change training
    assert config_sha256(cfg) != config_sha256(base)


def test_grid_summary_aggregates_repetitions_and_names_every_row(grid):
    import copy

    from risqit_exp.config import config_from_dict
    from risqit_exp.summary import grid_summary

    base, _ = grid
    cfg = config_from_dict(copy.deepcopy(base.raw), base.root)
    cfg.raw["tasks"]["binary"] |= {"sizes": [60], "attack_proportions": [0.5]}
    cfg.raw["tasks"]["multiclass"]["volume_axis"] |= {"sizes": [120]}
    cfg.raw["tasks"]["multiclass"]["imbalance_axis"] |= {"size": 120, "attack_proportions": [0.5]}
    cfg.raw["execution"]["repetitions"] = REPS
    f1, times = grid_summary(cfg)
    assert len(f1) == 2 * 6 and len(times) == 2 * 4  # 4 models + 2 dummies; dummies untimed
    assert f1["modelo"].notna().all() and (f1["repeticiones"] == REPS).all()
    assert {"SVM clásico (control)", "Dummy (stratified)"} <= set(f1["modelo"])
    rf = _record(cfg, CONDS[0], 0, "rf")["test"]["metrics"]["f1_macro"]
    rf1 = _record(cfg, CONDS[0], 1, "rf")["test"]["metrics"]["f1_macro"]
    row = f1[(f1["condicion"] == CONDS[0].id) & (f1["modelo"] == "Random Forest")].iloc[0]
    assert row["f1_macro_mean"] == pytest.approx((rf + rf1) / 2)
    assert (cfg.path("results_dir") / "resumen_grilla_f1.csv").exists()


def test_stats_and_report_run_end_to_end_on_the_synthetic_grid(grid):
    """Smoke test of `stats` and `report` over the harness output (synthetic numbers)."""
    import copy

    from risqit_exp.config import config_from_dict
    from risqit_exp.report import run_report
    from risqit_exp.stats import run_stats

    base, _ = grid
    cfg = config_from_dict(copy.deepcopy(base.raw), base.root)
    cfg.raw["tasks"]["binary"] |= {"sizes": [60], "attack_proportions": [0.5]}
    cfg.raw["tasks"]["multiclass"]["volume_axis"] |= {"sizes": [120]}
    cfg.raw["tasks"]["multiclass"]["imbalance_axis"] |= {"size": 120, "attack_proportions": [0.5]}
    cfg.raw["execution"]["repetitions"] = REPS
    out = run_stats(cfg, bootstrap_b=99, n_jobs=1)
    res = cfg.path("results_dir")
    boot = pd.read_csv(res / "estadistica_bootstrap_f1.csv")
    assert len(boot) == 2 * REPS * 3 and boot["modelo_a"].eq("QSVC (simulado)").all()
    assert boot["modelo_b"].notna().all() and boot["p_holm"].between(0, 1).all()
    wil = pd.read_csv(res / "estadistica_wilcoxon.csv")
    assert set(wil["modelo_b"]) == {"Random Forest", "XGBoost", "SVM clásico (control)"}
    assert "estadistica_mcnemar_recuento.csv" in out["tablas"]
    rep = run_report(cfg)
    for name in rep["resultados"]:
        assert (res / name).stat().st_size > 0
    assert (res / "figuras_presentacion" / "p1_desempeno_general.png").exists()
    perf = pd.read_csv(res / "tabla_7_2_desempeno.csv")
    assert perf["modelo"].notna().all() and "Dummy (stratified)" in set(perf["modelo"])
