"""SHA-256 fingerprints of data content (independent of the file format's metadata)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd


def frame_fingerprint(df: pd.DataFrame) -> str:
    """Hash column names, then each column's values in a canonical byte form.

    Numeric columns are hashed as little-endian bytes of their dtype; the rest as UTF-8
    text. Two frames with the same rows, order, columns and dtypes give the same hash,
    whatever Parquet writer or library version produced the file.
    """
    h = hashlib.sha256()
    h.update("\x1f".join(map(str, df.columns)).encode())
    for col in df.columns:
        s = df[col]
        h.update(f"\x1e{col}:{s.dtype}".encode())
        if pd.api.types.is_numeric_dtype(s.dtype):
            arr = np.ascontiguousarray(s.to_numpy())
            h.update(arr.astype(arr.dtype.newbyteorder("<"), copy=False).tobytes())
        else:
            h.update("\x1f".join("\x00" if pd.isna(v) else str(v) for v in s).encode())
    return h.hexdigest()


def ids_fingerprint(ids: np.ndarray) -> str:
    """Hash of a sorted array of flow ids (used for subsamples and folds)."""
    arr = np.sort(np.asarray(ids, dtype="<i8"))
    return hashlib.sha256(arr.tobytes()).hexdigest()


def file_sha256(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()
