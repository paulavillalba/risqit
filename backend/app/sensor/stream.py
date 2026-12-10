"""The simulated stream's flows (contract 5.0.0), read-only and verified before use.

`make stream` (risqit_exp.stream) writes `stream.parquet` + `stream.json` to data/stream/: flows of
the cleaned CIC-IDS2017 pool WITHOUT the common test set and WITHOUT any training subsample of
the reference experiment, in a fixed shuffled order (seed 42). The API mounts that directory
read-only at STREAM_DIR. Before the first flow is streamed:

- the SHA-256 of stream.parquet must match stream.json;
- the attributes must be exactly the active models' attributes, in the same order;
- no stream flow_id may be a flow of the common test set (the active models' stored test
  predictions list all of them), and when the test set's attributes are mounted, no stream row
  may be identical to a test row.

Any failure leaves the sensor unavailable with the reason; the test set is never streamed.

The `family` column (the dataset label) is kept only for the live evaluation: it never reaches
alerts, severity, verdicts or retraining.
"""

import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from app.config import get_settings
from app.registry.manifest import file_sha256

STREAM_FILE = "stream.parquet"
MANIFEST_FILE = "stream.json"
PORT_COLUMN = "destination_port"
PROTOCOL_COLUMN = "protocol"
# Documentation ranges (RFC 5737): never routable, so a simulated address is never a real host.
EXTERNAL_PREFIXES = ("198.51.100", "203.0.113")
INTERNAL_PREFIX = "192.0.2"
N_SOURCES = 24  # simulated hosts that send traffic (12 per external range)
N_DESTINATIONS = 16  # simulated internal hosts


class StreamUnavailableError(RuntimeError):
    """Message in Spanish, shown as is."""


@dataclass(frozen=True)
class Flow:
    flow_id: int
    family: str  # dataset label: ONLY for the live evaluation
    values: dict[str, float]
    source_ip: str
    destination_ip: str
    destination_port: int | None
    protocol: str | None


@dataclass(frozen=True)
class Stream:
    features: list[str]
    frame: pd.DataFrame  # in stream order
    sha256: str
    synthetic: bool
    manifest: dict

    def __len__(self) -> int:
        return len(self.frame)

    def flow(self, position: int) -> Flow:
        row = self.frame.iloc[position % len(self.frame)]
        flow_id = int(row["flow_id"])
        src, dst = simulated_ips(flow_id)
        port = row.get(PORT_COLUMN) if PORT_COLUMN in self.frame.columns else None
        proto = row.get(PROTOCOL_COLUMN) if PROTOCOL_COLUMN in self.frame.columns else None
        return Flow(
            flow_id=flow_id,
            family=str(row["family"]),
            values={f: float(row[f]) for f in self.features},
            source_ip=src,
            destination_ip=dst,
            destination_port=None if port is None or pd.isna(port) else int(port),
            protocol=None if proto is None or pd.isna(proto) else str(proto)[:20],
        )


def _mix(value: int, salt: int) -> int:
    """Deterministic 64-bit mix of the flow id (stable across processes, unlike hash())."""
    digest = hashlib.sha256(f"{salt}:{value}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def source_ip(host: int) -> str:
    prefix = EXTERNAL_PREFIXES[host % 2]
    return f"{prefix}.{10 + host // 2}"


def destination_ip(host: int) -> str:
    return f"{INTERNAL_PREFIX}.{10 + host}"


def simulated_ips(flow_id: int) -> tuple[str, str]:
    """Synthetic source and destination of a flow, derived only from its flow_id (the dataset
    has no addresses, and the label must never decide them). The same simulated host always
    gets the same IP."""
    return (
        source_ip(_mix(flow_id, 1) % N_SOURCES),
        destination_ip(_mix(flow_id, 2) % N_DESTINATIONS),
    )


def _row_hashes(frame: pd.DataFrame, features: list[str]) -> set[bytes]:
    values = np.ascontiguousarray(frame[features].to_numpy(np.float32))
    return {hashlib.sha256(row.tobytes()).digest() for row in values}


def load(
    directory: Path,
    features: list[str],
    test_flow_ids: np.ndarray,
    test_frame: pd.DataFrame | None,
) -> Stream:
    parquet, manifest_path = directory / STREAM_FILE, directory / MANIFEST_FILE
    if not parquet.is_file() or not manifest_path.is_file():
        raise StreamUnavailableError(
            "Falta el tráfico simulado (data/stream/stream.parquet y stream.json). "
            "Generalo con «make stream» y reiniciá la aplicación."
        )
    manifest = json.loads(manifest_path.read_text())
    sha = file_sha256(parquet)
    if sha != manifest.get("sha256"):
        raise StreamUnavailableError(
            "El SHA-256 de stream.parquet no coincide con stream.json: no se usa."
        )
    frame = pd.read_parquet(parquet)
    missing = [c for c in ("flow_id", "family", *features) if c not in frame.columns]
    if missing:
        raise StreamUnavailableError(
            f"El tráfico simulado no tiene los atributos de los modelos activos: {missing[:5]}."
        )
    if list(manifest.get("features", [])) != list(features):
        raise StreamUnavailableError(
            "Los atributos del tráfico simulado no son los de los modelos activos."
        )
    if frame["flow_id"].duplicated().any():
        raise StreamUnavailableError("El tráfico simulado repite flow_id.")
    overlap = np.intersect1d(frame["flow_id"].to_numpy(), np.asarray(test_flow_ids))
    if len(overlap):
        raise StreamUnavailableError(
            f"El tráfico simulado contiene {len(overlap)} flujos del conjunto de prueba común: "
            "no se usa (el conjunto de prueba nunca se transmite)."
        )
    if test_frame is not None and len(test_frame):
        shared = _row_hashes(frame, features) & _row_hashes(test_frame, features)
        if shared:
            raise StreamUnavailableError(
                f"El tráfico simulado tiene {len(shared)} filas idénticas a filas del conjunto "
                "de prueba común: no se usa."
            )
    if len(frame) == 0:
        raise StreamUnavailableError("El tráfico simulado está vacío.")
    return Stream(
        features=list(features),
        frame=frame.reset_index(drop=True),
        sha256=sha,
        synthetic=bool(manifest.get("synthetic", False)),
        manifest=manifest,
    )


def peek(directory: Path) -> dict | None:
    """The manifest only (rows, synthetic), for the console before the first start; None if
    there is no stream. Not a verification: `load` does that before any flow is used."""
    try:
        manifest = json.loads((directory / MANIFEST_FILE).read_text())
    except (OSError, ValueError):
        return None
    return manifest if isinstance(manifest, dict) else None


class StreamCache:
    """The verified stream of the API process (loaded on the first start of the simulation)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stream: Stream | None = None
        self._key: tuple | None = None

    def get(
        self, features: list[str], test_flow_ids: np.ndarray, test_frame: pd.DataFrame | None
    ) -> Stream:
        directory = Path(get_settings().stream_dir)
        key = (str(directory), tuple(features), len(test_flow_ids))
        with self._lock:
            if self._stream is None or self._key != key:
                self._stream = load(directory, features, test_flow_ids, test_frame)
                self._key = key
            return self._stream

    def clear(self) -> None:
        with self._lock:
            self._stream, self._key = None, None


STREAM = StreamCache()
