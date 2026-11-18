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


def test_partial_rerun_replaces_only_its_row(tmp_path):
    cfg = synthetic_config(tmp_path)
    cfg.raw["reference"] |= {
        "n_jobs": 1,
        "rf": {"n_estimators": 10, "max_depth": None, "min_samples_leaf": 1},
    }
    cfg.raw["reference"]["xgb"] |= {"max_rounds": 20, "early_stopping_rounds": 5}
    run_prepare(cfg)
    full = run_reference(cfg)
    cfg.raw["reference"]["xgb"]["max_rounds"] = 30
    df = run_reference(cfg, tasks=("binary",), models=("xgb",))
    assert len(df) == 4 and list(df["tarea"]) == ["binary", "binary", "multiclass", "multiclass"]
    keep = df["modelo"].ne("XGBoost") | df["tarea"].ne("binary")
    assert df[keep].reset_index(drop=True).equals(full[keep].reset_index(drop=True))
    rec = json.loads(
        (cfg.path("runs_dir") / "reference" / "binary" / "xgb" / "result.json").read_text()
    )
    hp = rec["hyperparameters"]
    assert hp["max_rounds"] == 30 and isinstance(hp["early_stopping_fired"], bool)


def test_cli_reference_runs_with_the_reference_thread_count(monkeypatch):
    import risqit_exp.__main__ as cli
    import risqit_exp.runtime as runtime

    seen = []
    monkeypatch.setattr(runtime, "limit_threads", seen.append)
    monkeypatch.setitem(cli.COMMANDS, "reference", lambda cfg: 0)
    monkeypatch.setitem(cli.COMMANDS, "splits", lambda cfg: 0)
    from pathlib import Path

    from risqit_exp.config import load_config

    config = str(Path(__file__).resolve().parents[2] / "config" / "experiment.yaml")
    cli.main(["reference", "--config", config])
    cli.main(["splits", "--config", config])
    cfg = load_config(config)
    assert seen == [int(cfg["reference"]["n_jobs"]), int(cfg["execution"]["threads_per_model"])]
