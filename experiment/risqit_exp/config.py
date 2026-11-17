"""Load and validate config/experiment.yaml and expand the experimental grid."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

TASKS = ("binary", "multiclass")
DESIGNS = ("factorial", "two_axes")


class ConfigError(ValueError):
    """Raised when config/experiment.yaml is missing keys or has invalid values."""


@dataclass(frozen=True, order=True)
class Condition:
    task: str
    size: int
    attack_proportion: float

    @property
    def id(self) -> str:
        # e.g. binary_n0250_p05 (proportion as a percentage, zero-padded)
        return f"{self.task}_n{self.size:04d}_p{round(self.attack_proportion * 100):02d}"


@dataclass(frozen=True)
class Config:
    raw: dict[str, Any]
    root: Path

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    @property
    def seed(self) -> int:
        return int(self.raw["seed"])

    def path(self, key: str) -> Path:
        """Absolute path for a `paths` entry (relative ones resolve against the repo root)."""
        p = Path(self.raw["paths"][key])
        return p if p.is_absolute() else self.root / p


def _require(d: dict, keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if k not in d]
    if missing:
        raise ConfigError(f"{where}: faltan las claves {missing}")


def _check_proportions(props: list[float], where: str) -> None:
    for p in props:
        if not 0 < float(p) < 1:
            raise ConfigError(f"{where}: proporción fuera de (0, 1): {p}")


def validate(raw: dict[str, Any]) -> None:
    _require(
        raw,
        (
            "seed",
            "paths",
            "prepare",
            "families",
            "test_set",
            "cv",
            "viability",
            "tasks",
            "smoke",
            "pipeline",
            "models",
            "execution",
        ),
        "config",
    )
    path_keys = ("raw_dir", "processed_dir", "artifacts_dir", "results_dir", "runs_dir")
    _require(raw["paths"], path_keys, "paths")
    _require(raw["test_set"], ("size", "min_per_multiclass_family"), "test_set")
    for task in TASKS:
        if task not in raw["tasks"]:
            raise ConfigError(f"tasks: falta la tarea '{task}'")
        spec = raw["tasks"][task]
        if spec.get("attack_allocation") != "equal":
            raise ConfigError(f"tasks.{task}.attack_allocation debe ser 'equal'")
        design = spec.get("design")
        if design not in DESIGNS:
            raise ConfigError(f"tasks.{task}.design debe ser uno de {DESIGNS}, no {design!r}")
        if design == "factorial":
            _require(spec, ("sizes", "attack_proportions"), f"tasks.{task}")
            _check_proportions(spec["attack_proportions"], f"tasks.{task}")
        else:
            _require(spec, ("volume_axis", "imbalance_axis"), f"tasks.{task}")
            _check_proportions([spec["volume_axis"]["attack_proportion"]], f"tasks.{task}")
            _check_proportions(spec["imbalance_axis"]["attack_proportions"], f"tasks.{task}")


def load_config(path: str | Path = "config/experiment.yaml") -> Config:
    path = Path(path).resolve()
    if not path.exists():
        raise ConfigError(f"No existe el archivo de configuración: {path}")
    raw = yaml.safe_load(path.read_text())
    validate(raw)
    # config/experiment.yaml lives one level below the repository root.
    return Config(raw=raw, root=path.parent.parent)


def config_from_dict(raw: dict[str, Any], root: Path) -> Config:
    validate(raw)
    return Config(raw=raw, root=Path(root))


def expand_task(task: str, spec: dict[str, Any]) -> list[Condition]:
    """Conditions of one task, unique and sorted (a shared cell is trained only once)."""
    cells: set[tuple[int, float]] = set()
    if spec["design"] == "factorial":
        cells = {(int(n), float(p)) for n in spec["sizes"] for p in spec["attack_proportions"]}
    else:
        vol, imb = spec["volume_axis"], spec["imbalance_axis"]
        cells |= {(int(n), float(vol["attack_proportion"])) for n in vol["sizes"]}
        cells |= {(int(imb["size"]), float(p)) for p in imb["attack_proportions"]}
    return sorted(Condition(task, n, p) for n, p in cells)


def expand_grid(cfg: Config) -> list[Condition]:
    return [c for task in TASKS for c in expand_task(task, cfg["tasks"][task])]


def smoke_conditions(cfg: Config) -> list[Condition]:
    smoke = cfg["smoke"]
    return [Condition(t, int(smoke["size"]), float(smoke["attack_proportion"])) for t in TASKS]
