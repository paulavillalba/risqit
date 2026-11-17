"""Scale pilot (checkpoint after task 2.3).

1. Kernel-matrix time for several n (one fold, one bandwidth).
2. Full per-condition training (CV search + final fit + test prediction + permutation
   importance) of every model for both tasks at each n, run with the same process
   parallelism as the grid so timings include the same CPU contention.
3. Estimated `make grid` duration for the current grid and with n = 4000 added.
Writes results/piloto_escala.csv. Uses timings only; no metric is reported.
"""

from __future__ import annotations

import itertools
import time

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from risqit_exp.config import Condition, Config, expand_grid
from risqit_exp.cv import build_folds
from risqit_exp.data import condition_data, feature_names, load_pool, load_test
from risqit_exp.importance import permutation_importances
from risqit_exp.models import MODELS
from risqit_exp.pipeline import pipeline_from_config
from risqit_exp.runtime import limit_threads
from risqit_exp.splits import make_condition_split

PILOT_SIZES = (250, 500, 1000, 2000, 4000)
KERNEL_BANDWIDTH = 1.0


def _split(cfg: Config, pool_fam: pd.DataFrame, cond: Condition) -> pd.DataFrame:
    s = make_condition_split(
        pool_fam,
        cond,
        cfg.seed,
        "equal",
        int(cfg["cv"]["n_splits"]),
        int(cfg["viability"]["min_per_class"]),
    )
    if not s.ok:
        raise RuntimeError(f"{cond.id}: {s.reason}")
    return s.frame


