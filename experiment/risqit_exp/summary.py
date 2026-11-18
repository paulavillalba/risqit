"""Descriptive grid summary (closing of increment 2): test macro F1 and timings per
condition and model, aggregated over the repetitions. No statistical tests here (increment 3).

Reads only what the harness wrote in runs/; writes
results/resumen_grilla_f1.csv and results/resumen_grilla_tiempos.csv.
Standard deviations are sample std (ddof=1) over repetitions.
"""

from __future__ import annotations

import json

import pandas as pd

from risqit_exp.config import Config, expand_grid
from risqit_exp.export import RESULT
from risqit_exp.harness import unit_dir
from risqit_exp.run import ALL_MODELS

BASELINE_NAMES = {
    "most_frequent": "Dummy (most_frequent)",
    "stratified": "Dummy (stratified)",
}


def _rows(cfg: Config, repetitions: int) -> tuple[list[dict], list[dict]]:
    f1_rows, time_rows = [], []
    for cond in expand_grid(cfg):
        base = {"tarea": cond.task, "condicion": cond.id, "n": cond.size}
        base["proporcion_ataque"] = cond.attack_proportion
        for r in range(repetitions):
            udir = unit_dir(cfg, cond, r)
            for key in ALL_MODELS:
                rec = json.loads((udir / key / RESULT).read_text())
                t = rec["timing"]
                f1_rows.append(
                    {
                        **base,
                        "modelo": rec["display_name"],
                        "orden": ALL_MODELS.index(key),
                        "repeticion": r,
                        "f1_macro": rec["test"]["metrics"]["f1_macro"],
                    }
                )
                time_rows.append(
                    {
                        **base,
                        "modelo": rec["display_name"],
                        "orden": ALL_MODELS.index(key),
                        "repeticion": r,
                        "busqueda_cv_s": t["cv_search_s"],
                        # QSVC: train_s excludes the kernel matrix, which is timed separately.
                        "entrenamiento_final_s": t["train_s"] + (t["train_kernel_s"] or 0.0),
                        "inferencia_ms_por_flujo": t["inference_per_sample_ms"],
                    }
                )
            b = json.loads((udir / "baselines.json").read_text())["baselines"]
            for i, (name, label) in enumerate(BASELINE_NAMES.items()):
                f1_rows.append(
                    {
                        **base,
                        "modelo": label,
                        "orden": len(ALL_MODELS) + i,
                        "repeticion": r,
                        "f1_macro": b[name]["metrics"]["f1_macro"],
                    }
                )
    return f1_rows, time_rows


def _aggregate(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    keys = ["tarea", "condicion", "n", "proporcion_ataque", "orden", "modelo"]
    agg = df.groupby(keys)[cols].agg(["mean", "std"])
    agg.columns = [f"{c}_{s}" for c, s in agg.columns]
    reps = df.groupby(keys)["repeticion"].nunique().rename("repeticiones")
    out = agg.join(reps).reset_index().sort_values(["tarea", "n", "proporcion_ataque", "orden"])
    return out.drop(columns="orden").reset_index(drop=True)


def grid_summary(cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    reps = int(cfg["execution"]["repetitions"])
    f1_rows, time_rows = _rows(cfg, reps)
    f1 = _aggregate(pd.DataFrame(f1_rows), ["f1_macro"])
    times = _aggregate(
        pd.DataFrame(time_rows),
        ["busqueda_cv_s", "entrenamiento_final_s", "inferencia_ms_por_flujo"],
    )
    out = cfg.path("results_dir")
    f1.to_csv(out / "resumen_grilla_f1.csv", index=False)
    times.to_csv(out / "resumen_grilla_tiempos.csv", index=False)
    return f1, times
