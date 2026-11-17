"""The Colab contingency notebook must reuse the package, never copy its code (task 2.10)."""

import json
from pathlib import Path

NB = Path(__file__).resolve().parents[1] / "colab_runner.ipynb"


def _code_cells():
    nb = json.loads(NB.read_text())
    assert nb["nbformat"] == 4
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]


def test_notebook_installs_the_locked_environment():
    code = "\n".join(_code_cells())
    assert "uv sync --frozen --project experiment" in code


def test_notebook_calls_the_cli_and_defines_no_experiment_code():
    code = "\n".join(_code_cells())
    assert "python -m risqit_exp grid" in code
    assert "def " not in code and "class " not in code
    assert "import risqit_exp" not in code and "from risqit_exp" not in code


def test_notebook_has_no_outputs_or_secrets():
    nb = json.loads(NB.read_text())
    assert all(not c.get("outputs") for c in nb["cells"] if c["cell_type"] == "code")
    assert "ghp_" not in NB.read_text() and "github_pat_" not in NB.read_text()
