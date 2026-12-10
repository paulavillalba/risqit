"""Retraining base (item 9) on a SYNTHETIC processed folder: the reference training subsample of
repetition 0 for each multiclass condition, never with a flow of the common test set."""

import pandas as pd
import pytest

from risqit_exp.fingerprint import file_sha256
from risqit_exp.retrain_base import RetrainBaseError, build_retrain_base
from tests.test_stream import FEATURES, processed  # noqa: F401  (fixture)


def _split(folder, name, ids, labels):
    pd.DataFrame({"flow_id": ids, "label": labels, "fold": [0] * len(ids)}).to_parquet(
        folder / "splits" / f"{name}.parquet", index=False
    )


def test_base_is_the_r0_multiclass_subsample_without_the_test_set(processed):  # noqa: F811
    cfg, folder = processed
    _split(folder, "multiclass_n0250_p50__r0", [110, 111, 112, 113], ["Benigno", "DoS"] * 2)
    _split(folder, "multiclass_n0250_p50__r1", [120, 121], ["Benigno", "DoS"])  # not r0
    index = build_retrain_base(cfg)
    out = cfg.root / "data" / "retrain"
    assert list(index["conditions"]) == ["multiclass_n0250_p50"]
    entry = index["conditions"]["multiclass_n0250_p50"]
    base = pd.read_parquet(out / "multiclass_n0250_p50.parquet")
    assert list(base.columns) == ["flow_id", "label", *FEATURES]
    assert base["flow_id"].tolist() == [110, 111, 112, 113]
    assert entry["rows"] == 4 and entry["size"] == 250 and entry["attack_proportion"] == 0.5
    assert entry["sha256"] == file_sha256(out / "multiclass_n0250_p50.parquet")
    assert index["features"] == FEATURES


def test_a_split_with_a_test_row_is_refused(processed):  # noqa: F811
    cfg, folder = processed
    # pool row 101 was made identical to a test row by the fixture (content trap)
    _split(folder, "multiclass_n0250_p50__r0", [101, 110], ["Benigno", "DoS"])
    with pytest.raises(RetrainBaseError, match="conjunto de prueba"):
        build_retrain_base(cfg)
