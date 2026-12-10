"""Child-process targets of the trainer and the parent-side runner with a time limit.

Children receive absolute paths and expected SHA-256 values (never read settings or the
database), verify every file before reading it, and write their outputs to a staging directory
of the lab volume. The parent then registers them and moves them to their id-based paths.
"""

import multiprocessing as mp
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from app.registry.manifest import file_sha256

_CTX = mp.get_context("forkserver")
_CTX.set_forkserver_preload(
    [
        "app.lab.training",
        "app.registry.inference",
        "sklearn",
        "xgboost",
        "qiskit.circuit.library",
        "qiskit_machine_learning.kernels",
    ]
)


@dataclass(frozen=True)
class FileRef:
    path: str  # absolute
    sha256: str


def _read_verified(ref: FileRef) -> Path:
    path = Path(ref.path)
    if not path.is_file() or file_sha256(path) != ref.sha256:
        raise RuntimeError(f"integridad: {path.name} falta o su SHA-256 no coincide")
    return path


def run_training(
    conn, dataset: FileRef, features: list[str], config_path: str, staging_dir: str
) -> None:
    try:
        from app.lab.training import train

        frame = pd.read_parquet(_read_verified(dataset))
        staged = []
        for key, model_obj, manifest in train(frame, features, config_path):
            path = Path(staging_dir) / f"{uuid.uuid4().hex}-{key}.joblib"
            joblib.dump(model_obj, path)
            staged.append((key, str(path), file_sha256(path), manifest))
        conn.send(("ok", staged))
    except Exception as exc:
        conn.send(("error", f"{exc.__class__.__name__}: {exc}"[:1000]))
    finally:
        conn.close()


def run_classification(
    conn, dataset: FileRef, models: dict[str, FileRef], staging_dir: str
) -> None:
    try:
        from app.lab.training import classify

        frame = pd.read_parquet(_read_verified(dataset))
        loaded = {k: joblib.load(_read_verified(ref)) for k, ref in models.items()}
        result = classify(frame, loaded)
        path = Path(staging_dir) / f"{uuid.uuid4().hex}.parquet"
        result.to_parquet(path, index=False)
        conn.send(("ok", (str(path), file_sha256(path))))
    except Exception as exc:
        conn.send(("error", f"{exc.__class__.__name__}: {exc}"[:1000]))
    finally:
        conn.close()


def _row_keys(frame: pd.DataFrame, features: list[str]) -> set[str]:
    import hashlib

    import numpy as np

    values = np.ascontiguousarray(frame[features].to_numpy(np.float32))
    return {hashlib.sha256(r.tobytes()).hexdigest() for r in values}


def run_retraining(
    conn,
    base: FileRef,
    verdicts: FileRef,
    test: FileRef,
    spec: dict,
    config_path: str,
    staging_dir: str,
) -> None:
    """Contract 5.0.0, phase 2 (item 9): train `spec["keys"]` on the reference training
    subsample plus the verdict flows, then evaluate each model ONCE on the common test set. The
    test set is never part of the training data: refused by flow_id and by identical float32
    content."""
    try:
        import time

        import numpy as np
        from risqit_exp.metrics import classification_metrics

        from app.lab.analysis import LABEL
        from app.lab.training import train
        from app.registry.inference import QuantumKernelCache, predict
        from app.registry.testset import frame_fingerprint

        features = list(spec["features"])
        test_frame = pd.read_parquet(_read_verified(test))
        if frame_fingerprint(test_frame) != spec["test_content_sha256"]:
            raise RuntimeError("integridad: test.parquet no es el conjunto de prueba común")
        base_frame = pd.read_parquet(_read_verified(base))
        extra = pd.read_parquet(_read_verified(verdicts))
        data = pd.concat(
            [base_frame[["flow_id", "label", *features]], extra[["flow_id", "label", *features]]],
            ignore_index=True,
        )
        test_ids = set(test_frame["flow_id"].astype("int64").tolist())
        if data["flow_id"].astype("int64").isin(test_ids).any():
            raise RuntimeError("el entrenamiento comparte flujos con el conjunto de prueba")
        if _row_keys(data, features) & _row_keys(test_frame, features):
            raise RuntimeError("los datos de entrenamiento repiten filas del conjunto de prueba")
        data = data.drop_duplicates(subset="flow_id", keep="last")  # a verdict wins over the base
        frame = data[features].astype("float64")
        frame[LABEL] = data["label"].astype(str).to_numpy()
        x_test = test_frame[features].to_numpy(dtype=np.float64)
        y_test = test_frame["family"].astype(str).to_numpy()  # multiclass label = family
        staged = []
        for key, model_obj, manifest in train(frame, features, config_path, tuple(spec["keys"])):
            folder = Path(staging_dir) / key
            folder.mkdir(parents=True)
            t0 = time.perf_counter()
            cache = QuantumKernelCache(model_obj["model"]) if key == "qsvc" else None
            out = predict(model_obj, x_test, kernel_cache=cache)
            infer_ms = (time.perf_counter() - t0) * 1000 / max(len(x_test), 1)
            predictions = pd.DataFrame(
                {
                    "flow_id": test_frame["flow_id"].to_numpy(),
                    "family": test_frame["family"].astype(str).to_numpy(),
                    "y_true": y_test,
                    "y_pred": np.asarray(out.predicted).astype(str),
                    "score": np.asarray(out.score, dtype=np.float64),
                }
            )
            predictions.to_parquet(folder / "test_predictions.parquet", index=False)
            joblib.dump(model_obj, folder / "model.joblib")
            metrics = classification_metrics(y_test, predictions["y_pred"], manifest["classes"])
            manifest["test"] = {"metrics": metrics}
            manifest["timing"]["inference_per_sample_ms"] = infer_ms
            manifest["data"]["schema_sha256"] = spec["schema_sha256"]
            manifest["data"]["test_content_sha256"] = spec["test_content_sha256"]
            manifest["data"]["verdict_flows"] = int(len(extra))
            manifest["data"]["base_rows"] = int(len(base_frame))
            manifest["artifact"] = {
                "model_joblib_sha256": file_sha256(folder / "model.joblib"),
                "test_predictions_sha256": file_sha256(folder / "test_predictions.parquet"),
            }
            staged.append((key, str(folder), manifest))
        conn.send(("ok", staged))
    except Exception as exc:
        conn.send(("error", f"{exc.__class__.__name__}: {exc}"[:1000]))
    finally:
        conn.close()


def run_with_timeout(target: Callable, args: tuple, timeout_s: float) -> tuple[str, Any]:
    """("ok", payload) | ("error", message) | ("timeout", message)."""
    parent, child = _CTX.Pipe(duplex=False)
    proc = _CTX.Process(target=target, args=(child, *args), daemon=True)
    proc.start()
    child.close()
    try:
        if not parent.poll(timeout_s):
            return "timeout", f"Se superó el tiempo máximo de {timeout_s / 60:g} min."
        try:
            return parent.recv()
        except EOFError:
            proc.join(5)
            return "error", f"El proceso terminó sin responder (código {proc.exitcode})."
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        parent.close()
