"""Shared libraries must be pinned identically in constraints.txt, both pyprojects and both locks."""

import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ("experiment", "backend")


def _constraints() -> dict[str, str]:
    pins = {}
    for line in (ROOT / "constraints.txt").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, version = line.split("==")
            pins[name.strip()] = version.strip()
    return pins


def _lock_versions(project: str) -> dict[str, str]:
    lock = tomllib.loads((ROOT / project / "uv.lock").read_text())
    return {pkg["name"]: pkg["version"] for pkg in lock["package"] if "version" in pkg}


def _pyproject(project: str) -> dict:
    return tomllib.loads((ROOT / project / "pyproject.toml").read_text())


def test_constraints_file_is_not_empty():
    pins = _constraints()
    for required in ("scikit-learn", "xgboost-cpu", "qiskit", "qiskit-machine-learning"):
        assert required in pins


@pytest.mark.parametrize("project", PROJECTS)
def test_pyproject_mirrors_constraints(project):
    declared = _pyproject(project)["tool"]["uv"]["constraint-dependencies"]
    assert sorted(declared) == sorted(f"{n}=={v}" for n, v in _constraints().items()), (
        "Run `make lock` after editing constraints.txt"
    )


@pytest.mark.parametrize("project", PROJECTS)
def test_lock_matches_constraints(project):
    locked = _lock_versions(project)
    for name, version in _constraints().items():
        assert locked.get(name) == version, f"{project}/uv.lock: {name}={locked.get(name)}"


def test_both_locks_share_identical_versions():
    exp, back = (_lock_versions(p) for p in PROJECTS)
    for name in _constraints():
        assert exp[name] == back[name], name


@pytest.mark.parametrize("project", PROJECTS)
def test_direct_dependencies_are_exactly_pinned(project):
    data = _pyproject(project)
    deps = data["project"]["dependencies"] + data["dependency-groups"]["dev"]
    for dep in deps:
        spec = str(Requirement(dep).specifier)
        assert spec.startswith("==") and "," not in spec, f"{project}: {dep} is not pinned"
