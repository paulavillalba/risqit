"""Train and evaluate every model for one (condition, repetition) unit.

Builds the full result record of each model (metrics, CV, timings, convergence, flags,
clipping, importance, provenance) plus its test predictions. Writing to disk is done by
risqit_exp.export; scheduling and resuming by risqit_exp.harness.
"""

from __future__ import annotations

import copy
import hashlib
import json
import platform
import sys
import time
from dataclasses import dataclass
from importlib.metadata import version
from typing import Any

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier

from risqit_exp.config import Condition, Config
from risqit_exp.cv import Fold, build_folds
from risqit_exp.data import ConditionData
from risqit_exp.importance import permutation_importances
from risqit_exp.metrics import classification_metrics, cv_summary, pr_curve, recall_by_family
from risqit_exp.models import COMPARED, CONTROLS, MODELS
from risqit_exp.pipeline import clipping_stats, pipeline_from_config
from risqit_exp.splits import repetition_seed

RECORD_FORMAT = "risqit-run/1"
LIBRARIES = (
    "numpy",
    "scipy",
    "pandas",
    "pyarrow",
    "joblib",
    "scikit-learn",
    "xgboost-cpu",
    "qiskit",
    "qiskit-machine-learning",
)
# Sections that do not change how a grid model is trained (paths, parallelism, smoke
# selection, and the separate full-pool reference run of task 2.9).
_NOT_HASHED = (
    "paths",
    "execution",
    "smoke",
    "reference",
    "kernel_grid_check",  # stopping rule, does not change how a model is trained
    "imbalance_analysis",  # definition of a separate run; its weighting is hashed via
    # the top-level `class_weighting` key that the derived config sets
)


def config_sha256(cfg: Config) -> str:
    """Hash of everything that changes how a given condition is trained.

    The grid definition (which sizes/proportions exist) is excluded: the condition id
    already encodes size and proportion, so adding a condition must not change the
    version id of models already trained. Only each task's attack allocation is kept.
    """
    relevant = {k: v for k, v in cfg.raw.items() if k not in _NOT_HASHED}
    relevant["tasks"] = {
        t: {"attack_allocation": s["attack_allocation"]} for t, s in cfg.raw["tasks"].items()
    }
    return hashlib.sha256(json.dumps(relevant, sort_keys=True).encode()).hexdigest()


def version_id(model_key: str, condition: Condition, cfg: Config) -> str:
    return f"{model_key}-{condition.id}-{config_sha256(cfg)[:8]}"


def environment() -> dict:
    cpu = platform.processor()
    try:
        with open("/proc/cpuinfo") as fh:
            cpu = next(ln.split(":", 1)[1].strip() for ln in fh if ln.startswith("model name"))
    except (OSError, StopIteration):
        pass
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu": cpu,
        "libraries": {lib: version(lib) for lib in LIBRARIES},
    }


@dataclass
class UnitContext:
    """Everything shared by the models of one unit (fitted once, same for all)."""

    cfg: Config
    data: ConditionData
    repetition: int
    folds: list[Fold]
    pipeline: Any  # final pipeline fitted on the whole subsample
    z: np.ndarray
    z_test: np.ndarray
    pipeline_cv_s: float
    pipeline_final_s: float
    transform_test_s: float
    clipping: dict
    partition: dict  # fingerprints of the subsample and folds
    provenance: dict  # fingerprints of the prepared data


def build_context(
    cfg: Config, data: ConditionData, repetition: int, partition: dict, provenance: dict
) -> UnitContext:
    folds = build_folds(data.x, data.y, data.folds, cfg)
    t0 = time.perf_counter()
    pipe = pipeline_from_config(cfg)
    z = pipe.fit_transform(data.x)
    t_final = time.perf_counter() - t0
    t0 = time.perf_counter()
    z_test = pipe.transform(data.x_test)
    t_test = time.perf_counter() - t0
    clipping = {
        "validation_folds": [{"fold": f.k, **f.clipping} for f in folds],
        "test": clipping_stats(pipe, data.x_test),
    }
    return UnitContext(
        cfg,
        data,
        repetition,
        folds,
        pipe,
        z,
        z_test,
        sum(f.pipeline_s for f in folds),
        t_final,
        t_test,
        clipping,
        partition,
        provenance,
    )


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, np.generic):
        return obj.item()
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj


