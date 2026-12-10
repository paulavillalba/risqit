"""The NIDS's simulated stream (contract 5.0.0) on a SYNTHETIC processed folder: it never
contains a flow of the common test set nor of any training subsample."""

import copy
import json

import numpy as np
import pandas as pd
import pytest

from risqit_exp.config import config_from_dict, load_config
from risqit_exp.fingerprint import file_sha256
from risqit_exp.stream import StreamError, build_stream
from tests.synthetic import ROOT

FEATURES = ["f_sintetico_a", "f_sintetico_b", "f_sintetico_c"]


def _frame(ids, labels, rng):
    frame = pd.DataFrame({"flow_id": np.asarray(ids, dtype=np.int64)})
    for f in FEATURES:
        frame[f] = rng.normal(size=len(ids)).astype("float32")
    frame["label_multiclass"] = labels
    return frame


@pytest.fixture
def processed(tmp_path):
    rng = np.random.default_rng(5)
    folder = tmp_path / "processed"
    (folder / "splits").mkdir(parents=True)
    labels = ["Benigno", "DoS", "PortScan", None]  # None: Infiltración/Heartbleed
    pool = _frame(range(100, 300), [labels[i % 4] for i in range(200)], rng)
    test = _frame(range(1, 21), ["Benigno"] * 20, rng)
    # Two traps: a pool row with a test flow_id, and a pool row identical to a test row.
    pool.loc[0, "flow_id"] = 5
    pool.loc[1, FEATURES] = test.loc[3, FEATURES].to_numpy()
    pool.to_parquet(folder / "pool.parquet", index=False)
    test.drop(columns="label_multiclass").to_parquet(folder / "test.parquet", index=False)
    (folder / "schema.json").write_text(
        json.dumps({"features": [{"name": f} for f in FEATURES], "synthetic": True})
    )
    pd.DataFrame({"flow_id": [102, 103, 104]}).to_parquet(
        folder / "splits" / "binary_n0250_p50__r0.parquet", index=False
    )
    pd.DataFrame({"flow_id": [104, 150]}).to_parquet(
        folder / "splits" / "multiclass_n0250_p50__r3.parquet", index=False
    )
    raw = copy.deepcopy(load_config(ROOT / "config" / "experiment.yaml").raw)
    raw["paths"]["processed_dir"] = str(folder)
    return config_from_dict(raw, tmp_path), folder


def test_stream_excludes_the_test_set_and_every_training_subsample(processed):
    cfg, folder = processed
    manifest = build_stream(cfg)
    out = cfg.root / "data" / "stream"
    stream = pd.read_parquet(out / "stream.parquet")
    test = pd.read_parquet(folder / "test.parquet")
    ids = set(stream["flow_id"])
    assert not ids & set(test["flow_id"])  # by flow_id
    assert not ids & {102, 103, 104, 150}  # every split, both tasks, any repetition
    test_rows = {tuple(r) for r in test[FEATURES].to_numpy(np.float32)}
    assert not any(tuple(r) in test_rows for r in stream[FEATURES].to_numpy(np.float32))
    assert set(stream["family"]) <= {"Benigno", "DoS", "PortScan"}
    excluded = manifest["excluded"]
    assert excluded["conjunto_de_prueba_por_flow_id"] == 1
    assert excluded["conjunto_de_prueba_por_contenido"] == 1
    assert excluded["sin_etiqueta_de_tarea"] == 50
    assert excluded["particiones"] == 2
    assert (
        manifest["rows"] == len(stream) == 200 - 50 - 2 - excluded["submuestras_de_entrenamiento"]
    )
    assert manifest["sha256"] == file_sha256(out / "stream.parquet")
    assert manifest["features"] == FEATURES and manifest["synthetic"] is False
    assert list(stream.columns) == ["flow_id", "family", *FEATURES]
    # deterministic order (seed 42)
    again = build_stream(cfg)
    assert again["sha256"] == manifest["sha256"]


def test_stream_needs_the_splits(processed):
    cfg, folder = processed
    for f in (folder / "splits").glob("*.parquet"):
        f.unlink()
    with pytest.raises(StreamError, match="particiones"):
        build_stream(cfg)


def test_stream_rows_limit(processed):
    cfg, _ = processed
    cfg.raw["stream"] = {"rows": 10}
    assert build_stream(cfg)["rows"] == 10
