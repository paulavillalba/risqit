"""Writing results (task 2.6). Every write is atomic: files go to a temporary directory that
is renamed into place, so an interrupted run never leaves a half-written result behind.

runs/<condition>/r<r>/<model>/{result.json, test_predictions.parquet}   every repetition
artifacts/<version_id>/{model.joblib, manifest.json, test_predictions.parquet}   r = 0 only
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

import joblib
import pandas as pd

from risqit_exp.fingerprint import file_sha256

RESULT = "result.json"
PREDICTIONS = "test_predictions.parquet"
MODEL = "model.joblib"
MANIFEST = "manifest.json"

# Keys every manifest must contain (checked by the tests and by the backend registry).
MANIFEST_KEYS = (
    "format",
    "version_id",
    "algorithm",
    "display_name",
    "role",
    "score_label",
    "task",
    "condition",
    "repetition",
    "seeds",
    "config",
    "config_sha256",
    "data",
    "hyperparameters",
    "cv",
    "test",
    "timing",
    "convergence",
    "flags",
    "clipping",
    "importance",
    "environment",
    "artifact",
)


def _dump_json(obj: dict, path: Path) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def _atomic_dir(final: Path, fill) -> None:
    """Create `final` by filling a sibling temp dir and renaming it (replaces old content)."""
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".{final.name}.", dir=final.parent))
    try:
        fill(tmp)
        # mkdtemp creates 0700; the service containers read artifacts as another user (RNF-05).
        os.chmod(tmp, 0o755)
        for child in tmp.iterdir():
            os.chmod(child, 0o644)
        if final.exists():
            shutil.rmtree(final)
        os.replace(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def write_run(model_dir: Path, record: dict, predictions: pd.DataFrame) -> None:
    def fill(tmp: Path) -> None:
        predictions.to_parquet(tmp / PREDICTIONS, index=False)
        _dump_json(record, tmp / RESULT)  # last: its presence marks the run as complete

    _atomic_dir(model_dir, fill)


def write_artifact(artifacts_dir: Path, record: dict, predictions: pd.DataFrame, model_obj) -> Path:
    final = artifacts_dir / record["version_id"]

    def fill(tmp: Path) -> None:
        joblib.dump(model_obj, tmp / MODEL)
        predictions.to_parquet(tmp / PREDICTIONS, index=False)
        manifest = dict(record)
        manifest["artifact"] = {
            "model_joblib_sha256": file_sha256(tmp / MODEL),
            "test_predictions_sha256": file_sha256(tmp / PREDICTIONS),
            "files": [MODEL, MANIFEST, PREDICTIONS],
        }
        _dump_json(manifest, tmp / MANIFEST)

    _atomic_dir(final, fill)
    return final


def verify_artifact(artifact_dir: Path) -> bool:
    """True only if model.joblib still matches the SHA-256 recorded in its manifest."""
    manifest = json.loads((artifact_dir / MANIFEST).read_text())
    return file_sha256(artifact_dir / MODEL) == manifest["artifact"]["model_joblib_sha256"]


def write_json_atomic(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    _dump_json(obj, tmp)
    os.replace(tmp, path)
