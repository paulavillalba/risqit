"""Command-line entry point: `python -m risqit_exp <command>`."""

import argparse
import json
import logging
import sys

from risqit_exp.config import load_config

# Commands not implemented yet -> increment in which they arrive (docs/PLAN.md).
PENDING: dict[str, int] = {}


def _prepare(cfg) -> int:
    from risqit_exp.prepare import run_prepare

    summary = run_prepare(cfg)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def _splits(cfg) -> int:
    from risqit_exp.splits import generate_splits

    index = generate_splits(cfg)
    for uid, e in index["units"].items():
        counts = ", ".join(f"{k}={v}" for k, v in e["class_counts"].items())
        print(f"{uid:28s} seed={e['seed']} {e['status']:9s} {counts} {e['reason']}")
    inviable = [uid for uid, e in index["units"].items() if e["status"] != "ok"]
    if inviable:
        print(f"ATENCIÓN: unidades inviables: {', '.join(inviable)}", file=sys.stderr)
    return 0


def _clipping(cfg) -> int:
    from risqit_exp.clipping import clipping_report

    df = clipping_report(cfg)
    summary = df.groupby(["condicion", df["particion"].str.startswith("validacion")])[
        "porcentaje_recortado"
    ].agg(["mean", "max"])
    print(summary.round(3).to_string())
    return 0


def _pilot(cfg) -> int:
    from risqit_exp.pilot import run_pilot

    df = run_pilot(cfg)
    print(df.to_string())
    return 0


def _pilot_estimate(cfg) -> int:
    from risqit_exp.pilot import reestimate

    df = reestimate(cfg)
    print(df[df["section"] == "estimacion"].dropna(axis=1, how="all").to_string(index=False))
    return 0


def _grid(cfg, smoke: bool) -> int:
    from risqit_exp.config import expand_grid, smoke_conditions
    from risqit_exp.harness import run_grid
    from risqit_exp.run import ALL_MODELS

    if smoke:
        conds, reps = smoke_conditions(cfg), int(cfg["smoke"]["repetitions"])
    else:
        conds, reps = expand_grid(cfg), int(cfg["execution"]["repetitions"])
    if _ARGS is not None and _ARGS.grid_reps:
        reps = int(_ARGS.grid_reps)
    keys = tuple(_ARGS.grid_models) if _ARGS is not None and _ARGS.grid_models else ALL_MODELS
    summary = run_grid(cfg, conds, reps, keys=keys)
    return 1 if summary["failed"] else 0


def _archive_kernel(cfg) -> int:
    from risqit_exp.kernel_ext import archive_original_kernel

    print(json.dumps(archive_original_kernel(cfg), indent=2, ensure_ascii=False))
    return 0


def _kernel_check(cfg) -> int:
    from risqit_exp.export import write_json_atomic
    from risqit_exp.kernel_ext import kernel_check

    stage = (_ARGS.stage if _ARGS is not None and _ARGS.stage else "A").upper()
    reps = [0] if stage == "A" else list(range(int(cfg["execution"]["repetitions"])))
    out = kernel_check(cfg, reps, stage)
    write_json_atomic(cfg.path("runs_dir") / f"kernel_check_{stage}.json", out)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if out["pasa"] else 3


def _imbalance(cfg) -> int:
    from risqit_exp.harness import run_grid
    from risqit_exp.kernel_ext import imbalance_conditions, imbalance_config

    sub = imbalance_config(cfg)
    summary = run_grid(
        sub,
        imbalance_conditions(cfg),
        int(cfg["imbalance_analysis"]["repetitions"]),
        baselines=False,
    )
    return 1 if summary["failed"] else 0


def _imbalance_status(cfg) -> int:
    from risqit_exp.status import imbalance_status_main

    return imbalance_status_main(cfg)


def _grid_status(cfg) -> int:
    from risqit_exp.status import status_main

    return status_main(cfg)


