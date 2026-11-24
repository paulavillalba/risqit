"""The common test set's attributes (contract 2.4.0), read-only and verified before use.

Only `test.parquet` and `schema.json` are mounted (at TESTSET_DIR); the pool never is. Before
any value is shown, both files are checked against the fingerprints in the manifests of the
active models (already verified by SHA-256 themselves): the SHA-256 of `schema.json` and the
content fingerprint of the test frame, computed exactly like the experiment
(risqit_exp.fingerprint.frame_fingerprint; a backend test checks both give the same value). So
the attributes shown are exactly those the models were evaluated on. A mismatch leaves the
attributes unavailable (with the reason) and never blocks classification.
"""

import hashlib
import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import get_settings
from app.registry.manifest import file_sha256
from app.registry.store import ActiveModels

log = logging.getLogger("risqit.testset")
TEST_FILE = "test.parquet"
SCHEMA_FILE = "schema.json"


class TestSetUnavailableError(RuntimeError):
    """Message in Spanish, shown as is."""

    __test__ = False  # not a pytest test class


def frame_fingerprint(df: pd.DataFrame) -> str:
    """Same algorithm as risqit_exp.fingerprint.frame_fingerprint (kept here so the service
    does not import the experiment's package)."""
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


@dataclass(frozen=True)
class TestSet:
    __test__ = False  # not a pytest test class

    features: list[str]
    frame: pd.DataFrame  # indexed by flow_id: the 68 attributes (float32)
    schema_sha256: str
    content_sha256: str

    def attributes(self, flow_id: int) -> dict[str, float] | None:
        if flow_id not in self.frame.index:
            return None
        row = self.frame.loc[flow_id]
        return {name: float(row[name]) for name in self.features}


class _Cache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value: TestSet | None = None
        self._key: tuple | None = None

    def clear(self) -> None:
        with self._lock:
            self._value, self._key = None, None

    def get(self, store: ActiveModels) -> TestSet:
        expected = _expected(store)
        with self._lock:
            if self._value is not None and self._key == expected:
                return self._value
            value = _load(Path(get_settings().testset_dir), *expected)
            self._value, self._key = value, expected
            return value


def _expected(store: ActiveModels) -> tuple[str, str]:
    pairs = {
        (m.schema_sha256, m.test_content_sha256)
        for m in store.all()
        if m.schema_sha256 and m.test_content_sha256
    }
    if not pairs:
        raise TestSetUnavailableError(
            "No hay modelos activos cargados con las huellas del conjunto de prueba."
        )
    if len(pairs) > 1:
        raise TestSetUnavailableError(
            "Los modelos activos no fueron evaluados sobre el mismo conjunto de prueba."
        )
    return next(iter(pairs))


def _load(root: Path, schema_sha: str, content_sha: str) -> TestSet:
    schema_path, test_path = root / SCHEMA_FILE, root / TEST_FILE
    if not schema_path.is_file() or not test_path.is_file():
        raise TestSetUnavailableError(
            "El conjunto de prueba no está montado (falta data/processed/test.parquet o "
            "schema.json; corré «make prepare» y «make up»)."
        )
    if file_sha256(schema_path) != schema_sha:
        raise TestSetUnavailableError(
            "schema.json no coincide con la huella de los modelos activos: no se muestra."
        )
    frame = pd.read_parquet(test_path)
    if frame_fingerprint(frame) != content_sha:
        raise TestSetUnavailableError(
            "test.parquet no coincide con la huella de los modelos activos: no se muestra."
        )
    features = [f["name"] for f in json.loads(schema_path.read_text())["features"]]
    log.info("Conjunto de prueba verificado: %d flujos, %d atributos.", len(frame), len(features))
    return TestSet(
        features=features,
        frame=frame.set_index("flow_id")[features],
        schema_sha256=schema_sha,
        content_sha256=content_sha,
    )


TESTSET = _Cache()
