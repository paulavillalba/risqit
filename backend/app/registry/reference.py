"""The reference experiment's committed results (replanteo 01/12/2026).

`results/referencia/manifiestos.json.gz` holds the manifests of the 112 models of the thesis
experiment (repetition 0), exactly as the experimental module wrote them, without the artifacts
(model.joblib and test_predictions.parquet are large and are not versioned). With it, a fresh
clone shows the reference experiment in the dashboard: the registry registers each model from its
manifest with `artefactoVerificadoModelo = false` (results only). Such a model cannot classify
until its artifact is placed in ./artifacts; the next scan verifies both SHA-256 against the
registered manifest and marks it as verified.

`make reference-snapshot` rebuilds the file from ./artifacts (`python -m app.registry.reference
build ARTIFACTS RESULTS`). Its SHA-256 is recorded in results/referencia/LEEME.md.
"""

import gzip
import json
import sys
from pathlib import Path
from typing import Any

from app.registry.manifest import MANIFEST

SNAPSHOT_DIR = "referencia"
SNAPSHOT = "manifiestos.json.gz"
FORMAT = "risqit-reference/1"


class SnapshotError(ValueError):
    pass


def snapshot_path(results_dir: Path) -> Path:
    return results_dir / SNAPSHOT_DIR / SNAPSHOT


def load(results_dir: Path) -> dict[str, dict[str, Any]]:
    """version_id -> manifest; empty when the snapshot is not there."""
    path = snapshot_path(results_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise SnapshotError(f"resultados de referencia ilegibles ({path.name}): {exc}") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise SnapshotError(f"{path.name} no tiene el formato {FORMAT}")
    manifests = data.get("manifests")
    if not isinstance(manifests, dict):
        raise SnapshotError(f"{path.name} no trae manifiestos")
    return manifests


def build(artifacts_dir: Path, results_dir: Path) -> tuple[Path, int]:
    """Write the snapshot from every artifact folder with a manifest. Deterministic bytes (sorted
    keys, gzip without a timestamp), so rebuilding from the same artifacts changes nothing."""
    manifests = {}
    for folder in sorted(p for p in artifacts_dir.iterdir() if p.is_dir()):
        if (folder / MANIFEST).is_file():
            manifests[folder.name] = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    if not manifests:
        raise SnapshotError(f"{artifacts_dir} no tiene manifiestos")
    payload = json.dumps(
        {"format": FORMAT, "manifests": manifests},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    path = snapshot_path(results_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    return path, len(manifests)


if __name__ == "__main__":  # pragma: no cover - maintenance command (make reference-snapshot)
    if len(sys.argv) != 4 or sys.argv[1] != "build":
        sys.exit("uso: python -m app.registry.reference build ARTIFACTS RESULTS")
    out, n = build(Path(sys.argv[2]), Path(sys.argv[3]))
    print(f"{out}: {n} manifiestos, {out.stat().st_size / 1024:.0f} KiB")
