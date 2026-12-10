"""The NIDS's simulated stream (contract 5.0.0): `python -m risqit_exp stream` / `make stream`.

Flows of the cleaned pool that the reference experiment never used:

- never a flow of the common test set: excluded by flow_id AND by content (a pool row identical
  in float32 to a test row is dropped too; rule 8 of the preparation already removed them, so
  this is a second, independent check);
- never a flow of any training subsample: every `splits/*.parquet` of every condition and
  repetition (binary and multiclass) is excluded, whatever its task;
- never Infiltración or Heartbleed (no task label, like everywhere else).

What is left is shuffled with seed 42 and, if `stream.rows` is set, truncated to that many flows
(the order is the order the sensor streams them; default 100,000 flows, without touching
config/experiment.yaml). The output has `flow_id`, `family` (the
multiclass label: used by the application ONLY for the live evaluation) and the model attributes,
plus `stream.json` with its SHA-256, the attributes and the counts of every exclusion.

`Destination Port` was removed by the cleaning (atajo documentado: Engelen et al., 2021) and the
MachineLearningCVE CSVs have no protocol column, so the stream carries neither; the interface
says so instead of inventing them.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from risqit_exp.config import Config
from risqit_exp.data import feature_names
from risqit_exp.fingerprint import file_sha256
from risqit_exp.splits import SPLITS_DIR

STREAM_DIR = "data/stream"
DEFAULT_ROWS = 100_000  # ~28 h at 1 flow/s; an optional `stream:` section of the config overrides


class StreamError(RuntimeError):
    pass


def _row_keys(frame: pd.DataFrame, features: list[str]) -> np.ndarray:
    values = np.ascontiguousarray(frame[features].to_numpy(np.float32))
    return np.array([hashlib.sha256(r.tobytes()).hexdigest() for r in values])


def training_flow_ids(processed: Path) -> tuple[set[int], int]:
    files = sorted((processed / SPLITS_DIR).glob("*.parquet"))
    if not files:
        raise StreamError(
            f"No hay particiones en {processed / SPLITS_DIR}: sin ellas no se puede excluir "
            "ninguna submuestra de entrenamiento (make splits)."
        )
    ids: set[int] = set()
    for f in files:
        ids.update(pd.read_parquet(f, columns=["flow_id"])["flow_id"].astype(np.int64).tolist())
    return ids, len(files)


def build_stream(cfg: Config, out_dir: Path | None = None) -> dict[str, Any]:
    processed = cfg.path("processed_dir")
    out_dir = out_dir or (cfg.root / STREAM_DIR)
    spec = cfg.raw.get("stream", {}) or {}
    rows = spec.get("rows", DEFAULT_ROWS)
    seed = int(spec.get("seed", cfg.seed))
    features = feature_names(cfg)

    pool = pd.read_parquet(
        processed / "pool.parquet", columns=["flow_id", "label_multiclass", *features]
    )
    test = pd.read_parquet(processed / "test.parquet", columns=["flow_id", *features])
    counts: dict[str, int] = {"pool": len(pool)}

    labeled = pool["label_multiclass"].notna()
    counts["sin_etiqueta_de_tarea"] = int((~labeled).sum())
    pool = pool[labeled]

    test_ids = set(test["flow_id"].astype(np.int64).tolist())
    by_id = pool["flow_id"].isin(test_ids)
    counts["conjunto_de_prueba_por_flow_id"] = int(by_id.sum())
    pool = pool[~by_id]
    by_content = pd.Series(_row_keys(pool, features)).isin(set(_row_keys(test, features)))
    counts["conjunto_de_prueba_por_contenido"] = int(by_content.sum())
    pool = pool[~by_content.to_numpy()]

    train_ids, n_splits = training_flow_ids(processed)
    in_train = pool["flow_id"].isin(train_ids)
    counts["submuestras_de_entrenamiento"] = int(in_train.sum())
    counts["particiones"] = n_splits
    pool = pool[~in_train]

    order = np.random.default_rng(seed).permutation(len(pool))
    stream = pool.iloc[order]
    if rows is not None:
        stream = stream.iloc[: int(rows)]
    stream = stream.rename(columns={"label_multiclass": "family"})[
        ["flow_id", "family", *features]
    ].reset_index(drop=True)

    # Final, independent checks (never stream the common test set nor a training flow).
    ids = stream["flow_id"].astype(np.int64)
    if ids.isin(test_ids).any() or ids.isin(train_ids).any() or ids.duplicated().any():
        raise StreamError("El tráfico simulado quedó con flujos excluidos: no se escribe.")

    out_dir.mkdir(parents=True, exist_ok=True)
    parquet = out_dir / "stream.parquet"
    stream.to_parquet(parquet, index=False)
    counts["flujos"] = len(stream)
    manifest = {
        "synthetic": False,
        "description": (
            "Flujos del pool depurado de CIC-IDS2017 sin el conjunto de prueba común ni ninguna "
            "submuestra de entrenamiento del experimento de referencia."
        ),
        "seed": seed,
        "rows": len(stream),
        "features": features,
        "family_counts": stream["family"].value_counts().sort_index().to_dict(),
        "excluded": counts,
        "sha256": file_sha256(parquet),
    }
    (out_dir / "stream.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest
