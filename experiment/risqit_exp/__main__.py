"""Command-line entry point: `python -m risqit_exp <command>`."""

import argparse
import sys

# Command -> increment in which it is implemented (docs/PLAN.md).
COMMANDS = {
    "prepare": 1,
    "grid-smoke": 2,
    "grid": 2,
    "reference": 2,
    "stats": 3,
    "report": 3,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="risqit_exp", description="Módulo experimental de RisQit")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--config", default="config/experiment.yaml")
    args = parser.parse_args(argv)
    print(
        f"'{args.command}' todavía no está implementado (incremento {COMMANDS[args.command]}).",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
