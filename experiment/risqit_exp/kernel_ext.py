"""Extended kernel grid (P25-P27): archive of the original kernel results, stopping rule
and the derived config of the complementary imbalance analysis.

* `archive_original_kernel` moves the original-grid QSVC and SVM results (runs + app
  artifacts) to the archive, so the harness reruns only those two models with the extended
  grid. RF, XGBoost and the baselines stay in place.
* `kernel_check` applies the stopping rule fixed before stage A: the share of units whose
  CV choice sits at the new upper boundary, per kernel model.
* `imbalance_config` derives the config of the class-weighted rerun (stored apart, no app
  artifacts, kernel models on the extended grid without reuse).
"""

from __future__ import annotations

import copy
import json
import shutil
from collections import Counter
from pathlib import Path

import pandas as pd

from risqit_exp.config import Condition, Config, config_from_dict, expand_grid
from risqit_exp.export import MANIFEST, RESULT
from risqit_exp.harness import unit_dir

KERNEL_MODELS = ("qsvc", "svm")
HYPERPARAMS = {"qsvc": ("bandwidth", "C"), "svm": ("gamma", "C")}
DISPLAY = {"qsvc": "QSVC (simulado)", "svm": "SVM clásico (control)"}


def _is_original(record: dict, cfg: Config) -> bool:
    """A kernel record belongs to the original grid if its QSVC grid differs from today's."""
    old, new = record["config"]["models"], cfg["models"]
    return (
        old["qsvc"]["bandwidth"] != new["qsvc"]["bandwidth"]
        or old["svm"]["gamma"] != new["svm"]["gamma"]
    )


def archive_original_kernel(cfg: Config, dest: Path | None = None) -> dict:
    """Move original-grid QSVC/SVM runs and artifacts out of the way. Idempotent."""
    runs_dest = Path(dest) if dest else cfg.path("original_kernel_runs")
    art_dest = runs_dest.parent / "artifacts"
    moved_runs, moved_artifacts = 0, 0
    for result in sorted(cfg.path("runs_dir").glob(f"*/r*/*/{RESULT}")):
        model_dir = result.parent
        if model_dir.name not in KERNEL_MODELS:
            continue
        record = json.loads(result.read_text())
        if not _is_original(record, cfg):
            continue
        rel = model_dir.relative_to(cfg.path("runs_dir"))
        target = runs_dest / rel
        if target.exists():
            raise FileExistsError(f"ya existe en el archivo: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        unit_json = model_dir.parent / "unit.json"
        if unit_json.exists() and not (target.parent / "unit.json").exists():
            shutil.copy2(unit_json, target.parent / "unit.json")
        shutil.move(str(model_dir), str(target))
        moved_runs += 1
        art = cfg.path("artifacts_dir") / record["version_id"]
        if (art / MANIFEST).exists():
            art_dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(art), str(art_dest / art.name))
            moved_artifacts += 1
    return {"runs": moved_runs, "artifacts": moved_artifacts, "dest": str(runs_dest)}


def _at_boundary(model: str, params: dict, boundary: dict) -> bool:
    return any(str(params[k]) == str(v) or params[k] == v for k, v in boundary[model].items())


def kernel_check(cfg: Config, repetitions: list[int], stage: str, conditions=None) -> dict:
    """Selection distribution and boundary share per kernel model over the given repetitions.

    Writes results/grilla_extendida_seleccion_<stage>.csv (one row per unit and model).
    """
    spec = cfg["kernel_grid_check"]
    rows, failures, missing = [], [], []
    for cond in expand_grid(cfg) if conditions is None else conditions:
        for r in repetitions:
            udir = unit_dir(cfg, cond, r)
            for key in KERNEL_MODELS:
                path = udir / key / RESULT
                if not path.exists():
                    (failures if (udir / "errors" / f"{key}.json").exists() else missing).append(
                        f"{cond.id}__r{r}:{key}"
                    )
                    continue
                rec = json.loads(path.read_text())
                hp = rec["hyperparameters"]
                rows.append(
                    {
                        "etapa": stage,
                        "modelo": DISPLAY[key],
                        "tarea": cond.task,
                        "condicion": cond.id,
                        "repeticion": r,
                        **{p: hp[p] for p in HYPERPARAMS[key]},
                        "en_borde": _at_boundary(key, hp, spec["boundary"]),
                        "f1_macro_cv": rec["cv"]["summary"]["f1_macro"]["mean"],
                        "f1_macro_prueba": rec["test"]["metrics"]["f1_macro"],
                        "flag_kernel_concentrado": rec["flags"].get("flag_kernel_concentrado"),
                        "flag_no_convergio": rec["flags"]["flag_no_convergio"],
                    }
                )
    df = pd.DataFrame(rows)
    out = cfg.path("results_dir") / f"grilla_extendida_seleccion_{stage}.csv"
    df.to_csv(out, index=False)
    per_model = {}
    for key in KERNEL_MODELS:
        sub = df[df["modelo"] == DISPLAY[key]] if len(df) else df
        n = len(sub)
        per_model[key] = {
            "unidades": n,
            "en_borde": int(sub["en_borde"].sum()) if n else 0,
            "proporcion_en_borde": float(sub["en_borde"].mean()) if n else None,
            "elecciones": {
                p: {str(k): int(v) for k, v in Counter(sub[p].astype(str)).items()}
                for p in HYPERPARAMS[key]
            }
            if n
            else {},
        }
    max_share = float(spec["max_share"])
    exceeded = [k for k, v in per_model.items() if (v["proporcion_en_borde"] or 0) > max_share]
    return {
        "etapa": stage,
        "repeticiones": repetitions,
        "umbral": max_share,
        "por_modelo": per_model,
        "supera_umbral": exceeded,
        "fallas": failures,
        "faltantes": missing,
        "pasa": not exceeded and not failures and not missing,
        "csv": str(out),
    }


def imbalance_conditions(cfg: Config) -> list[Condition]:
    return [
        Condition(c["task"], int(c["size"]), float(c["attack_proportion"]))
        for c in cfg["imbalance_analysis"]["conditions"]
    ]


def imbalance_config(cfg: Config) -> Config:
    """Config of the complementary imbalance analysis (P27)."""
    spec = cfg["imbalance_analysis"]
    raw = copy.deepcopy(cfg.raw)
    raw["paths"]["runs_dir"] = spec["runs_dir"]
    raw["execution"]["export_artifacts"] = False
    raw["execution"]["repetitions"] = int(spec["repetitions"])
    raw["class_weighting"] = spec["class_weight"]
    qsvc = raw["models"]["qsvc"]
    reuse = qsvc.get("reuse_cv") or {}
    if reuse.get("enabled"):
        # No weighted scores exist to reuse: the pruned bandwidths are simply dropped.
        dropped = {float(b) for b in reuse["bandwidth"]}
        qsvc["bandwidth"] = [b for b in qsvc["bandwidth"] if float(b) not in dropped]
        qsvc["reuse_cv"] = {**reuse, "enabled": False}
    return config_from_dict(raw, cfg.root)
