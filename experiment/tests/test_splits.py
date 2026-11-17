"""Subsamples, viability and folds on a SYNTHETIC pool (random ids, no real data)."""

import copy
import json

import numpy as np
import pandas as pd
import pytest

from risqit_exp.config import Condition, config_from_dict, expand_grid, load_config
from risqit_exp.labels import MULTICLASS_FAMILIES
from risqit_exp.splits import (
    condition_rng,
    family_quotas,
    generate_splits,
    load_condition_split,
    make_condition_split,
)
from tests.synthetic import ROOT

# SYNTHETIC pool sizes per family, shaped like the real pool's imbalance.
SYNTHETIC_POOL = {
    "Benigno": 20000,
    "DoS": 4000,
    "DDoS": 2500,
    "PortScan": 500,
    "FuerzaBruta": 600,
    "Web": 450,
    "Botnet": 400,
    "Infiltracion": 30,
    "Heartbleed": 8,
}


def synthetic_pool(counts=SYNTHETIC_POOL) -> pd.DataFrame:
    fams = np.concatenate([[f] * n for f, n in counts.items()])
    ids = np.random.default_rng(0).permutation(len(fams)) * 3 + 11  # non-contiguous ids
    return pd.DataFrame({"flow_id": ids.astype(np.int64), "family": fams})


@pytest.fixture
def cfg(tmp_path):
    raw = copy.deepcopy(load_config(ROOT / "config" / "experiment.yaml").raw)
    raw["paths"]["processed_dir"] = str(tmp_path / "processed")
    return config_from_dict(raw, ROOT)


def split(cond, pool=None, alloc=None, min_per_class=10):
    alloc = alloc or "equal"
    pool = synthetic_pool() if pool is None else pool
    return make_condition_split(pool, cond, 42, alloc, 5, min_per_class)


# ----------------------------------------------------------------------------- quotas


def test_binary_quota_rounds_by_largest_remainder():
    q = family_quotas(Condition("binary", 250, 0.05), SYNTHETIC_POOL, "equal")
    assert q["Benigno"] == 238
    assert sum(v for f, v in q.items() if f != "Benigno") == 12


def test_binary_attack_is_split_equally_and_skips_excluded_families():
    # P4 superseded (17/11): binary uses the same equal split as multiclass.
    q = family_quotas(Condition("binary", 2000, 0.5), SYNTHETIC_POOL, "equal")
    assert [q[f] for f in MULTICLASS_FAMILIES] == [167, 167, 167, 167, 166, 166]
    assert "Infiltracion" not in q and "Heartbleed" not in q


def test_unknown_allocation_is_rejected():
    with pytest.raises(ValueError):
        family_quotas(Condition("binary", 250, 0.5), SYNTHETIC_POOL, "natural")


def test_excluded_families_are_never_sampled():
    pool = synthetic_pool()
    for cond in (Condition("binary", 2000, 0.5), Condition("multiclass", 2000, 0.5)):
        assert not split(cond, pool).frame["family"].isin(["Infiltracion", "Heartbleed"]).any()


def test_multiclass_attack_is_split_equally_among_six_families():
    q = family_quotas(Condition("multiclass", 2000, 0.05), SYNTHETIC_POOL, "equal")
    attack = [q[f] for f in MULTICLASS_FAMILIES]
    assert sum(attack) == 100 and max(attack) - min(attack) <= 1
    assert "Infiltracion" not in q and "Heartbleed" not in q


def test_every_grid_condition_has_quotas_summing_to_its_size():
    cfg = load_config(ROOT / "config" / "experiment.yaml")
    for c in expand_grid(cfg):
        alloc = cfg["tasks"][c.task]["attack_allocation"]
        assert sum(family_quotas(c, SYNTHETIC_POOL, alloc).values()) == c.size


# ----------------------------------------------------------------------------- sampling


def test_class_counts_match_quotas_and_ids_come_from_pool():
    pool = synthetic_pool()
    s = split(Condition("multiclass", 1000, 0.5), pool)
    assert s.ok
    got = s.frame["family"].value_counts().to_dict()
    assert got == s.family_quotas
    assert set(s.frame["flow_id"]) <= set(pool["flow_id"])
    assert s.frame["flow_id"].is_unique


