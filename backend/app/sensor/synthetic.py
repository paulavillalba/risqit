"""A SYNTHETIC simulated stream, for tests and the throwaway e2e stack only (never the thesis).

Values are drawn around the training statistics stored in the model's own StandardScaler
(mean_ and scale_), never from the common test set or the pool, so the models give varied
answers. Labels are random and the manifest says `"synthetic": true`; the interface shows
"tráfico sintético (pruebas)" while it streams.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.registry.manifest import file_sha256
from app.sensor.stream import MANIFEST_FILE, STREAM_FILE

CLASSES = ("Benigno", "DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet")
# Far above any flow_id of the prepared data (a few million rows), so a synthetic flow can never
# share an id with the common test set.
FIRST_FLOW_ID = 9_000_000_000


def scaler_stats(model_obj: dict) -> tuple[np.ndarray, np.ndarray] | None:
    pipeline = model_obj.get("pipeline") if isinstance(model_obj, dict) else None
    for _, step in getattr(pipeline, "steps", []):
        if hasattr(step, "mean_") and hasattr(step, "scale_"):
            return np.asarray(step.mean_, dtype=np.float64), np.asarray(step.scale_, np.float64)
    return None


def write(
    directory: Path,
    features: list[str],
    rows: int,
    *,
    stats: tuple[np.ndarray, np.ndarray] | None = None,
    seed: int = 42,
) -> Path:
    rng = np.random.default_rng(seed)
    z = rng.standard_t(df=3, size=(rows, len(features)))
    if stats is not None:
        mean, scale = stats
        x = mean + z * scale
    else:
        x = z
    frame = pd.DataFrame(x.astype(np.float32), columns=features)
    frame.insert(0, "family", rng.choice(CLASSES, size=rows))
    frame.insert(0, "flow_id", np.arange(FIRST_FLOW_ID, FIRST_FLOW_ID + rows, dtype=np.int64))
    directory.mkdir(parents=True, exist_ok=True)
    parquet = directory / STREAM_FILE
    frame.to_parquet(parquet, index=False)
    manifest = {
        "synthetic": True,
        "description": "Tráfico SINTÉTICO para pruebas: no es CIC-IDS2017.",
        "rows": rows,
        "seed": seed,
        "features": list(features),
        "sha256": file_sha256(parquet),
    }
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    return parquet