def _reference(cfg) -> int:
    from risqit_exp.reference import MODELS, TASKS, run_reference

    tasks, models = _ARGS.ref_task or TASKS, _ARGS.ref_model or MODELS
    print(run_reference(cfg, tasks=tuple(tasks), models=tuple(models)).to_string(index=False))
    return 0


def _grid_summary(cfg) -> int:
    from risqit_exp.summary import grid_summary

    f1, times = grid_summary(cfg)
    print(f"{len(f1)} filas de F1 y {len(times)} filas de tiempos en {cfg.path('results_dir')}")
    return 0


def _stats(cfg) -> int:
    from risqit_exp.stats import run_stats

    print(json.dumps(run_stats(cfg), indent=2, ensure_ascii=False))
    return 0


def _report(cfg) -> int:
    from risqit_exp.report import run_report

    print(json.dumps(run_report(cfg), indent=2, ensure_ascii=False))
    return 0


_ARGS = None


def _stream(cfg) -> int:
    from risqit_exp.stream import build_stream

    manifest = build_stream(cfg)
    print(json.dumps({k: manifest[k] for k in ("rows", "excluded", "sha256")}, indent=2))
    return 0


def _retrain_base(cfg) -> int:
    from risqit_exp.retrain_base import build_retrain_base

    index = build_retrain_base(cfg)
    print(json.dumps({k: v["rows"] for k, v in index["conditions"].items()}, indent=2))
    return 0


COMMANDS = {
    "stream": _stream,
    "retrain-base": _retrain_base,
    "stats": _stats,
    "report": _report,
    "archive-original-kernel": _archive_kernel,
    "kernel-check": _kernel_check,
    "imbalance": _imbalance,
    "imbalance-status": _imbalance_status,
    "grid-summary": _grid_summary,
    "reference": _reference,
    "grid-status": _grid_status,
    "grid-smoke": lambda cfg: _grid(cfg, smoke=True),
    "grid": lambda cfg: _grid(cfg, smoke=False),
    "prepare": _prepare,
    "splits": _splits,
    "clipping": _clipping,
    "pilot": _pilot,
    "pilot-estimate": _pilot_estimate,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="risqit_exp", description="Módulo experimental de RisQit")
    parser.add_argument("command", choices=sorted([*COMMANDS, *PENDING]))
    parser.add_argument("--config", default="config/experiment.yaml")
    parser.add_argument(
        "--task",
        dest="ref_task",
        action="append",
        choices=["binary", "multiclass"],
        help="reference: solo esta tarea (repetible)",
    )
    parser.add_argument(
        "--model",
        dest="ref_model",
        action="append",
        choices=["rf", "xgb"],
        help="reference: solo este modelo (repetible)",
    )
    parser.add_argument(
        "--models",
        dest="grid_models",
        nargs="+",
        choices=["rf", "xgb", "qsvc", "svm"],
        help="grid: solo estos modelos",
    )
    parser.add_argument(
        "--repetitions",
        dest="grid_reps",
        type=int,
        help="grid: repeticiones 0..N-1 (las ya hechas se saltean)",
    )
    parser.add_argument("--stage", choices=["A", "B", "a", "b"], help="kernel-check: etapa")
    args = parser.parse_args(argv)
    global _ARGS
    _ARGS = args
    if args.command in PENDING:
        print(
            f"'{args.command}' todavía no está implementado (incremento {PENDING[args.command]}).",
            file=sys.stderr,
        )
        return 2
    from risqit_exp.runtime import limit_threads

    raw = load_config(args.config)
    # The grid trains every model single-threaded (P10). The reference is multithreaded by
    # design: XGBoost uses OpenMP, which the single-thread cap would silently override.
    threads = (
        raw["reference"]["n_jobs"]
        if args.command == "reference"
        else raw["execution"]["threads_per_model"]
    )
    limit_threads(int(threads))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)
    return COMMANDS[args.command](cfg)


if __name__ == "__main__":
    sys.exit(main())
