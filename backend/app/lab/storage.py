"""Files of the lab volume. Paths are built ONLY from integer ids (never from a user-supplied
name), so path traversal is impossible by construction; `resolve` double-checks it anyway.
Every file is written atomically (temp file + rename) and registered with its SHA-256, which is
verified before it is read."""

import os
import tempfile
import uuid
from pathlib import Path

import pandas as pd

from app.config import get_settings
from app.registry.manifest import file_sha256


class LabIntegrityError(RuntimeError):
    pass


def root() -> Path:
    return Path(get_settings().lab_dir)


def dataset_path(dataset_id: int) -> str:
    return f"conjuntos/{int(dataset_id)}.parquet"


def model_path(model_id: int) -> str:
    return f"modelos/{int(model_id)}/model.joblib"


def result_path(job_id: int) -> str:
    return f"resultados/{int(job_id)}.parquet"


def resolve(rel: str) -> Path:
    base = root().resolve()
    path = (base / rel).resolve()
    if base not in path.parents:
        raise ValueError("ruta fuera del volumen del laboratorio")
    return path


def staging_path(suffix: str) -> Path:
    tmp = root() / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    return tmp / f"{uuid.uuid4().hex}{suffix}"


def write_parquet_staged(frame: pd.DataFrame) -> tuple[Path, str]:
    path = staging_path(".parquet")
    frame.to_parquet(path, index=False)
    return path, file_sha256(path)


def place(staged: Path, rel: str) -> None:
    final = resolve(rel)
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staged, final)


def write_bytes_atomic(rel: str, data: bytes) -> str:
    final = resolve(rel)
    final.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=final.parent, prefix=".tmp-")
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(tmp, final)
    return file_sha256(final)


def verified(rel: str, expected: str) -> Path:
    path = resolve(rel)
    if not path.is_file() or file_sha256(path) != expected:
        raise LabIntegrityError(f"{rel}: el archivo falta o su SHA-256 no coincide")
    return path


def read_parquet(rel: str, expected: str) -> pd.DataFrame:
    return pd.read_parquet(verified(rel, expected))


def remove(rel: str | None) -> None:
    if not rel:
        return
    path = resolve(rel)
    path.unlink(missing_ok=True)
    if path.parent != root().resolve() and path.parent.is_dir() and not any(path.parent.iterdir()):
        path.parent.rmdir()
