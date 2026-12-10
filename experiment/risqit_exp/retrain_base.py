"""Training base of the NIDS's retraining (contract 5.0.0, phase 2, item 9): `python -m risqit_exp
retrain-base` / `make retrain-base`.

For every multiclass condition, the reference training subsample of repetition 0 (exactly the
rows the reference models were trained with: `splits/multiclass_*__r0.parquet` joined with the
pool) is written to `data/retrain/<condition>.parquet` with `flow_id`, `label` and the model
attributes, plus `data/retrain/retrain.json` with each file's SHA-256 and counts. The trainer adds
the flows of the alerts with a verdict to it. Never a flow of the common test set: checked by
flow_id and by identical float32 content (rule 8 of the preparation already guarantees it; this is
an independent check), and the file is not written otherwise.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from risqit_exp.config import Config
from risqit_exp.data import feature_names
from risqit_exp.fingerprint import file_sha256
from risqit_exp.splits import SPLITS_DIR
from risqit_exp.stream import _row_keys

RETRAIN_DIR = "data/retrain"
_UNIT = re.compile(r"^multiclass_n(\d{4})_p(\d{2})__r0$")


class RetrainBaseError(RuntimeError):
    pass


def build_retrain_base(cfg: Config, out_dir: Path | None = None) -> dict[str, Any]:
    processed = cfg.path("processed_dir")
    out_dir = out_dir or (cfg.root / RETRAIN_DIR)
    features = feature_names(cfg)
    units = sorted(
        (m, f) for f in (processed / SPLITS_DIR).glob("*.parquet") if (m := _UNIT.match(f.stem))
    )
    if not units:
        raise RetrainBaseError(
            f"No hay particiones multiclase de la repetición 0 en {processed / SPLITS_DIR} "
            "(make splits)."
        )
    pool = pd.read_parquet(processed / "pool.parquet", columns=["flow_id", *features])
    test = pd.read_parquet(processed / "test.parquet", columns=["flow_id", *features])
    test_ids = set(test["flow_id"].astype(np.int64).tolist())
    test_keys = set(_row_keys(test, features))
    out_dir.mkdir(parents=True, exist_ok=True)
    index: dict[str, Any] = {"synthetic": False, "features": features, "conditions": {}}
    for match, path in units:
        split = pd.read_parquet(path, columns=["flow_id", "label"])
        base = split.merge(pool, on="flow_id", how="left", validate="one_to_one")
        if base[features].isna().any().any():
            raise RetrainBaseError(f"{path.stem}: flow_id de la partición ausente en el pool")
        ids = base["flow_id"].astype(np.int64)
        if ids.isin(test_ids).any() or pd.Series(_row_keys(base, features)).isin(test_keys).any():
            raise RetrainBaseError(f"{path.stem}: comparte flujos con el conjunto de prueba común")
        base = base[["flow_id", "label", *features]]
        name = path.stem.removesuffix("__r0")
        target = out_dir / f"{name}.parquet"
        base.to_parquet(target, index=False)
        index["conditions"][name] = {
            "size": int(match.group(1)),
            "attack_proportion": int(match.group(2)) / 100,
            "repetition": 0,
            "rows": len(base),
            "class_counts": base["label"].value_counts().sort_index().to_dict(),
            "sha256": file_sha256(target),
        }
    (out_dir / "retrain.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return index
