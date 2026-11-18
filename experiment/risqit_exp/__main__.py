"""Command-line entry point: `python -m risqit_exp <command>`."""

import argparse
import json
import logging
import sys

from risqit_exp.config import load_config

# Commands not implemented yet -> increment in which they arrive (docs/PLAN.md).
PENDING = {
    "stats": 3,
    "report": 3,
}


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

    if smoke:
        conds, reps = smoke_conditions(cfg), int(cfg["smoke"]["repetitions"])
    else:
        conds, reps = expand_grid(cfg), int(cfg["execution"]["repetitions"])
    summary = run_grid(cfg, conds, reps)
    return 1 if summary["failed"] else 0


def _grid_status(cfg) -> int:
    from risqit_exp.status import status_main

    return status_main(cfg)


def _reference(cfg) -> int:
    from risqit_exp.reference import run_reference

    print(run_reference(cfg).to_string(index=False))
    return 0


def _grid_summary(cfg) -> int:
    from risqit_exp.summary import grid_summary

    f1, times = grid_summary(cfg)
    print(f"{len(f1)} filas de F1 y {len(times)} filas de tiempos en {cfg.path('results_dir')}")
    return 0


COMMANDS = {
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
    args = parser.parse_args(argv)
    if args.command in PENDING:
        print(
            f"'{args.command}' todavía no está implementado (incremento {PENDING[args.command]}).",
            file=sys.stderr,
        )
        return 2
    from risqit_exp.runtime import limit_threads

    limit_threads(int(load_config(args.config)["execution"]["threads_per_model"]))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)
    return COMMANDS[args.command](cfg)


if __name__ == "__main__":
    sys.exit(main())
