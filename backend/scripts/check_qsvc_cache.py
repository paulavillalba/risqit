"""QSVC kernel cache: equivalence and latency on the REAL artifacts (local; needs data/).

For each QSVC artifact: build the support-vector statevector cache once, then classify real
test flows ONE AT A TIME (as the worker does) and require the same class and EXACTLY the same
score as the predictions the experiment stored. Prints build time and per-flow latency.
    cd backend && uv run python scripts/check_qsvc_cache.py [--rows 200] [--all]
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from app.registry.inference import QuantumKernelCache, predict
from app.registry.loader import load_model_obj

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=200)
    parser.add_argument("--all", action="store_true", help="all 28 QSVC artifacts")
    args = parser.parse_args()
    test = pd.read_parquet(ROOT / "data/processed/test.parquet").set_index("flow_id")
    sample = test.sample(n=args.rows, random_state=7)
    dirs = sorted((ROOT / "artifacts").glob("qsvc-*"))
    if not args.all:
        dirs = [d for d in dirs if "n4000" in d.name or "n0250_p05" in d.name]
    latencies = []
    for d in dirs:
        manifest = json.loads((d / "manifest.json").read_text())
        obj = load_model_obj(d.parent, d.name, d.name, manifest["artifact"]["model_joblib_sha256"])
        t0 = time.perf_counter()
        cache = QuantumKernelCache(obj["model"])
        build_s = time.perf_counter() - t0
        stored = pd.read_parquet(d / "test_predictions.parquet").set_index("flow_id")
        x = sample[obj["features"]].to_numpy()
        preds, scores, times = [], [], []
        for row in x:
            t0 = time.perf_counter()
            out = predict(obj, row.reshape(1, -1), kernel_cache=cache)
            times.append((time.perf_counter() - t0) * 1000)
            preds.append(out.predicted[0])
            scores.append(out.score[0])
        ref = stored.loc[sample.index]
        same = float(np.mean(np.array(preds) == ref["y_pred"].to_numpy()))
        diff = float(np.max(np.abs(np.array(scores) - ref["score"].to_numpy())))
        latencies += times
        n_sv = len(obj["model"]["svc"].support_)
        print(
            f"{d.name:36s} vectores soporte {n_sv:5d} | caché {build_s:5.1f} s | "
            f"por flujo {np.mean(times):6.2f} ms (máx {np.max(times):6.2f}) | "
            f"clases iguales {same:.4f} | máx |dif| {diff:.1e}"
        )
        if same < 1 or diff != 0.0:
            print("  DIFERENCIA", file=sys.stderr)
            return 1
    print(
        f"OK: {len(dirs)} artefactos × {args.rows} flujos; latencia media "
        f"{np.mean(latencies):.2f} ms, p95 {np.percentile(latencies, 95):.2f} ms"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