def test_binary_labels_collapse_attack_families():
    s = split(Condition("binary", 500, 0.2))
    assert set(s.frame["label"]) == {"Benigno", "Ataque"}
    assert (s.frame["label"] == "Ataque").sum() == 100


def test_folds_are_disjoint_complete_and_stratified():
    s = split(Condition("multiclass", 2000, 0.05))
    f = s.frame
    assert sorted(f["fold"].unique()) == [0, 1, 2, 3, 4]
    per_fold = f.groupby(["fold", "label"]).size().unstack()
    assert per_fold.notna().all().all()  # every class in every validation fold
    assert (per_fold.max() - per_fold.min()).max() <= 1


def test_conditions_use_independent_reproducible_streams():
    a, b = Condition("binary", 250, 0.5), Condition("multiclass", 250, 0.5)
    assert condition_rng(42, a).integers(1 << 30) == condition_rng(42, a).integers(1 << 30)
    assert condition_rng(42, a).integers(1 << 30) != condition_rng(42, b).integers(1 << 30)


# ----------------------------------------------------------------------------- viability


def test_condition_with_too_few_per_class_is_inviable():
    s = split(Condition("binary", 100, 0.05))  # 5 attacks < 10
    assert s.status == "inviable" and s.frame is None
    assert "Ataque: 5" in s.reason


def test_condition_exceeding_pool_is_inviable():
    pool = synthetic_pool({**SYNTHETIC_POOL, "Botnet": 50})
    s = split(Condition("multiclass", 2000, 0.5), pool)  # needs 167 Botnet rows
    assert s.status == "inviable" and "Botnet" in s.reason


# ----------------------------------------------------------------------------- outputs


def test_generate_splits_twice_gives_identical_fingerprints(cfg):
    pool = synthetic_pool()
    a = generate_splits(cfg, pool=pool, repetitions=2)
    b = generate_splits(cfg, pool=pool, repetitions=2)
    assert a == b
    assert len(a["units"]) == 28 * 2
    assert all(e["status"] == "ok" for e in a["units"].values())


def test_repetitions_use_seed_plus_r_and_differ(cfg):
    cond = Condition("multiclass", 500, 0.5)
    index = generate_splits(cfg, conditions=[cond], pool=synthetic_pool(), repetitions=3)
    units = [index["units"][f"{cond.id}__r{r}"] for r in range(3)]
    assert [u["seed"] for u in units] == [42, 43, 44]
    assert len({u["sample_sha256"] for u in units}) == 3  # different subsamples
    assert all(u["class_counts"] == units[0]["class_counts"] for u in units)  # same quotas


def test_repetition_zero_matches_the_base_seed_split(cfg):
    cond, pool = Condition("binary", 500, 0.2), synthetic_pool()
    generate_splits(cfg, conditions=[cond], pool=pool, repetitions=1)
    saved = load_condition_split(cfg, cond, 0)
    direct = make_condition_split(pool, cond, 42, "equal", 5, 10).frame
    pd.testing.assert_frame_equal(saved, direct)


def test_index_accumulates_units_across_calls(cfg):
    pool = synthetic_pool()
    generate_splits(cfg, conditions=[Condition("binary", 250, 0.5)], pool=pool, repetitions=2)
    index = generate_splits(
        cfg, conditions=[Condition("binary", 500, 0.5)], pool=pool, repetitions=1
    )
    assert set(index["units"]) == {
        "binary_n0250_p50__r0",
        "binary_n0250_p50__r1",
        "binary_n0500_p50__r0",
    }


def test_index_records_fingerprints_and_files(cfg):
    index = generate_splits(
        cfg, conditions=[Condition("binary", 250, 0.5)], pool=synthetic_pool(), repetitions=1
    )
    e = index["units"]["binary_n0250_p50__r0"]
    assert set(e["folds_sha256"]) == {"0", "1", "2", "3", "4"}
    assert len(e["sample_sha256"]) == 64
    saved = json.loads((cfg.path("processed_dir") / "splits" / "index.json").read_text())
    assert saved == index


def test_inviable_condition_is_recorded_without_a_file(cfg):
    cond = Condition("binary", 100, 0.05)
    index = generate_splits(cfg, conditions=[cond], pool=synthetic_pool(), repetitions=1)
    assert index["units"][f"{cond.id}__r0"]["status"] == "inviable"
    assert not (cfg.path("processed_dir") / "splits" / f"{cond.id}__r0.parquet").exists()
