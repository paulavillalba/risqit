"""Inference on a loaded model dict ("risqit-model/1"), mirroring the experimental module.

Scores follow the protocol: RF/XGB -> predict_proba of the predicted class ("Probabilidad (no
calibrada)"); QSVC/SVM -> decision_function of the predicted class ("Margen de decisión").
The QSVC rebuilds zz_feature_map + FidelityStatevectorKernel from the stored configuration
(no Qiskit object is ever deserialized) and evaluates the kernel against the stored training
features. A parity script (scripts/check_inference_parity.py) compares this module with the
predictions stored in the real artifacts.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

ATTACK = "Ataque"

# OpenBLAS sums small matrix products in a different order than large ones, so transforming a
# single row differs from the experiment (which transformed 10,000 rows at once) by ~1e-15,
# and the QSVC margin amplifies that to ~1e-12. Padding to this block size reproduces the
# experiment's arithmetic exactly (verified on the real artifacts).
MIN_BLOCK_ROWS = 256


def transform(pipeline, x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if len(x) >= MIN_BLOCK_ROWS:
        return pipeline.transform(x)
    padded = np.concatenate([x, np.repeat(x[:1], MIN_BLOCK_ROWS - len(x), axis=0)])
    return pipeline.transform(padded)[: len(x)]


@dataclass(frozen=True)
class Output:
    predicted: list[str]
    score: list[float]


def _proba_output(proba: np.ndarray, classes: np.ndarray) -> Output:
    idx = proba.argmax(axis=1)
    return Output([str(c) for c in classes[idx]], proba[np.arange(len(idx)), idx].tolist())


def _margin_output(svc, k: np.ndarray) -> Output:
    decision = svc.decision_function(k)
    predicted = svc.predict(k)
    classes = list(svc.classes_)
    if decision.ndim == 1:
        score = np.abs(decision)
    else:
        idx = np.array([classes.index(c) for c in predicted])
        score = decision[np.arange(len(predicted)), idx]
    return Output([str(c) for c in predicted], score.tolist())


def preload() -> None:
    """Import Qiskit up front (the worker forks children that then start instantly)."""
    import qiskit.circuit.library  # noqa: F401
    import qiskit_machine_learning.kernels  # noqa: F401


def quantum_kernel(payload: dict[str, Any], z: np.ndarray) -> np.ndarray:
    from qiskit.circuit.library import zz_feature_map
    from qiskit_machine_learning.kernels import FidelityStatevectorKernel

    fm = payload["feature_map"]
    circuit = zz_feature_map(fm["num_qubits"], reps=fm["reps"], entanglement=fm["entanglement"])
    kernel = FidelityStatevectorKernel(feature_map=circuit)
    bw = float(payload["bandwidth"])
    return kernel.evaluate(np.asarray(z, dtype=np.float64) * bw, payload["z_train"] * bw)


class QuantumKernelCache:
    """Statevectors of the QSVC's support vectors, simulated once per verified artifact.

    Reproduces FidelityStatevectorKernel.evaluate(x, z_train) entry by entry with the same
    operations (statevector of the bound ZZ circuit; |<x|y>|^2; exactly 1 when both states are
    equal), so the kernel and therefore the predictions are bit-identical. A precomputed-kernel
    SVC only reads the columns of its support vectors (libsvm indexes them by `support_`), so the
    other columns are left at 0 and never simulated. Lives in memory only.
    """

    def __init__(self, payload: dict[str, Any]):
        from qiskit.circuit.library import zz_feature_map

        fm = payload["feature_map"]
        self._circuit = zz_feature_map(
            fm["num_qubits"], reps=fm["reps"], entanglement=fm["entanglement"]
        )
        self._bw = float(payload["bandwidth"])
        self._n_train = len(payload["z_train"])
        self._support = np.asarray(payload["svc"].support_)
        train = payload["z_train"] * self._bw
        self._states = [self._statevector(train[i]) for i in self._support]

    def _statevector(self, params: np.ndarray) -> np.ndarray:
        from qiskit.quantum_info import Statevector

        return Statevector(self._circuit.assign_parameters(tuple(params))).data

    def evaluate(self, z: np.ndarray) -> np.ndarray:
        x_vec = np.asarray(z, dtype=np.float64) * self._bw
        k = np.zeros((len(x_vec), self._n_train))
        for i, x in enumerate(x_vec):
            sx = self._statevector(x)
            for col, sy in zip(self._support, self._states, strict=True):
                k[i, col] = 1.0 if np.array_equal(sx, sy) else np.abs(np.conj(sx) @ sy) ** 2
        return k


def predict(
    model_obj: dict[str, Any], x: np.ndarray, kernel_cache: QuantumKernelCache | None = None
) -> Output:
    """x: 2-D array of the original attributes in the order of model_obj["features"].
    For the QSVC, `kernel_cache` (built from the same verified artifact) avoids re-simulating
    the training states; the result is identical."""
    z = transform(model_obj["pipeline"], x)
    algorithm, payload = model_obj["algorithm"], model_obj["model"]
    if algorithm == "rf":
        est = payload["estimator"]
        return _proba_output(est.predict_proba(z), np.asarray(est.classes_))
    if algorithm == "xgb":
        proba = payload["estimator"].predict_proba(z)
        return _proba_output(proba, np.asarray(payload["label_encoder"].classes_))
    if algorithm == "qsvc":
        k = kernel_cache.evaluate(z) if kernel_cache else quantum_kernel(payload, z)
        return _margin_output(payload["svc"], k)
    if algorithm == "svm":
        return _margin_output(payload["estimator"], z)
    raise ValueError(f"algoritmo desconocido: {algorithm}")
