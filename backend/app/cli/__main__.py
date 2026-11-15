"""Admin CLI: `python -m app.cli <command>`. `create-admin` arrives in increment 4."""

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="Administración de RisQit")
    parser.add_argument("command", choices=["create-admin"])
    parser.parse_args(argv)
    print("'create-admin' todavía no está implementado (incremento 4).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
