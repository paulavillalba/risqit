"""Runs one QSVC inference in a child process with a hard time limit (60 s by default).

The child gets only plain data (artifact path, expected SHA-256, attribute values): it never
touches the database. It verifies the artifact before joblib.load, like the API does.
"""

import multiprocessing as mp
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.registry.inference import predict
from app.registry.loader import ArtifactIntegrityError, load_model_obj
from app.worker.queue import Job

# forkserver: children are forked from a clean, single-threaded server process that has
# preloaded the heavy modules, so each job starts fast and fork() never copies a parent's threads.
_CTX = mp.get_context("forkserver")
_CTX.set_forkserver_preload(
    [
        "app.registry.inference",
        "app.registry.loader",
        "qiskit.circuit.library",
        "qiskit_machine_learning.kernels",
    ]
)


@dataclass(frozen=True)
class Outcome:
    kind: str  # "ok" | "error" | "integrity" | "timeout"
    predicted: str | None = None
    score: float | None = None
    time_ms: float | None = None
    message: str | None = None


def infer(conn, artifacts_dir: str, job: Job) -> None:
    """Child-process target. Sends exactly one tuple through `conn`."""
    try:
        obj = load_model_obj(Path(artifacts_dir), job.path, job.version, job.sha256)
        x = np.array([[float(job.values[f]) for f in job.features]], dtype=np.float64)
        t0 = time.perf_counter()
        out = predict(obj, x)
        conn.send(("ok", out.predicted[0], float(out.score[0]), (time.perf_counter() - t0) * 1000))
    except ArtifactIntegrityError as exc:
        conn.send(("integrity", str(exc)))
    except Exception as exc:
        conn.send(("error", f"{exc.__class__.__name__}: {exc}"))
    finally:
        conn.close()


def run(job: Job, artifacts_dir: str, timeout_s: float, target: Callable = infer) -> Outcome:
    parent, child = _CTX.Pipe(duplex=False)
    proc = _CTX.Process(target=target, args=(child, artifacts_dir, job), daemon=True)
    proc.start()
    child.close()
    try:
        if not parent.poll(timeout_s):
            return Outcome("timeout", message=f"Se superó el tiempo máximo de {timeout_s:g} s.")
        try:
            message = parent.recv()
        except EOFError:
            proc.join(5)
            return Outcome(
                "error",
                message=f"El proceso de inferencia terminó sin responder (código {proc.exitcode}).",
            )
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        parent.close()
    if message[0] == "ok":
        return Outcome("ok", predicted=message[1], score=message[2], time_ms=message[3])
    return Outcome(message[0], message=message[1])
