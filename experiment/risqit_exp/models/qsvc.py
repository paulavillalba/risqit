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
from risqit_exp.cv import Fold, macro_f1, select_best
from risqit_exp.models.common import (
    MARGIN_LABEL,
    Final,
    Prediction,
    SearchResult,
    class_weight,
)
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


class ReuseMismatchError(RuntimeError):
    """A recomputed candidate did not reproduce the stored validation F1 (pruning rule P26)."""


def _key(bw, c) -> tuple[float, float]:
    return (float(bw), float(c))


def plan_candidates(spec: dict, reuse_enabled: bool):
    """Candidates in grid order, which are reused from stored scores, and which bandwidths
    need kernel matrices. Pruned candidates (reused bandwidth x C not in reuse.C) are dropped."""
    reuse = spec.get("reuse_cv") or {}
    reuse_bw = {float(b) for b in reuse.get("bandwidth", [])} if reuse_enabled else set()
    reuse_c = {float(c) for c in reuse.get("C", [])}
    candidates, reused = [], set()
    for b, c in itertools.product(spec["bandwidth"], spec["C"]):
        if float(b) in reuse_bw:
            if float(c) not in reuse_c:
                continue  # pruned: never evaluated
            reused.add(len(candidates))
        candidates.append({"bandwidth": float(b), "C": float(c)})
    computed_bw = [float(b) for b in spec["bandwidth"] if float(b) not in reuse_bw]
    return candidates, reused, computed_bw


def _stored_lookup(stored_table: list[dict]) -> dict[tuple[float, float], list[float]]:
    return {
        _key(row["params"]["bandwidth"], row["params"]["C"]): row["f1_macro_folds"]
        for row in stored_table
    }


def search(folds: list[Fold], classes, cfg: Config, stored_cv: list[dict] | None = None):
    """Kernel computed once per (fold, bandwidth) and reused for every C.

    With `stored_cv` (the candidate table of the same unit in the original grid) and
    `reuse_cv.enabled`, the pruning rule P26 applies: reused candidates take their stored
    fold scores, `check` candidates must reproduce them exactly, and if a reused candidate
    wins, its bandwidth is recomputed to obtain the fold predictions it needs (and checked).
    """
    spec = cfg["models"]["qsvc"]
    reuse = spec.get("reuse_cv") or {}
    reuse_on = bool(reuse.get("enabled")) and stored_cv is not None
    fm = feature_map_config(folds[0].z_train.shape[1], cfg)
    kernel, _ = make_kernel(fm)
    max_iter = int(spec["max_iter"])
    weight = class_weight(cfg)
    candidates, reused, computed_bw = plan_candidates(spec, reuse_on)
    index = {_key(p["bandwidth"], p["C"]): i for i, p in enumerate(candidates)}
    stored = _stored_lookup(stored_cv) if reuse_on else {}
    preds = {i: [] for i in range(len(candidates))}
    infos = {i: [] for i in range(len(candidates))}
    kernel_total = 0.0

    def evaluate_bandwidth(bw: float, c_values) -> None:
        nonlocal kernel_total
        for fold in folds:
            k_tr, s_tr = kernel_matrix(kernel, fold.z_train * bw)
            k_va, s_va = kernel_matrix(kernel, fold.z_val * bw, fold.z_train * bw)
            kernel_total += s_tr + s_va
            std = offdiag_std(k_tr)
            for c in c_values:
                i = index[_key(bw, c)]
                svc, info = fit_svc(
                    k_tr,
                    fold.y_train,
                    max_iter,
                    kernel="precomputed",
                    C=float(c),
                    class_weight=weight,
                )
                preds[i].append(svc.predict(k_va))
                infos[i].append(
                    {"fold": fold.k, **info, "kernel_s": s_tr + s_va, "offdiag_std": std}
                )

    t0 = time.perf_counter()
    for bw in computed_bw:
        evaluate_bandwidth(bw, [c for c in spec["C"] if _key(bw, c) in index])
    stored_scores = {}
    for i in reused:
        key = _key(candidates[i]["bandwidth"], candidates[i]["C"])
        if key not in stored:
            raise ReuseMismatchError(f"falta el puntaje guardado del candidato {key}")
        stored_scores[i] = stored[key]
    best, table = select_best(candidates, preds, folds, classes, stored_scores)
    reproducibility = None
    if reuse_on:
        checks = [
            _key(b, c)
            for b, c in itertools.product(reuse["check"]["bandwidth"], reuse["check"]["C"])
            if _key(b, c) in index and index[_key(b, c)] not in reused
        ]
        if best in reused:  # recompute the winner's bandwidth to get its fold predictions
            bw = candidates[best]["bandwidth"]
            evaluate_bandwidth(bw, [candidates[best]["C"]])
            checks.append(_key(bw, candidates[best]["C"]))
        mismatches = []
        for key in checks:
            i = index[key]
            got = [macro_f1(f.y_val, p, classes) for f, p in zip(folds, preds[i], strict=True)]
            if key not in stored or got != [float(v) for v in stored[key]]:
                mismatches.append({"candidate": key, "got": got, "stored": stored.get(key)})
        if mismatches:
            raise ReuseMismatchError(f"no se reprodujeron los puntajes guardados: {mismatches}")
        reproducibility = {
            "checked": [{"bandwidth": b, "C": c} for b, c in checks],
            "exact_match": True,
            "reused": [candidates[i] for i in sorted(reused)],
        }
    cv_s = time.perf_counter() - t0
    convergence = svc_convergence(infos[best], max_iter)
    if reproducibility is not None:
        convergence = {**convergence, "cv_reuse": reproducibility}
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
    svc, info = fit_svc(
        k, y, max_iter, kernel="precomputed", C=params["C"], class_weight=class_weight(cfg)
    )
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
