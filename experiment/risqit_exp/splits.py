"""Task 1.6: per-condition subsamples, viability check and stratified CV folds.

For each condition the training subsample is drawn from the pool (never from the test
set) with integer quotas per stratum, then split into stratified folds. Everything is
deterministic: the RNG of each condition derives from the global seed and the condition id.
"""

from __future__ import annotations

import json
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from risqit_exp.allocation import largest_remainder
from risqit_exp.config import Condition, Config, expand_grid
from risqit_exp.fingerprint import file_sha256, ids_fingerprint
from risqit_exp.labels import (
    ATTACK,
    BENIGN,
    MULTICLASS_CLASSES,
    MULTICLASS_FAMILIES,
)

ALLOCATIONS = ("equal",)
SPLITS_DIR = "splits"


@dataclass
class ConditionSplit:
    condition: Condition
    status: str  # "ok" | "inviable"
    reason: str = ""
    family_quotas: dict[str, int] = field(default_factory=dict)
    class_counts: dict[str, int] = field(default_factory=dict)
    frame: pd.DataFrame | None = None  # flow_id, family, label, fold

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def condition_rng(seed: int, condition: Condition) -> np.random.Generator:
    """Independent, reproducible stream per condition (global seed + stable id hash)."""
    key = zlib.crc32(condition.id.encode())
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(key,)))


def family_quotas(
    condition: Condition, pool_family_counts: dict[str, int], attack_allocation: str
) -> dict[str, int]:
    """Integer number of rows to draw from each family (P5; P4 superseded on 17/11).

    benign vs attack: largest remainder of (1 - p, p) over the condition size.
    attack split ("equal", both tasks): equal parts among the 6 attack families, so the
    binary training data covers the same families the test set evaluates.
    """
    if attack_allocation not in ALLOCATIONS:
        raise ValueError(f"attack_allocation desconocido: {attack_allocation!r}")
    n, p = condition.size, condition.attack_proportion
    top = largest_remainder(n, {BENIGN: 1 - p, ATTACK: p})
    attack = largest_remainder(top[ATTACK], dict.fromkeys(MULTICLASS_FAMILIES, 1))
    quotas = {BENIGN: top[BENIGN], **attack}
    return {f: q for f, q in quotas.items() if q > 0}


def task_label(task: str, family: pd.Series) -> pd.Series:
    if task == "binary":
        return family.where(family == BENIGN, ATTACK)
    return family  # multiclass: benign + 6 families


def task_classes(task: str) -> tuple[str, ...]:
    return (BENIGN, ATTACK) if task == "binary" else MULTICLASS_CLASSES


def make_condition_split(
    pool: pd.DataFrame,
    condition: Condition,
    seed: int,
    attack_allocation: str,
    n_splits: int,
    min_per_class: int,
) -> ConditionSplit:
    """Subsample + viability + folds for one condition. `pool` needs flow_id and family."""
    fam_counts = pool["family"].value_counts().to_dict()
    quotas = family_quotas(condition, fam_counts, attack_allocation)

    # Viability (checked before sampling or training): availability and >= min per class.
    short = {f: (q, fam_counts.get(f, 0)) for f, q in quotas.items() if q > fam_counts.get(f, 0)}
    if short:
        detail = ", ".join(f"{f}: se piden {q}, hay {have}" for f, (q, have) in short.items())
        return ConditionSplit(condition, "inviable", f"Pool insuficiente ({detail})", quotas)
    per_class: dict[str, int] = {}
    for fam, q in quotas.items():
        cls = task_label(condition.task, pd.Series([fam])).iloc[0]
        per_class[cls] = per_class.get(cls, 0) + q
    per_class = {c: per_class.get(c, 0) for c in task_classes(condition.task)}
    low = {c: k for c, k in per_class.items() if k < min_per_class}
    if low:
        detail = ", ".join(f"{c}: {k}" for c, k in low.items())
        reason = f"Clases con menos de {min_per_class} muestras ({detail})"
        return ConditionSplit(condition, "inviable", reason, quotas, per_class)

    rng = condition_rng(seed, condition)
    chosen = []
    for fam, q in quotas.items():  # quotas keep a fixed family order -> deterministic draws
        ids = np.sort(pool.loc[pool["family"] == fam, "flow_id"].to_numpy())
        chosen.append(rng.choice(ids, size=q, replace=False))
    ids = np.sort(np.concatenate(chosen))
    sample = (
        pool.loc[pool["flow_id"].isin(ids), ["flow_id", "family"]]
        .sort_values("flow_id")
        .reset_index(drop=True)
    )
    sample["label"] = task_label(condition.task, sample["family"])

    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    fold = np.full(len(sample), -1, dtype=np.int8)
    for k, (_, val_idx) in enumerate(skf.split(np.zeros(len(sample)), sample["label"])):
        fold[val_idx] = k
    sample["fold"] = fold
    return ConditionSplit(condition, "ok", "", quotas, per_class, sample)


