"""Share of values clipped to [0, pi] per condition and split (validation folds and test).

The fold pipelines here are exactly the ones the models use in increment 2 (fitted on the
training folds; the final one on the whole subsample, applied to the common test set), so
these figures describe the data each model receives. Increment 2 also stores them in every
manifest. Output: results/recorte_pipeline.csv.
"""

from __future__ import annotations

import json

import pandas as pd

from risqit_exp.config import Config, expand_grid
from risqit_exp.labels import MULTICLASS_CLASSES
from risqit_exp.pipeline import clipping_stats, pipeline_from_config
from risqit_exp.splits import load_condition_split, n_repetitions, unit_id


def feature_names(cfg: Config) -> list[str]:
    schema = json.loads((cfg.path("processed_dir") / "schema.json").read_text())
    return [f["name"] for f in schema["features"]]


def task_test_frame(test: pd.DataFrame) -> pd.DataFrame:
    """Test rows evaluated by both tasks: benign + the 6 attack families."""
    return test[test["family"].isin(MULTICLASS_CLASSES)]


def condition_clipping(
    cfg: Config, sample: pd.DataFrame, test: pd.DataFrame, feats: list[str]
) -> list[dict]:
    """`sample` = subsample with fold column joined to its features."""
    rows = []
    for k in sorted(sample["fold"].unique()):
        train, val = sample[sample["fold"] != k], sample[sample["fold"] == k]
        pipe = pipeline_from_config(cfg).fit(train[feats].to_numpy())
        rows.append(
            {"particion": f"validacion_pliegue_{k}", **clipping_stats(pipe, val[feats].to_numpy())}
        )
    final = pipeline_from_config(cfg).fit(sample[feats].to_numpy())
    rows.append({"particion": "prueba", **clipping_stats(final, test[feats].to_numpy())})
    return rows


def clipping_report(cfg: Config) -> pd.DataFrame:
    processed = cfg.path("processed_dir")
    feats = feature_names(cfg)
    pool = pd.read_parquet(processed / "pool.parquet", columns=["flow_id", *feats])
    test = task_test_frame(pd.read_parquet(processed / "test.parquet", columns=["family", *feats]))
    index = json.loads((processed / "splits" / "index.json").read_text())["units"]
    records = []
    for cond in expand_grid(cfg):
        for r in range(n_repetitions(cfg)):
            if index.get(unit_id(cond, r), {}).get("status") != "ok":
                continue
            sample = load_condition_split(cfg, cond, r).merge(pool, on="flow_id", how="left")
            for row in condition_clipping(cfg, sample, test, feats):
                records.append(_record(cond, r, row))
    df = pd.DataFrame(records)
    out = cfg.path("results_dir") / "recorte_pipeline.csv"
    df.to_csv(out, index=False)
    return df


def _record(cond, r: int, row: dict) -> dict:
    return {
        "condicion": cond.id,
        "repeticion": r,
        "tarea": cond.task,
        "tamano": cond.size,
        "proporcion_ataque": cond.attack_proportion,
        "particion": row["particion"],
        "valores": row["values"],
        "por_debajo": row["below"],
        "por_encima": row["above"],
        "recortados": row["clipped"],
        "porcentaje_recortado": round(row["clipped_pct"], 4),
    }
