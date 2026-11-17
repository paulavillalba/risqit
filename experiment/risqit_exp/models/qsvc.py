"""Simulated QSVC built by hand (task 2.3).

zz_feature_map + FidelityStatevectorKernel (exact statevector, no noise) on X * bandwidth,
explicit kernel matrix (timed separately) + SVC(kernel="precomputed"). The kernel is
recomputed per fold because each fold has its own fitted pipeline. No Qiskit object is
serialized: the artifact keeps the SVC, the transformed training features, the bandwidth
and the feature-map configuration, and the kernel is rebuilt at inference time.
"""

from __future__ import annotations

import itertools
import time

import numpy as np
from qiskit.circuit.library import zz_feature_map
from qiskit_machine_learning.kernels import FidelityStatevectorKernel

from risqit_exp.config import Config
from risqit_exp.cv import Fold, select_best
from risqit_exp.models.common import MARGIN_LABEL, Final, Prediction, SearchResult
from risqit_exp.models.svc_common import fit_svc, svc_convergence, svc_predict

KEY = "qsvc"
DISPLAY = "QSVC (simulado)"
SCORE_LABEL = MARGIN_LABEL


def feature_map_config(num_qubits: int, cfg: Config) -> dict:
    fm = cfg["models"]["qsvc"]["feature_map"]
    return {
        "function": "zz_feature_map",
        "num_qubits": int(num_qubits),
        "reps": int(fm["reps"]),
        "entanglement": str(fm["entanglement"]),
    }


def make_kernel(fm_config: dict) -> tuple[FidelityStatevectorKernel, object]:
    circuit = zz_feature_map(
        fm_config["num_qubits"], reps=fm_config["reps"], entanglement=fm_config["entanglement"]
    )
    return FidelityStatevectorKernel(feature_map=circuit), circuit


def circuit_info(fm_config: dict) -> dict:
    _, circuit = make_kernel(fm_config)
    return {
        **fm_config,
        "depth": int(circuit.depth()),  # read from the circuit object, not computed by hand
        "gates": {k: int(v) for k, v in circuit.count_ops().items()},
        "kernel": "FidelityStatevectorKernel (vector de estado exacto, sin ruido)",
    }


def offdiag_std(k: np.ndarray) -> float:
    return float(k[~np.eye(len(k), dtype=bool)].std())


def kernel_matrix(kernel, x, y=None) -> tuple[np.ndarray, float]:
    t0 = time.perf_counter()
    k = kernel.evaluate(x) if y is None else kernel.evaluate(x, y)
    return k, time.perf_counter() - t0


def search(folds: list[Fold], classes, cfg: Config) -> SearchResult:
    spec = cfg["models"]["qsvc"]
    fm = feature_map_config(folds[0].z_train.shape[1], cfg)
    kernel, _ = make_kernel(fm)
    max_iter = int(spec["max_iter"])
    candidates = [
        {"bandwidth": float(b), "C": float(c)}
        for b, c in itertools.product(spec["bandwidth"], spec["C"])
    ]
    preds = {i: [] for i in range(len(candidates))}
    infos = {i: [] for i in range(len(candidates))}
    kernel_total = 0.0
    t0 = time.perf_counter()
    for bw in spec["bandwidth"]:
        for fold in folds:
            k_tr, s_tr = kernel_matrix(kernel, fold.z_train * bw)
            k_va, s_va = kernel_matrix(kernel, fold.z_val * bw, fold.z_train * bw)
            kernel_total += s_tr + s_va
            std = offdiag_std(k_tr)
            for c in spec["C"]:
                i = candidates.index({"bandwidth": float(bw), "C": float(c)})
                svc, info = fit_svc(k_tr, fold.y_train, max_iter, kernel="precomputed", C=float(c))
                preds[i].append(svc.predict(k_va))
                infos[i].append(
                    {"fold": fold.k, **info, "kernel_s": s_tr + s_va, "offdiag_std": std}
                )
    cv_s = time.perf_counter() - t0
    best, table = select_best(candidates, preds, folds, classes)
    convergence = svc_convergence(infos[best], max_iter)
    return SearchResult(
        candidates[best], table, preds[best], infos[best], convergence, cv_s, kernel_total
    )


def fit_final(z: np.ndarray, y: np.ndarray, params: dict, classes, cfg: Config) -> Final:
    spec = cfg["models"]["qsvc"]
    fm = feature_map_config(z.shape[1], cfg)
    kernel, _ = make_kernel(fm)
    bw = params["bandwidth"]
    k, kernel_s = kernel_matrix(kernel, z * bw)
    max_iter = int(spec["max_iter"])
    svc, info = fit_svc(k, y, max_iter, kernel="precomputed", C=params["C"])
    std = offdiag_std(k)
    payload = {
        "svc": svc,
        "z_train": np.asarray(z, dtype=np.float64),  # needed to build the inference kernel
        "bandwidth": float(bw),
        "feature_map": fm,
        "classes": [str(c) for c in svc.classes_],
    }
    info |= {
        "offdiag_std": std,
        "flag_kernel_concentrado": bool(std < float(spec["concentration_threshold"])),
        "concentration_threshold": float(spec["concentration_threshold"]),
        "circuit": circuit_info(fm),
        "enforce_psd": True,
    }
    return Final(payload, info["fit_s"], kernel_s, info)


def predict(payload: dict, z: np.ndarray) -> Prediction:
    kernel, _ = make_kernel(payload["feature_map"])
    bw = payload["bandwidth"]
    k, kernel_s = kernel_matrix(
        kernel, np.asarray(z, dtype=np.float64) * bw, payload["z_train"] * bw
    )
    return svc_predict(payload["svc"], k, kernel_s)
