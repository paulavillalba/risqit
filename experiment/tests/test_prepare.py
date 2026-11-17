"""Data preparation on a SYNTHETIC dataset (see tests/synthetic.py)."""

import json

import numpy as np
import pandas as pd
import pytest

from risqit_exp.allocation import largest_remainder
from risqit_exp.labels import FAMILY_OF, MULTICLASS_FAMILIES, UnknownLabelError, correct_label
from risqit_exp.prepare import (
    PrepareError,
    clean,
    compute_test_quotas,
    load_raw,
    run_prepare,
)
from tests.synthetic import BASE_COUNTS, EXPECTED_REMOVALS, synthetic_config


@pytest.fixture
def cfg(tmp_path):
    return synthetic_config(tmp_path)


@pytest.fixture
def prepared(cfg):
    summary = run_prepare(cfg)
    out = cfg.path("processed_dir")
    return {
        "summary": summary,
        "pool": pd.read_parquet(out / "pool.parquet"),
        "test": pd.read_parquet(out / "test.parquet"),
        "schema": json.loads((out / "schema.json").read_text()),
        "log": pd.read_csv(cfg.path("results_dir") / "depuracion.csv"),
    }


# ----------------------------------------------------------------------------- loading


def test_headers_are_stripped_and_labels_corrected(cfg):
    df, files = load_raw(cfg.path("raw_dir"))
    assert [f.name for f in files] == ["A-day.csv", "B-day.csv"]
    assert "Flow Duration" in df.columns and " Flow Duration" not in df.columns
    assert "Fwd Header Length.1" in df.columns  # the repeated column, before cleaning
    assert "Web Attack - XSS" in set(df["label_original"])
    assert not any("�" in lab for lab in df["label_original"])


def test_flow_id_is_assigned_in_file_and_row_order_before_cleaning(cfg):
    df, _ = load_raw(cfg.path("raw_dir"))
    assert df["flow_id"].tolist() == list(range(len(df)))


def test_unknown_label_fails_loudly():
    with pytest.raises(UnknownLabelError):
        correct_label("Web Attack ? Something New")


def test_every_correctable_label_has_a_family():
    for raw in BASE_COUNTS:
        assert correct_label(raw) in FAMILY_OF


# ----------------------------------------------------------------------------- cleaning


def test_each_rule_removes_the_exact_rows_per_class(cfg):
    _, clog, _ = clean(load_raw(cfg.path("raw_dir"))[0], cfg)
    log = clog.to_frame()
    for rule, expected in EXPECTED_REMOVALS.items():
        got = log[log["regla"] == rule].set_index("clase")["filas_eliminadas"]
        nonzero = {k: int(v) for k, v in got.items() if v}
        assert nonzero == expected, rule


def test_column_rules_are_logged(cfg):
    df, clog, info = clean(load_raw(cfg.path("raw_dir"))[0], cfg)
    log = clog.to_frame().set_index("regla")
    assert log.loc["columna_duplicada", "columnas_eliminadas"] == "Fwd Header Length.1"
    assert log.loc["columnas_identificadoras", "columnas_eliminadas"] == "(ninguna encontrada)"
    assert log.loc["puerto_destino", "columnas_eliminadas"] == "Destination Port"
    assert log.loc["columnas_constantes", "columnas_eliminadas"] == "Bwd PSH Flags"
    assert info["duplicate_columns_identical"] == {"Fwd Header Length.1": True}
    for col in ("Destination Port", "Fwd Header Length.1", "Bwd PSH Flags"):
        assert col not in df.columns


def test_rule_order_is_columns_then_rows_then_constants(cfg):
    _, clog, _ = clean(load_raw(cfg.path("raw_dir"))[0], cfg)
    order = list(dict.fromkeys(clog.to_frame()["regla"]))
    assert order == [
        "columna_duplicada",
        "columnas_identificadoras",
        "puerto_destino",
        "infinitos_o_nulos",
        "duplicados_exactos",
        "duplicados_contradictorios",
        "columnas_constantes",
    ]


def test_dedup_runs_in_float64_and_storage_is_float32(cfg):
    df, _, info = clean(load_raw(cfg.path("raw_dir"))[0], cfg)
    # 100000001 and 100000002 are equal in float32 but distinct in float64: both survive.
    near = df[(df["label_original"] == "BENIGN") & (df["Total Fwd Packets"] == 3)]
    assert len(near) == 2
    assert all(df[c].dtype == np.float32 for c in info["features"])


