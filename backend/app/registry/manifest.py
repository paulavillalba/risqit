"""Reading artifact manifests written by the experimental module (risqit-run/1).

The backend never imports risqit_exp: it relies only on the manifest keys and on the joblib
dict format ("risqit-model/1"), both documented in experiment/risqit_exp/export.py and run.py.
"""

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.db.enums import ModelType, Task

MANIFEST = "manifest.json"
MODEL = "model.joblib"
PREDICTIONS = "test_predictions.parquet"

REQUIRED_KEYS = (
    "version_id",
    "algorithm",
    "display_name",
    "role",
    "score_label",
    "task",
    "condition",
    "data",
    "cv",
    "test",
    "timing",
    "artifact",
)
TASKS = {"binary": Task.BINARY, "multiclass": Task.MULTICLASS}


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class ManifestInfo:
    version: str
    model_type: ModelType
    task: Task
    size: int
    attack_proportion: Decimal
    display_name: str
    score_label: str
    features: list[str]
    model_sha256: str
    predictions_sha256: str
    raw: dict[str, Any]


def file_sha256(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def read_manifest(artifact_dir: Path) -> ManifestInfo:
    try:
        raw = json.loads((artifact_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"manifiesto ilegible: {exc}") from exc
    return parse_manifest(raw, artifact_dir.name)


def parse_manifest(raw: Any, folder_name: str) -> ManifestInfo:
    """Validate a manifest already read (from an artifact folder or from the reference results
    snapshot, results/referencia/); `folder_name` must match its version_id."""
    if not isinstance(raw, dict):
        raise ManifestError("el manifiesto no es un objeto JSON")
    missing = [k for k in REQUIRED_KEYS if k not in raw]
    if missing:
        raise ManifestError(f"faltan claves en el manifiesto: {missing}")
    if raw["version_id"] != folder_name:
        raise ManifestError("version_id no coincide con el nombre de la carpeta")
    try:
        cond = raw["condition"]
        info = ManifestInfo(
            version=raw["version_id"],
            model_type=ModelType(raw["algorithm"]),
            task=TASKS[raw["task"]],
            size=int(cond["size"]),
            attack_proportion=Decimal(str(cond["attack_proportion"])).quantize(Decimal("0.01")),
            display_name=str(raw["display_name"]),
            score_label=str(raw["score_label"]),
            features=[str(f) for f in raw["data"]["features"]],
            model_sha256=str(raw["artifact"]["model_joblib_sha256"]).lower(),
            predictions_sha256=str(raw["artifact"]["test_predictions_sha256"]).lower(),
            raw=raw,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ManifestError(f"manifiesto inválido: {exc!r}") from exc
    if not info.features:
        raise ManifestError("el manifiesto no lista atributos")
    return info


def condition_id(task: Task, size: int, attack_proportion: Decimal) -> str:
    """Experiment condition id, e.g. binary_n0250_p05."""
    prefix = "binary" if task == Task.BINARY else "multiclass"
    return f"{prefix}_n{size:04d}_p{int(round(attack_proportion * 100)):02d}"
