"""Load prepared data for training: features, subsample rows and the common test set."""

from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from risqit_exp.config import Condition, Config
from risqit_exp.labels import MULTICLASS_CLASSES
from risqit_exp.splits import load_condition_split, task_classes, task_label


@dataclass
class ConditionData:
    condition: Condition
    features: list[str]
    classes: tuple[str, ...]
    x: np.ndarray  # raw features (float32), subsample
    y: np.ndarray  # task labels (str), subsample
    folds: np.ndarray  # validation fold index per subsample row
    flow_id: np.ndarray
    x_test: np.ndarray
    y_test: np.ndarray
    family_test: np.ndarray
    flow_id_test: np.ndarray


def feature_names(cfg: Config) -> list[str]:
    schema = json.loads((cfg.path("processed_dir") / "schema.json").read_text())
    return [f["name"] for f in schema["features"]]


def load_pool(cfg: Config, features: list[str]) -> pd.DataFrame:
    return pd.read_parquet(
        cfg.path("processed_dir") / "pool.parquet", columns=["flow_id", *features]
    )


def load_test(cfg: Config, features: list[str]) -> pd.DataFrame:
    """Common test rows evaluated by both tasks (benign + the 6 attack families)."""
    test = pd.read_parquet(
        cfg.path("processed_dir") / "test.parquet", columns=["flow_id", "family", *features]
    )
    return test[test["family"].isin(MULTICLASS_CLASSES)].reset_index(drop=True)


def condition_data(
    cfg: Config,
    condition: Condition,
    pool: pd.DataFrame,
    test: pd.DataFrame,
    features: list[str],
    split: pd.DataFrame | None = None,
    repetition: int = 0,
) -> ConditionData:
    split = load_condition_split(cfg, condition, repetition) if split is None else split
    sample = split.merge(pool, on="flow_id", how="left", validate="one_to_one")
    if sample[features].isna().any().any():
        raise ValueError(f"{condition.id}: flow_id de la partición ausente en el pool")
    return ConditionData(
        condition=condition,
        features=features,
        classes=task_classes(condition.task),
        x=sample[features].to_numpy(np.float32),
        y=sample["label"].to_numpy(str),
        folds=sample["fold"].to_numpy(),
        flow_id=sample["flow_id"].to_numpy(),
        x_test=test[features].to_numpy(np.float32),
        y_test=task_label(condition.task, test["family"]).to_numpy(str),
        family_test=test["family"].to_numpy(str),
        flow_id_test=test["flow_id"].to_numpy(),
    )