def test_clean_counts_match_inputs_minus_removals(cfg):
    df, _, _ = clean(load_raw(cfg.path("raw_dir"))[0], cfg)
    counts = df["label_original"].value_counts()
    assert counts["BENIGN"] == BASE_COUNTS["BENIGN"] + 2  # + the float32 near-twins
    assert counts["PortScan"] == BASE_COUNTS["PortScan"]
    assert counts["Bot"] == BASE_COUNTS["Bot"]
    assert np.isfinite(df.select_dtypes("number").to_numpy()).all()


# ----------------------------------------------------------------------------- allocation


def test_largest_remainder_sums_to_total_and_breaks_ties_by_order():
    q = largest_remainder(10, {"a": 1, "b": 1, "c": 1})
    assert sum(q.values()) == 10 and q == {"a": 4, "b": 3, "c": 3}
    assert largest_remainder(13, {"x": 0.5, "y": 0.5}) == {"x": 7, "y": 6}


def test_test_quotas_apply_floor_and_take_it_from_benign():
    counts = {
        "Benigno": 9000,
        "DoS": 600,
        "DDoS": 300,
        "PortScan": 50,
        "FuerzaBruta": 30,
        "Web": 20,
        "Botnet": 10,
        "Infiltracion": 3,
        "Heartbleed": 1,
    }
    q = compute_test_quotas(counts, size=1000, floor=8)
    assert sum(q.values()) == 1000
    assert all(q[f] >= 8 for f in MULTICLASS_FAMILIES)
    assert q["Benigno"] < round(1000 * 9000 / sum(counts.values()))


def test_test_quotas_fail_when_a_family_cannot_reach_the_floor():
    with pytest.raises(PrepareError):
        compute_test_quotas(
            {
                "Benigno": 100,
                "DoS": 3,
                "DDoS": 50,
                "PortScan": 50,
                "FuerzaBruta": 50,
                "Web": 50,
                "Botnet": 50,
            },
            size=60,
            floor=5,
        )


# ----------------------------------------------------------------------------- outputs


def test_test_set_has_size_floor_and_is_disjoint_from_pool(prepared):
    test, pool = prepared["test"], prepared["pool"]
    assert len(test) == 60
    fam = test["family"].value_counts()
    assert all(fam[f] >= 5 for f in MULTICLASS_FAMILIES)
    assert set(test["flow_id"]).isdisjoint(pool["flow_id"])
    assert prepared["summary"]["rows_clean"] == len(test) + len(pool)


def test_task_labels(prepared):
    pool = prepared["pool"]
    assert set(pool["label_binary"]) == {"Benigno", "Ataque"}
    infil = pool[pool["family"].isin(["Infiltracion", "Heartbleed"])]
    assert infil["label_multiclass"].isna().all()
    assert (infil["label_binary"] == "Ataque").all()


def test_schema_lists_features_in_stored_order(prepared):
    schema, pool = prepared["schema"], prepared["pool"]
    names = [f["name"] for f in schema["features"]]
    assert names == list(pool.columns[5:])
    assert schema["n_features"] == len(names) == 4
    assert {f["dtype"] for f in schema["features"]} == {"float32"}


def test_depuracion_csv_is_written(prepared):
    log = prepared["log"]
    assert {"orden", "regla", "clase", "familia", "filas_eliminadas"} <= set(log.columns)
    assert log["filas_eliminadas"].sum() == sum(sum(v.values()) for v in EXPECTED_REMOVALS.values())


def test_two_runs_produce_identical_fingerprints(tmp_path):
    a = run_prepare(synthetic_config(tmp_path / "a"))["fingerprints"]
    b = run_prepare(synthetic_config(tmp_path / "b"))["fingerprints"]
    assert a == b


def test_different_seed_changes_the_test_set(tmp_path):
    cfg_a = synthetic_config(tmp_path / "a")
    cfg_b = synthetic_config(tmp_path / "b")
    cfg_b.raw["seed"] = 43
    assert run_prepare(cfg_a)["fingerprints"]["test"] != run_prepare(cfg_b)["fingerprints"]["test"]
