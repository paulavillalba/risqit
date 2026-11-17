"""Reference run (task 2.9) on the SYNTHETIC prepared dataset."""

import json

from risqit_exp.prepare import run_prepare
from risqit_exp.reference import run_reference
from risqit_exp.run import config_sha256
from tests.synthetic import synthetic_config


def test_reference_runs_both_tasks_and_is_reported_separately(tmp_path):
    cfg = synthetic_config(tmp_path)
    cfg.raw["reference"] |= {
        "n_jobs": 1,
        "rf": {"n_estimators": 10, "max_depth": None, "min_samples_leaf": 1},
    }
    cfg.raw["reference"]["xgb"] |= {"max_rounds": 20, "early_stopping_rounds": 5}
    run_prepare(cfg)
    df = run_reference(cfg)
    assert set(zip(df["modelo"], df["tarea"], strict=True)) == {
        ("Random Forest", "binary"),
        ("Random Forest", "multiclass"),
        ("XGBoost", "binary"),
        ("XGBoost", "multiclass"),
    }
    assert (df["atributos"] == 4).all()  # all features, no PCA
    rec = json.loads(
        (cfg.path("runs_dir") / "reference" / "binary" / "rf" / "result.json").read_text()
    )
    assert rec["kind"] == "referencia_pool_completo" and "recall_by_family" in rec["test"]
    assert (cfg.path("results_dir") / "referencia_pool_completo.csv").exists()
    assert not cfg.path("artifacts_dir").exists()  # never exported to the app


def test_reference_section_does_not_change_grid_version_ids(tmp_path):
    cfg = synthetic_config(tmp_path)
    before = config_sha256(cfg)
    cfg.raw["reference"]["rf"]["n_estimators"] = 999
    assert config_sha256(cfg) == before
