import copy
from pathlib import Path

import pytest

from risqit_exp.config import (
    Condition,
    ConfigError,
    config_from_dict,
    expand_grid,
    expand_task,
    load_config,
    smoke_conditions,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def cfg():
    return load_config(ROOT / "config" / "experiment.yaml")


def test_root_resolves_to_repository(cfg):
    assert cfg.root == ROOT
    assert cfg.path("raw_dir") == ROOT / "data" / "raw"


def test_binary_factorial_has_20_conditions(cfg):
    conds = expand_task("binary", cfg["tasks"]["binary"])
    assert len(conds) == 20
    assert {c.size for c in conds} == {250, 500, 1000, 2000, 4000}
    assert {c.attack_proportion for c in conds} == {0.5, 0.2, 0.1, 0.05}


def test_multiclass_two_axes_has_8_conditions_with_shared_cell_once(cfg):
    conds = expand_task("multiclass", cfg["tasks"]["multiclass"])
    assert len(conds) == 8
    assert Condition("multiclass", 4000, 0.5) in conds
    assert sum(1 for c in conds if (c.size, c.attack_proportion) == (2000, 0.5)) == 1


def test_grid_ids_are_unique_and_readable(cfg):
    ids = [c.id for c in expand_grid(cfg)]
    assert len(ids) == len(set(ids)) == 28
    assert "binary_n0250_p05" in ids and "multiclass_n2000_p50" in ids


def test_smoke_is_250_at_50_percent_for_both_tasks(cfg):
    assert [c.id for c in smoke_conditions(cfg)] == ["binary_n0250_p50", "multiclass_n0250_p50"]


def test_invalid_design_is_rejected(cfg):
    raw = copy.deepcopy(cfg.raw)
    raw["tasks"]["binary"]["design"] = "random"
    with pytest.raises(ConfigError, match="design"):
        config_from_dict(raw, ROOT)


def test_out_of_range_proportion_is_rejected(cfg):
    raw = copy.deepcopy(cfg.raw)
    raw["tasks"]["multiclass"]["imbalance_axis"]["attack_proportions"] = [0.5, 1.2]
    with pytest.raises(ConfigError, match="proporción"):
        config_from_dict(raw, ROOT)


def test_missing_section_is_rejected(cfg):
    raw = copy.deepcopy(cfg.raw)
    del raw["test_set"]
    with pytest.raises(ConfigError, match="test_set"):
        config_from_dict(raw, ROOT)


def test_non_equal_attack_allocation_is_rejected(cfg):
    raw = copy.deepcopy(cfg.raw)
    raw["tasks"]["binary"]["attack_allocation"] = "natural"
    with pytest.raises(ConfigError, match="attack_allocation"):
        config_from_dict(raw, ROOT)


def test_five_repetitions_and_two_in_smoke(cfg):
    assert cfg["execution"]["repetitions"] == 5
    assert cfg["smoke"]["repetitions"] == 2
