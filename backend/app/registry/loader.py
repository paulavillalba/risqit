"""Loading artifacts: the SHA-256 is verified against the registered value BEFORE joblib.load
(RNF-02). Nothing from an unverified file is ever deserialized."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from app.db.enums import ModelType, Task
from app.registry.manifest import MODEL, PREDICTIONS, file_sha256


class ArtifactIntegrityError(RuntimeError):
    """The file on disk does not match the hash registered in the database."""

    def __init__(self, version: str, file: str, expected: str, actual: str | None):
        super().__init__(f"{version}/{file}: SHA-256 no coincide")
        self.version, self.file, self.expected, self.actual = version, file, expected, actual


@dataclass
class LoadedModel:
    model_id: int
    version: str
    model_type: ModelType
    task: Task
    display_name: str
    score_label: str
    features: list[str]
    model_obj: dict[str, Any]
    predictions: pd.DataFrame  # indexed by flow_id
    inference_ms: float | None  # per-flow inference time of the r = 0 run (manifest)
    # Data fingerprints from the manifest: the common test set must match them (testset.py).
    schema_sha256: str | None = None
    test_content_sha256: str | None = None


class ArtifactMissingError(FileNotFoundError):
    """The file is not on disk at all (an absent or empty mount, a deleted directory). Unlike a
    hash mismatch this is not tampering: it is reported and logged, never audited as a rejection."""

    def __init__(self, version: str, file: str, path: Path):
        super().__init__(f"{version}/{file}: el archivo no existe ({path})")
        self.version, self.file, self.path = version, file, path


# Contract 5.0.0, phase 2: retrained models live in the lab volume, never in /artifacts (read-only).
LAB_PREFIX = "lab:"


def artifact_dir(root: Path, rel: str) -> Path:
    """`rel` under the artifacts root, or under the lab volume when it starts with "lab:"."""
    if rel.startswith(LAB_PREFIX):
        from app.config import get_settings

        lab = Path(get_settings().lab_dir).resolve()
        path = (lab / rel.removeprefix(LAB_PREFIX)).resolve()
        if lab not in path.parents:
            raise ValueError("Ruta de modelo fuera del volumen lab.")
        return path
    return root / rel


def verified_path(root: Path, rel: str, file: str, version: str, expected: str) -> Path:
    path = artifact_dir(root, rel) / file
    if not path.is_file():
        raise ArtifactMissingError(version, file, path)
    actual = file_sha256(path)
    if actual != expected:
        raise ArtifactIntegrityError(version, file, expected, actual)
    return path


def load_model_obj(root: Path, rel: str, version: str, sha256: str) -> dict[str, Any]:
    return joblib.load(verified_path(root, rel, MODEL, version, sha256))


def load(root: Path, row) -> LoadedModel:
    """`row` is an app.db.models.Model; both files are verified before being read."""
    model_obj = load_model_obj(root, row.path, row.version, row.sha256)
    pred_path = verified_path(root, row.path, PREDICTIONS, row.version, row.predictions_sha256)
    predictions = pd.read_parquet(pred_path).set_index("flow_id")
    timing = row.manifest.get("timing", {})
    return LoadedModel(
        model_id=row.id,
        version=row.version,
        model_type=row.model_type,
        task=row.task,
        display_name=row.manifest["display_name"],
        score_label=row.manifest["score_label"],
        features=list(model_obj["features"]),
        model_obj=model_obj,
        predictions=predictions,
        inference_ms=timing.get("inference_per_sample_ms"),
        schema_sha256=row.manifest.get("data", {}).get("schema_sha256"),
        test_content_sha256=row.manifest.get("data", {}).get("test_content_sha256"),
    )