def _test_section(ctx: UnitContext, y_pred, score_attack) -> dict:
    data = ctx.data
    out = {"metrics": classification_metrics(data.y_test, y_pred, data.classes)}
    if data.condition.task == "binary":
        out["recall_by_family"] = recall_by_family(y_pred, data.family_test)
        if score_attack is not None:
            out["pr_curve"] = pr_curve(data.y_test, score_attack)
    return out


def reuse_enabled(cfg: Config) -> bool:
    reuse = cfg["models"]["qsvc"].get("reuse_cv") or {}
    return bool(reuse.get("enabled"))


def stored_cv_table(cfg: Config, cond, repetition: int, partition: dict) -> list[dict]:
    """Candidate table of the same unit in the archived original grid (pruning rule P26).

    Reusing scores is only valid on exactly the same subsample and folds: a missing record
    or a different fingerprint is an error, never a silent fallback.
    """
    path = cfg.path("original_kernel_runs") / cond.id / f"r{repetition}" / "qsvc" / "result.json"
    record = json.loads(path.read_text())
    stored = record["data"]["partition"]
    for key in ("sample_sha256", "folds_sha256"):
        if stored[key] != partition[key]:
            raise ValueError(f"{path}: {key} no coincide con la unidad actual")
    old, new = record["config"], cfg.raw
    same = {
        "pipeline": old["pipeline"] == new["pipeline"],
        "cv": old["cv"] == new["cv"],
        "seed": old["seed"] == new["seed"],
        "qsvc.feature_map": old["models"]["qsvc"]["feature_map"]
        == new["models"]["qsvc"]["feature_map"],
        "qsvc.max_iter": old["models"]["qsvc"]["max_iter"] == new["models"]["qsvc"]["max_iter"],
        "class_weighting": old.get("class_weighting") == new.get("class_weighting"),
    }
    if not all(same.values()):
        raise ValueError(
            f"{path}: configuración distinta en {[k for k, v in same.items() if not v]}"
        )
    return record["cv"]["candidates"]


