"""Copy the pins in constraints.txt into [tool.uv] constraint-dependencies of both projects.

uv cannot read a constraints file when locking a project, so constraints.txt is the single
source of truth and this script mirrors it into each pyproject.toml.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = [ROOT / "experiment", ROOT / "backend"]
BLOCK = re.compile(r"constraint-dependencies = \[.*?\]", re.S)


def read_constraints() -> list[str]:
    lines = (ROOT / "constraints.txt").read_text().splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def main() -> int:
    pins = read_constraints()
    body = "constraint-dependencies = [\n" + "".join(f'    "{p}",\n' for p in pins) + "]"
    for project in PROJECTS:
        path = project / "pyproject.toml"
        text = path.read_text()
        if not BLOCK.search(text):
            print(f"{path}: missing constraint-dependencies block", file=sys.stderr)
            return 1
        path.write_text(BLOCK.sub(body, text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
