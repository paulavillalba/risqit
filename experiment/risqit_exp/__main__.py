"""Command-line entry point: `python -m risqit_exp <command>`."""

import argparse
import json
import logging
import sys

from risqit_exp.config import load_config

# Commands not implemented yet -> increment in which they arrive (docs/PLAN.md).
PENDING = {
    "grid-smoke": 2,
    "grid": 2,
    "reference": 2,
    "stats": 3,
    "report": 3,
}


def _prepare(cfg) -> int:
    from risqit_exp.prepare import run_prepare

    summary = run_prepare(cfg)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="risqit_exp", description="Módulo experimental de RisQit")
    parser.add_argument("command", choices=sorted(["prepare", *PENDING]))
    parser.add_argument("--config", default="config/experiment.yaml")
    args = parser.parse_args(argv)
    if args.command in PENDING:
        print(
            f"'{args.command}' todavía no está implementado (incremento {PENDING[args.command]}).",
            file=sys.stderr,
        )
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)
    return _prepare(cfg)


if __name__ == "__main__":
    sys.exit(main())
