"""SYNTHETIC CIC-IDS2017-like CSVs for tests. Not real data: values are random numbers.

The files mimic the real quirks (leading spaces in headers, the repeated
" Fwd Header Length" column, U+FFFD in web-attack labels, "Infinity"/"NaN" tokens) and
inject a known number of rows for every cleaning rule, so the expected removals are exact.
"""

from __future__ import annotations

import copy
from pathlib import Path

import numpy as np

from risqit_exp.config import config_from_dict, load_config

ROOT = Path(__file__).resolve().parents[2]

HEADER = (
    " Destination Port, Flow Duration, Total Fwd Packets, Fwd Header Length,"
    "Bwd PSH Flags, Flow Bytes/s, Fwd Header Length, Label"
)

# Raw labels (as they appear in the CSVs) and how many unique synthetic rows each gets.
BASE_COUNTS = {
    "BENIGN": 300,
    "DoS Hulk": 25,
    "DoS slowloris": 15,
    "DDoS": 30,
    "PortScan": 30,
    "FTP-Patator": 15,
    "SSH-Patator": 15,
    "Web Attack � Brute Force": 12,
    "Web Attack � XSS": 8,
    "Bot": 20,
    "Infiltration": 3,
    "Heartbleed": 2,
}

# Exact removals each rule must report, by corrected label.
EXPECTED_REMOVALS = {
    "infinitos_o_nulos": {"BENIGN": 2, "PortScan": 1},
    "duplicados_exactos": {"BENIGN": 3, "PortScan": 2},
    "duplicados_contradictorios": {"BENIGN": 1, "Bot": 1},
}


def _row(port, dur, fwd, hdr, bps, label) -> str:
    # columns: port, duration, fwd packets, header length, bwd psh (constant 0), bytes/s,
    # header length again (identical copy), label
    return f"{port},{dur},{fwd},{hdr},0,{bps},{hdr},{label}"


def build_rows(seed: int = 7) -> list[str]:
    rng = np.random.default_rng(seed)
    rows: list[str] = []
    first_of: dict[str, tuple] = {}
    for label, n in BASE_COUNTS.items():
        for _ in range(n):
            vals = (
                int(rng.integers(1, 65535)),
                int(rng.integers(1, 10**6)),
                int(rng.integers(1, 10**4)),
                int(rng.integers(1, 10**4)),
                round(float(rng.uniform(1, 10**5)), 3),
            )
            first_of.setdefault(label, vals)
            rows.append(_row(*vals, label))

    b, p = first_of["BENIGN"], first_of["PortScan"]
    # +-inf / NaN: 2 benign, 1 PortScan.
    rows.append(_row(80, 11, 1, 1, "Infinity", "BENIGN"))
    rows.append(_row(80, 12, 1, 1, "-Infinity", "BENIGN"))
    rows.append(_row(80, 13, 1, 1, "NaN", "PortScan"))
    # Exact duplicates: 3 copies of a benign row.
    rows += [_row(*b, "BENIGN")] * 3
    # Duplicates only once Destination Port is dropped (P14): 2 PortScan rows.
    rows.append(_row(1111, *p[1:], "PortScan"))
    rows.append(_row(2222, *p[1:], "PortScan"))
    # Contradictory pair: same features, BENIGN vs Bot -> both removed.
    rows.append(_row(443, 777777, 7, 7, 7.5, "BENIGN"))
    rows.append(_row(443, 777777, 7, 7, 7.5, "Bot"))
    # Distinct in float64, identical once stored as float32 (P15): both must survive.
    rows.append(_row(53, 100000001, 3, 3, 1.25, "BENIGN"))
    rows.append(_row(53, 100000002, 3, 3, 1.25, "BENIGN"))
    return rows


def write_synthetic_raw(raw_dir: Path) -> None:
    """Split the rows into two files, like the 8 daily CSVs of the real dataset."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    rows = build_rows()
    half = len(rows) // 2
    for name, chunk in (("A-day.csv", rows[:half]), ("B-day.csv", rows[half:])):
        (raw_dir / name).write_text(HEADER + "\n" + "\n".join(chunk) + "\n", encoding="utf-8")


def synthetic_config(tmp: Path, test_size: int = 60, floor: int = 5):
    raw = copy.deepcopy(load_config(ROOT / "config" / "experiment.yaml").raw)
    raw["paths"] = {
        "raw_dir": "data/raw",
        "processed_dir": "data/processed",
        "artifacts_dir": "artifacts",
        "results_dir": "results",
        "runs_dir": "runs",
        "original_kernel_runs": "runs_archive/grilla-original-kernel/runs",
    }
    raw["models"]["qsvc"]["reuse_cv"]["enabled"] = False  # tests that need it switch it on
    raw["test_set"] = {"size": test_size, "min_per_multiclass_family": floor}
    write_synthetic_raw(tmp / "data" / "raw")
    return config_from_dict(raw, tmp)
