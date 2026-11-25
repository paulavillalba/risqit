"""The worker's inference process: long-lived, so the QSVC kernel cache survives between jobs.

The parent (worker loop) talks to ONE child process through a pipe and waits at most
`timeout_s` (60 s) per request. On a timeout or a crash the child is killed and restarted, which
also drops its cache. The child gets only plain data (artifact path, expected SHA-256, attribute
values) and never touches the database. Each artifact is verified (SHA-256) before joblib.load,
once per load; its QSVC support-vector states are then simulated once and kept in memory
(app.registry.inference.QuantumKernelCache), so predictions stay identical to the experiment.
"""

import multiprocessing as mp
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.registry.inference import QuantumKernelCache, predict
from app.registry.loader import ArtifactIntegrityError, ArtifactMissingError, load_model_obj
from app.worker.queue import Job

# forkserver: the child is forked from a clean, single-threaded server process that has
# preloaded the heavy modules, so it starts fast and never copies the parent's threads.
_CTX = mp.get_context("forkserver")
_CTX.set_forkserver_preload(
    [
        "app.registry.inference",
        "app.registry.loader",
        "qiskit.circuit.library",
        "qiskit.quantum_info",
        "qiskit_machine_learning.kernels",
    ]
)
CACHE_SIZE = 4  # active binary + multiclass QSVC, plus room for a model switch


@dataclass(frozen=True)
class Outcome:
    kind: str  # "ok" | "error" | "integrity" | "missing" | "timeout"
    predicted: str | None = None
    score: float | None = None
    time_ms: float | None = None
    message: str | None = None
    cache_hit: bool = False


@dataclass(frozen=True)
class ModelRef:
    version: str
    path: str
    sha256: str


class _Cache:
    """version -> (model dict, kernel cache); least recently used entries are dropped."""

    def __init__(self, artifacts_dir: str):
        self._root = Path(artifacts_dir)
        self._items: OrderedDict[tuple[str, str], tuple[dict, Any]] = OrderedDict()

    def get(self, ref: ModelRef) -> tuple[dict, Any, bool]:
        key = (ref.version, ref.sha256)
        if key in self._items:
            self._items.move_to_end(key)
            return (*self._items[key], True)
        obj = load_model_obj(self._root, ref.path, ref.version, ref.sha256)  # verified first
        kernel = QuantumKernelCache(obj["model"]) if obj["algorithm"] == "qsvc" else None
        self._items[key] = (obj, kernel)
        while len(self._items) > CACHE_SIZE:
            self._items.popitem(last=False)
        return obj, kernel, False


def serve(conn, artifacts_dir: str) -> None:
    """Child-process loop. Requests: ("run", Job) or ("warm", ModelRef)."""
    cache = _Cache(artifacts_dir)
    while True:
        try:
            kind, payload = conn.recv()
        except EOFError:
            return
        try:
            if kind == "warm":
                _, _, hit = cache.get(payload)
                conn.send(("ok", None, None, None, hit))
                continue
            job: Job = payload
            obj, kernel, hit = cache.get(ModelRef(job.version, job.path, job.sha256))
            x = np.array([[float(job.values[f]) for f in job.features]], dtype=np.float64)
            t0 = time.perf_counter()
            out = predict(obj, x, kernel_cache=kernel)
            elapsed = (time.perf_counter() - t0) * 1000
            conn.send(("ok", out.predicted[0], float(out.score[0]), elapsed, hit))
        except ArtifactMissingError as exc:  # absent or empty mount: not tampering
            conn.send(("missing", str(exc)))
        except ArtifactIntegrityError as exc:
            conn.send(("integrity", str(exc)))
        except Exception as exc:
            conn.send(("error", f"{exc.__class__.__name__}: {exc}"))


class InferenceProcess:
    def __init__(self, artifacts_dir: str, target: Callable = serve):
        self._artifacts_dir, self._target = artifacts_dir, target
        self._proc = None
        self._conn = None
        self.restarts = 0

    def _ensure(self) -> None:
        if self._proc is not None and self._proc.is_alive():
            return
        self.close()
        parent, child = _CTX.Pipe(duplex=True)
        self._proc = _CTX.Process(
            target=self._target, args=(child, self._artifacts_dir), daemon=True
        )
        self._proc.start()
        child.close()
        self._conn = parent

    def close(self) -> None:
        if self._proc is not None:
            if self._proc.is_alive():
                self._proc.kill()
            self._proc.join(5)
            self.restarts += 1
        if self._conn is not None:
            self._conn.close()
        self._proc = self._conn = None

    def _request(self, message: tuple, timeout_s: float) -> Outcome:
        self._ensure()
        self._conn.send(message)
        if not self._conn.poll(timeout_s):
            self.close()  # kills the child: the job cannot run past the limit
            return Outcome("timeout", message=f"Se superó el tiempo máximo de {timeout_s:g} s.")
        try:
            reply = self._conn.recv()
        except EOFError:
            self._proc.join(5)
            code = self._proc.exitcode
            self.close()
            return Outcome(
                "error", message=f"El proceso de inferencia terminó sin responder (código {code})."
            )
        if reply[0] == "ok":
            return Outcome(
                "ok", predicted=reply[1], score=reply[2], time_ms=reply[3], cache_hit=reply[4]
            )
        return Outcome(reply[0], message=reply[1])

    def run(self, job: Job, timeout_s: float) -> Outcome:
        return self._request(("run", job), timeout_s)

    def warm(self, ref: ModelRef, timeout_s: float) -> Outcome:
        return self._request(("warm", ref), timeout_s)
