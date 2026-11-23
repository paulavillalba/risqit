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


def predict(model_obj: dict[str, Any], x: np.ndarray) -> Output:
    """x: 2-D array of the original attributes in the order of model_obj["features"]."""
    z = model_obj["pipeline"].transform(np.asarray(x, dtype=np.float64))
    algorithm, payload = model_obj["algorithm"], model_obj["model"]
    if algorithm == "rf":
        est = payload["estimator"]
        return _proba_output(est.predict_proba(z), np.asarray(est.classes_))
    if algorithm == "xgb":
        proba = payload["estimator"].predict_proba(z)
        return _proba_output(proba, np.asarray(payload["label_encoder"].classes_))
    if algorithm == "qsvc":
        return _margin_output(payload["svc"], quantum_kernel(payload, z))
    if algorithm == "svm":
        return _margin_output(payload["estimator"], z)
    raise ValueError(f"algoritmo desconocido: {algorithm}")
