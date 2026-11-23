"""Parity check: the backend's inference (app.registry.inference) against the predictions the
experimental module stored in each real artifact (test_predictions.parquet).

Run locally (needs data/processed/test.parquet and artifacts/, which never enter Docker):
    cd backend && uv run python scripts/check_inference_parity.py [--rows 300]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from app.registry.inference import predict
from app.registry.loader import load_model_obj

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=300)
    parser.add_argument("--pattern", default="*-n4000_p*")
    args = parser.parse_args()
    test = pd.read_parquet(ROOT / "data/processed/test.parquet").set_index("flow_id")
    sample = test.sample(n=args.rows, random_state=42)
    worst = 0.0
    dirs = sorted(d for d in (ROOT / "artifacts").glob("*") if d.is_dir())
    dirs = [d for d in dirs if "n4000" in d.name or "n0250_p05" in d.name]
    for d in dirs:
        manifest = json.loads((d / "manifest.json").read_text())
        obj = load_model_obj(d.parent, d.name, d.name, manifest["artifact"]["model_joblib_sha256"])
        stored = (
            pd.read_parquet(d / "test_predictions.parquet").set_index("flow_id").loc[sample.index]
        )
        out = predict(obj, sample[obj["features"]].to_numpy())
        same = np.array(out.predicted) == stored["y_pred"].to_numpy()
        diff = float(np.max(np.abs(np.array(out.score) - stored["score"].to_numpy())))
        worst = max(worst, diff)
        print(f"{d.name:42s} clases iguales {same.mean():.4f}  max |dif. puntaje| {diff:.2e}")
        if not same.all() or diff > 1e-6:
            print("  DIFERENCIA", file=sys.stderr)
            return 1
    print(f"OK: {len(dirs)} artefactos, {args.rows} flujos cada uno, max dif. {worst:.2e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