def split_fingerprints(sample: pd.DataFrame, n_splits: int) -> dict[str, Any]:
    folds = {
        str(k): ids_fingerprint(sample.loc[sample["fold"] == k, "flow_id"].to_numpy())
        for k in range(n_splits)
    }
    return {"sample_sha256": ids_fingerprint(sample["flow_id"].to_numpy()), "folds_sha256": folds}


def unit_id(condition: Condition, repetition: int) -> str:
    """Identifier of one (condition, repetition) unit, e.g. binary_n0250_p50__r0."""
    return f"{condition.id}__r{repetition}"


def repetition_seed(cfg: Config, repetition: int) -> int:
    """Seed for subsampling and folds of repetition r (P24): base seed + r."""
    return cfg.seed + int(repetition)


def n_repetitions(cfg: Config) -> int:
    return int(cfg["execution"]["repetitions"])


def generate_splits(
    cfg: Config,
    conditions: list[Condition] | None = None,
    pool: pd.DataFrame | None = None,
    repetitions: int | None = None,
) -> dict[str, Any]:
    """Write splits/<condition>__r<r>.parquet for every unit and splits/index.json.

    Units already in the index are kept (the index accumulates, e.g. smoke then grid).
    """
    processed = cfg.path("processed_dir")
    out = processed / SPLITS_DIR
    out.mkdir(parents=True, exist_ok=True)
    if pool is None:
        pool = pd.read_parquet(processed / "pool.parquet", columns=["flow_id", "family"])
    conditions = conditions if conditions is not None else expand_grid(cfg)
    repetitions = n_repetitions(cfg) if repetitions is None else repetitions
    n_splits = int(cfg["cv"]["n_splits"])
    min_per_class = int(cfg["viability"]["min_per_class"])
    prepared = processed / "fingerprints.json"
    index_path = out / "index.json"
    previous = json.loads(index_path.read_text())["units"] if index_path.exists() else {}
    index: dict[str, Any] = {
        "base_seed": cfg.seed,
        "n_splits": n_splits,
        "min_per_class": min_per_class,
        "pool_content_sha256": (
            json.loads(prepared.read_text())["pool"]["content_sha256"]
            if prepared.exists()
            else None
        ),
        "units": dict(previous),
    }
    for cond in conditions:
        alloc = cfg["tasks"][cond.task]["attack_allocation"]
        for r in range(repetitions):
            seed = repetition_seed(cfg, r)
            split = make_condition_split(pool, cond, seed, alloc, n_splits, min_per_class)
            entry: dict[str, Any] = {
                "condition": cond.id,
                "task": cond.task,
                "size": cond.size,
                "attack_proportion": cond.attack_proportion,
                "repetition": r,
                "seed": seed,
                "status": split.status,
                "reason": split.reason,
                "family_quotas": split.family_quotas,
                "class_counts": split.class_counts,
            }
            if split.ok:
                path = out / f"{unit_id(cond, r)}.parquet"
                split.frame.to_parquet(path, index=False)
                entry |= split_fingerprints(split.frame, n_splits)
                entry["file_sha256"] = file_sha256(path)
            index["units"][unit_id(cond, r)] = entry
    index["units"] = dict(sorted(index["units"].items()))
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    return index


def load_condition_split(cfg: Config, condition: Condition, repetition: int = 0) -> pd.DataFrame:
    path = cfg.path("processed_dir") / SPLITS_DIR / f"{unit_id(condition, repetition)}.parquet"
    return pd.read_parquet(path)


def splits_dir(cfg: Config) -> Path:
    return cfg.path("processed_dir") / SPLITS_DIR