def vectorized_fidelity(circuit, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    """MEASUREMENT ONLY (not used by any model): the same fidelities |<x|y>|^2 as
    FidelityStatevectorKernel, from the same exact statevectors, but with one matrix
    product instead of Qiskit's per-pair Python loop. Used to size the loop's overhead."""
    from qiskit.quantum_info import Statevector

    t0 = time.perf_counter()
    sx = np.array([Statevector(circuit.assign_parameters(v)).data for v in x])
    sy = np.array([Statevector(circuit.assign_parameters(v)).data for v in y])
    k = np.abs(sx.conj() @ sy.T) ** 2
    return k, time.perf_counter() - t0


def kernel_timing(cfg: Config, data) -> dict:
    from risqit_exp.models import qsvc

    limit_threads(1)
    tr, va = data.folds != 0, data.folds == 0
    pipe = pipeline_from_config(cfg)
    z_tr = pipe.fit_transform(data.x[tr]) * KERNEL_BANDWIDTH
    z_va = pipe.transform(data.x[va]) * KERNEL_BANDWIDTH
    kernel, circuit = qsvc.make_kernel(qsvc.feature_map_config(z_tr.shape[1], cfg))
    k_tr, s_tr = qsvc.kernel_matrix(kernel, z_tr)
    k_va, s_va = qsvc.kernel_matrix(kernel, z_va, z_tr)
    v_tr, vs_tr = vectorized_fidelity(circuit, z_tr, z_tr)
    v_va, vs_va = vectorized_fidelity(circuit, z_va, z_tr)
    return {
        "n": data.condition.size,
        "n_train": int(tr.sum()),
        "n_val": int(va.sum()),
        "bandwidth": KERNEL_BANDWIDTH,
        "kernel_train_s": s_tr,
        "kernel_val_s": s_va,
        "vectorizado_train_s (solo medicion)": vs_tr,
        "vectorizado_val_s (solo medicion)": vs_va,
        "max_dif_vectorizado_vs_qiskit": float(
            max(np.abs(k_tr - v_tr).max(), np.abs(k_va - v_va).max())
        ),
    }


def full_condition(cfg: Config, data) -> list[dict]:
    """Everything the grid will do for one condition, timed per model and phase."""
    limit_threads(1)
    t0 = time.perf_counter()
    folds = build_folds(data.x, data.y, data.folds, cfg)
    pipe = pipeline_from_config(cfg)
    z = pipe.fit_transform(data.x)
    z_test = pipe.transform(data.x_test)
    rows = [
        {
            "model": "pipeline",
            "phase": "pipeline_folds_and_final",
            "seconds": time.perf_counter() - t0,
        }
    ]
    for key, model in MODELS.items():
        res = model.search(folds, data.classes, cfg)
        final = model.fit_final(z, data.y, res.best_params, data.classes, cfg)
        t_pred = time.perf_counter()
        model.predict(final.payload, z_test)
        pred_s = time.perf_counter() - t_pred
        imp_s = 0.0
        if key in cfg["permutation_importance"]["models"]:
            imp_s = permutation_importances(
                pipe, model, final.payload, data.x_test, data.y_test, data.features, cfg
            )["seconds"]
        phases = {
            "cv_search": res.cv_s,
            "cv_kernel (incluido en cv_search)": res.kernel_s or 0.0,
            "final_fit": final.train_s + (final.kernel_s or 0.0),
            "final_kernel (incluido en final_fit)": final.kernel_s or 0.0,
            "predict_test": pred_s,
            "permutation_importance": imp_s,
        }
        rows += [{"model": key, "phase": p, "seconds": s} for p, s in phases.items()]
    for r in rows:
        r |= {"task": data.condition.task, "n": data.condition.size}
    return rows


def _model_seconds(fits: pd.DataFrame) -> pd.DataFrame:
    """Per (task, n, model) total seconds (phases marked 'incluido' are not double-counted)."""
    real = fits[~fits["phase"].str.contains("incluido")]
    return real.groupby(["task", "n", "model"], as_index=False)["seconds"].sum()


def _interp(ns: np.ndarray, secs: np.ndarray, n: int) -> float:
    """Log-log interpolation of time vs size (the pilot measures every size it estimates)."""
    order = np.argsort(ns)
    ln, ls = np.log(ns[order]), np.log(np.maximum(secs[order], 1e-3))
    return float(np.exp(np.interp(np.log(n), ln, ls)))


def lpt_makespan(durations: list[float], workers: int) -> float:
    loads = [0.0] * workers
    for d in sorted(durations, reverse=True):
        loads[loads.index(min(loads))] += d
    return max(loads)


def estimate(cfg: Config, fits: pd.DataFrame, workers: int) -> list[dict]:
    """Grid duration per scenario, with 1 and with the configured number of repetitions.

    Each repetition costs the same as the original run (same sizes, new subsample), so a
    scenario with R repetitions schedules R copies of every condition.
    """
    per_model = _model_seconds(fits)
    per_cond = per_model.groupby(["task", "n"], as_index=False)["seconds"].sum()
    grid = expand_grid(cfg)
    reps = int(cfg["execution"]["repetitions"])
    scenarios = [
        ("A: tope 2000 (grilla original)", [c for c in grid if c.size <= 2000], 1),
        ("B: grilla aprobada (con 4000)", grid, 1),
        (f"B × {reps} repeticiones (grilla aprobada)", grid, reps),
    ]
    out = []
    for name, conds, r in scenarios:
        durs = []
        for c in conds:
            ref = per_cond[per_cond["task"] == c.task]
            durs.append(_interp(ref["n"].to_numpy(float), ref["seconds"].to_numpy(), c.size))
        durs = durs * r
        out.append(
            {
                "section": "estimacion",
                "scenario": name,
                "conditions": len(conds),
                "repetitions": r,
                "units": len(durs),
                "serial_hours": sum(durs) / 3600,
                f"wall_hours_{workers}_procesos": lpt_makespan(durs, workers) / 3600,
            }
        )
    return out


def reestimate(cfg: Config) -> pd.DataFrame:
    """Recompute the estimate rows of results/piloto_escala.csv from the saved timings."""
    path = cfg.path("results_dir") / "piloto_escala.csv"
    df = pd.read_csv(path)
    fits = df[df["section"] == "ajuste"]
    rows = estimate(cfg, fits, int(cfg["execution"]["n_jobs"]))
    df = pd.concat([df[df["section"] != "estimacion"], pd.DataFrame(rows)], ignore_index=True)
    df.to_csv(path, index=False)
    return df


def run_pilot(cfg: Config, sizes=PILOT_SIZES) -> pd.DataFrame:
    workers = int(cfg["execution"]["n_jobs"])
    feats = feature_names(cfg)
    pool = load_pool(cfg, feats)
    pool_fam = pd.read_parquet(
        cfg.path("processed_dir") / "pool.parquet", columns=["flow_id", "family"]
    )
    test = load_test(cfg, feats)
    datas = {}
    for task, n in itertools.product(("binary", "multiclass"), sizes):
        cond = Condition(task, n, 0.5)
        datas[(task, n)] = condition_data(cfg, cond, pool, test, feats, _split(cfg, pool_fam, cond))

    kern = [kernel_timing(cfg, datas[("binary", n)]) for n in sizes]  # serial, uncontended
    # Largest first so the long jobs start early (same scheduling idea as the grid).
    jobs = sorted(datas.values(), key=lambda d: -d.condition.size)
    fits = Parallel(n_jobs=workers, backend="loky")(delayed(full_condition)(cfg, d) for d in jobs)
    fits = pd.DataFrame([r for rows in fits for r in rows])

    rows = [{"section": "kernel", **k} for k in kern]
    rows += [{"section": "ajuste", **r} for r in fits.to_dict("records")]
    rows += estimate(cfg, fits, workers)
    df = pd.DataFrame(rows)
    df.to_csv(cfg.path("results_dir") / "piloto_escala.csv", index=False)
    return df