def run_model(ctx: UnitContext, key: str) -> tuple[dict, pd.DataFrame, dict]:
    """Returns (record, test predictions, joblib-ready model dict)."""
    cfg, data, model = ctx.cfg, ctx.data, MODELS[key]
    extra = {}
    if key == "qsvc" and reuse_enabled(cfg):
        extra["stored_cv"] = stored_cv_table(cfg, data.condition, ctx.repetition, ctx.partition)
    search = model.search(ctx.folds, data.classes, cfg, **extra)
    final = model.fit_final(ctx.z, data.y, search.best_params, data.classes, cfg)
    pred = model.predict(final.payload, ctx.z_test)

    fold_metrics = [
        classification_metrics(f.y_val, p, data.classes)
        for f, p in zip(ctx.folds, search.best_fold_preds, strict=True)
    ]
    importance = None
    importance_s = 0.0
    if key in cfg["permutation_importance"]["models"]:
        importance = permutation_importances(
            ctx.pipeline, model, final.payload, data.x_test, data.y_test, data.features, cfg
        )
        importance_s = importance["seconds"]
    flags = {
        "flag_no_convergio": bool(search.convergence.get("flag_no_convergio", False))
        or bool(final.info.get("no_convergio", False)),
    }
    if key == "qsvc":
        flags["flag_kernel_concentrado"] = bool(final.info["flag_kernel_concentrado"])
    n_test = len(data.y_test)
    infer_s = ctx.transform_test_s + pred.predict_s + (pred.kernel_s or 0.0)
    cond = data.condition
    record = {
        "format": RECORD_FORMAT,
        "version_id": version_id(key, cond, cfg),
        "algorithm": key,
        "display_name": model.DISPLAY,
        "role": "control" if key in CONTROLS else "compared",
        "score_label": model.SCORE_LABEL,
        "task": cond.task,
        "condition": {
            "id": cond.id,
            "size": cond.size,
            "attack_proportion": cond.attack_proportion,
        },
        "repetition": ctx.repetition,
        "seeds": {
            "base": cfg.seed,
            "subsample_and_folds": repetition_seed(cfg, ctx.repetition),
            "models": cfg.seed,
        },
        "config": copy.deepcopy(cfg.raw),
        "config_sha256": config_sha256(cfg),
        "data": {
            **ctx.provenance,
            "features": data.features,
            "n_features": len(data.features),
            "classes": list(data.classes),
            "train_class_counts": {c: int((data.y == c).sum()) for c in data.classes},
            "test_class_counts": {c: int((data.y_test == c).sum()) for c in data.classes},
            "partition": ctx.partition,
        },
        "class_weighting": cfg.raw.get("class_weighting") or "ninguna",
        "hyperparameters": search.best_params,
        "cv": {
            "selection": "F1 macro medio de validación; empate → primero de la grilla (P21)",
            "candidates": search.table,
            "folds": [
                {"fold": f.k, "metrics": m, **info}
                for f, m, info in zip(ctx.folds, fold_metrics, search.fold_info, strict=True)
            ],
            "summary": cv_summary(fold_metrics),
        },
        "test": _test_section(ctx, pred.y_pred, pred.score_attack),
        "timing": {
            "pipeline_cv_s (compartido)": ctx.pipeline_cv_s,
            "cv_search_s": search.cv_s,
            "cv_kernel_s": search.kernel_s,
            "pipeline_final_s (compartido)": ctx.pipeline_final_s,
            "train_s": final.train_s,
            "train_kernel_s": final.kernel_s,
            "inference_test_s": infer_s,
            "inference_kernel_s": pred.kernel_s,
            "inference_per_sample_ms": 1000 * infer_s / n_test,
            "permutation_importance_s": importance_s,
            "n_jobs": int(cfg["execution"]["n_jobs"]),
            "threads_per_model": int(cfg["execution"]["threads_per_model"]),
        },
        "convergence": search.convergence,
        "final_fit": {k: v for k, v in final.info.items() if k != "circuit"},
        "flags": flags,
        "clipping": ctx.clipping,
        "importance": importance,
        "environment": environment(),
    }
    if key == "qsvc":
        record["circuit"] = final.info["circuit"]
    predictions = pd.DataFrame(
        {
            "flow_id": data.flow_id_test,
            "family": data.family_test,
            "y_true": data.y_test,
            "y_pred": pred.y_pred,
            "score": pred.score,
        }
    )
    if pred.score_attack is not None:
        predictions["score_attack"] = pred.score_attack
    model_obj = {
        "format": "risqit-model/1",
        "algorithm": key,
        "task": cond.task,
        "classes": list(data.classes),
        "features": data.features,
        "pipeline": ctx.pipeline,
        "model": final.payload,
    }
    return _jsonable(record), predictions, model_obj


def run_baselines(ctx: UnitContext) -> dict:
    """DummyClassifier baselines (P20): test metrics only, no artifact."""
    data, cfg = ctx.data, ctx.cfg
    out = {
        "format": RECORD_FORMAT,
        "kind": "linea_base",
        "task": data.condition.task,
        "condition": data.condition.id,
        "repetition": ctx.repetition,
        "seed": repetition_seed(cfg, ctx.repetition),
        "baselines": {},
    }
    for strategy in ("most_frequent", "stratified"):
        # Seed 42 + r like the rest of the repetition (only "stratified" uses it).
        seed = repetition_seed(cfg, ctx.repetition)
        dummy = DummyClassifier(strategy=strategy, random_state=seed).fit(data.x, data.y)
        y_pred = dummy.predict(data.x_test)
        out["baselines"][strategy] = _test_section(ctx, y_pred, None)
    return _jsonable(out)


ALL_MODELS = (*COMPARED, *CONTROLS)
