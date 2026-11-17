"""Increment 1 data preparation (RF-EXP-01).

raw CSVs -> load (float64) -> cleaning rules (logged per rule and class) -> float32
-> families and task labels -> common test set + training pool -> Parquet, schema, hashes.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from risqit_exp.allocation import largest_remainder
from risqit_exp.config import Config
from risqit_exp.fingerprint import file_sha256, frame_fingerprint
from risqit_exp.labels import (
    BENIGN,
    EXCLUDED_FAMILIES,
    FAMILIES,
    FAMILY_OF,
    MULTICLASS_FAMILIES,
    ORIGINAL_LABELS,
    binary_label,
    correct_label,
    multiclass_label,
)

log = logging.getLogger("risqit.prepare")

ID_COL = "flow_id"
LABEL_COL = "label_original"
META_COLS = (ID_COL, LABEL_COL, "family", "label_binary", "label_multiclass")


class PrepareError(RuntimeError):
    pass


# --------------------------------------------------------------------------- cleaning log


@dataclass
class CleaningLog:
    """Per-rule, per-class record of what each cleaning rule removed."""

    entries: list[dict[str, Any]] = field(default_factory=list)

    def columns(self, rule: str, description: str, cols: list[str]) -> None:
        self.entries.append(
            {
                "orden": len(self._rules()) + 1,
                "regla": rule,
                "tipo": "columnas",
                "descripcion": description,
                "clase": "(todas)",
                "familia": "(todas)",
                "filas_eliminadas": 0,
                "columnas_eliminadas": "; ".join(cols) if cols else "(ninguna encontrada)",
            }
        )

    def rows(self, rule: str, description: str, removed_labels: pd.Series) -> None:
        order = len(self._rules()) + 1
        counts = removed_labels.value_counts()
        for label in ORIGINAL_LABELS:
            self.entries.append(
                {
                    "orden": order,
                    "regla": rule,
                    "tipo": "filas",
                    "descripcion": description,
                    "clase": label,
                    "familia": FAMILY_OF[label],
                    "filas_eliminadas": int(counts.get(label, 0)),
                    "columnas_eliminadas": "",
                }
            )

    def _rules(self) -> list[str]:
        return list(dict.fromkeys(e["regla"] for e in self.entries))

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.entries)


# --------------------------------------------------------------------------- loading


def _csv_files(raw_dir: Path) -> list[Path]:
    files = sorted(raw_dir.glob("*.csv"))
    if not files:
        raise PrepareError(f"No hay archivos CSV en {raw_dir}")
    return files


def load_raw(raw_dir: Path, dtype: str = "float64") -> tuple[pd.DataFrame, list[Path]]:
    """Read every CSV (sorted by name), normalize headers, fix labels and assign flow_id.

    flow_id is assigned in file-name order and row order *before* any cleaning, so it is a
    stable identifier of the original row (CIC MachineLearningCVE has no Flow ID column).
    """
    files = _csv_files(raw_dir)
    frames = []
    header: list[str] | None = None
    for f in files:
        cols = list(pd.read_csv(f, nrows=0).columns)
        if header is None:
            header = cols
        elif cols != header:
            raise PrepareError(f"{f.name}: los encabezados no coinciden con {files[0].name}")
        label_raw = next(c for c in cols if c.strip() == "Label")
        dtypes = {c: dtype for c in cols if c != label_raw}
        dtypes[label_raw] = str
        frames.append(pd.read_csv(f, dtype=dtypes, encoding="utf-8"))
        log.info("Leído %s (%d filas)", f.name, len(frames[-1]))
    df = pd.concat(frames, ignore_index=True)
    # pandas renames the repeated " Fwd Header Length" to " Fwd Header Length.1"; strip after.
    df.columns = [c.strip() for c in df.columns]
    df = df.rename(columns={"Label": LABEL_COL})
    df[LABEL_COL] = df[LABEL_COL].map(correct_label)
    df.insert(0, ID_COL, np.arange(len(df), dtype=np.int64))
    return df, files


# --------------------------------------------------------------------------- cleaning


def clean(df: pd.DataFrame, cfg: Config) -> tuple[pd.DataFrame, CleaningLog, dict[str, Any]]:
    """Apply the cleaning rules in the decided order (P1, P3, P14-P16)."""
    p = cfg["prepare"]
    clog = CleaningLog()
    info: dict[str, Any] = {}

    # 1. Repeated column (identical copy of another column).
    dup_cols = [c for c in p["drop_duplicate_columns"] if c in df.columns]
    identical = {}
    for c in dup_cols:
        base = c.rsplit(".", 1)[0]
        a, b = df[base], df[c]
        identical[c] = bool(((a == b) | (a.isna() & b.isna())).all())
    info["duplicate_columns_identical"] = identical
    df = df.drop(columns=dup_cols)
    clog.columns("columna_duplicada", "Columna repetida en el CSV original", dup_cols)

    # 2. Identifier columns (only if present; MachineLearningCVE does not include them).
    ids = [c for c in p["identifier_columns"] if c in df.columns]
    df = df.drop(columns=ids)
    clog.columns(
        "columnas_identificadoras", "Flow ID, IPs, puerto de origen y timestamp, si existen", ids
    )

    # 3. Shortcut feature, as its own rule (Engelen et al., 2021; Arp et al., 2022).
    shortcut = [c for c in p["shortcut_columns"] if c in df.columns]
    df = df.drop(columns=shortcut)
    clog.columns("puerto_destino", "Atributo atajo documentado (Destination Port)", shortcut)

    features = [c for c in df.columns if c not in (ID_COL, LABEL_COL)]

    # 4. Rows with +-inf or NaN in any feature.
    bad = ~np.isfinite(df[features].to_numpy()).all(axis=1)
    clog.rows("infinitos_o_nulos", "Filas con ±inf o NaN en algún atributo", df.loc[bad, LABEL_COL])
    df = df.loc[~bad]

    # 5. Exact duplicates (features + label): keep the first occurrence (lowest flow_id).
    exact = df.duplicated(subset=[*features, LABEL_COL], keep="first")
    clog.rows(
        "duplicados_exactos",
        "Atributos y etiqueta idénticos; se conserva la primera aparición",
        df.loc[exact, LABEL_COL],
    )
    df = df.loc[~exact]

    # 6. Contradictory duplicates (same features, different labels): remove all of them.
    contra = df.duplicated(subset=features, keep=False)
    clog.rows(
        "duplicados_contradictorios",
        "Atributos idénticos con etiquetas distintas; se eliminan todas",
        df.loc[contra, LABEL_COL],
    )
    df = df.loc[~contra]

    # 7. Constant columns (evaluated on the cleaned rows).
    constant: list[str] = []
    if p.get("drop_constant_columns", False):
        constant = [c for c in features if df[c].nunique(dropna=False) <= 1]
        df = df.drop(columns=constant)
    clog.columns("columnas_constantes", "Atributos con un único valor en todo el dataset", constant)
    features = [c for c in features if c not in constant]

    # Storage dtype (P15: cleaning ran in float64 to avoid false duplicates from rounding).
    storage = p["storage_dtype"]
    df = df.astype({c: storage for c in features})
    if not np.isfinite(df[features].to_numpy()).all():
        raise PrepareError(f"La conversión a {storage} produjo valores no finitos")

    df["family"] = df[LABEL_COL].map(FAMILY_OF)
    df["label_binary"] = df["family"].map(binary_label)
    df["label_multiclass"] = df["family"].map(multiclass_label)
    df = df[[*META_COLS, *features]].sort_values(ID_COL).reset_index(drop=True)
    info["features"] = features
    return df, clog, info


# --------------------------------------------------------------------------- test split


def compute_test_quotas(family_counts: dict[str, int], size: int, floor: int) -> dict[str, int]:
    """Stratified test quotas per family with a floor for the multiclass families (P6).

    Proportional allocation (largest remainder); every multiclass family below `floor` is
    raised to it and the extra units are taken from the benign class.
    """
    counts = {f: family_counts.get(f, 0) for f in FAMILIES if family_counts.get(f, 0) > 0}
    quotas = largest_remainder(size, counts)
    # Excluded families are never evaluated: any unit they got goes to the benign class.
    for fam in EXCLUDED_FAMILIES:
        if quotas.get(fam, 0):
            quotas[BENIGN] += quotas[fam]
        quotas.pop(fam, None)
    for fam in MULTICLASS_FAMILIES:
        if fam in quotas and quotas[fam] < floor:
            quotas[fam] = floor
    excess = sum(quotas.values()) - size
    quotas[BENIGN] -= excess
    for fam, q in quotas.items():
        if q < 0 or q > counts[fam]:
            raise PrepareError(f"Cuota de prueba inviable para {fam}: {q} de {counts[fam]}")
    for fam in MULTICLASS_FAMILIES:
        if counts.get(fam, 0) < floor:
            raise PrepareError(f"La familia {fam} tiene {counts.get(fam, 0)} filas (< {floor})")
    return quotas


def split_test_set(
    df: pd.DataFrame, size: int, floor: int, seed: int
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Two-level stratified sample: family quotas, then proportional by original label."""
    fam_counts = df["family"].value_counts().to_dict()
    fam_quotas = compute_test_quotas(fam_counts, size, floor)
    label_counts = df[LABEL_COL].value_counts().to_dict()
    rng = np.random.default_rng(seed)
    chosen: list[np.ndarray] = []
    label_quotas: dict[str, int] = {}
    for fam in FAMILIES:
        if fam not in fam_quotas:
            continue
        weights = {
            lab: label_counts[lab]
            for lab in ORIGINAL_LABELS
            if FAMILY_OF[lab] == fam and label_counts.get(lab, 0) > 0
        }
        label_quotas.update(largest_remainder(fam_quotas[fam], weights))
    for lab in ORIGINAL_LABELS:  # fixed order -> deterministic draws
        q = label_quotas.get(lab, 0)
        if q:
            ids = np.sort(df.loc[df[LABEL_COL] == lab, ID_COL].to_numpy())
            chosen.append(rng.choice(ids, size=q, replace=False))
    test_ids = np.concatenate(chosen)
    in_test = df[ID_COL].isin(test_ids)
    test = df.loc[in_test].reset_index(drop=True)
    pool = df.loc[~in_test].reset_index(drop=True)
    return test, pool, {"family_quotas": fam_quotas, "label_quotas": label_quotas}


def _row_keys(df: pd.DataFrame, features: list[str]) -> list[bytes]:
    """Exact byte representation of each stored (float32) feature vector."""
    arr = np.ascontiguousarray(df[features].to_numpy())
    return [row.tobytes() for row in arr]


def pool_twin_mask(test: pd.DataFrame, pool: pd.DataFrame, features: list[str]) -> pd.Series:
    """Pool rows whose stored feature vector is identical to some test row's (P15b).

    A 64-bit row hash selects candidates; each candidate is then confirmed by comparing the
    exact bytes of the vector, so a hash collision can never remove a row.
    """
    h_test = pd.util.hash_pandas_object(test[features], index=False)
    h_pool = pd.util.hash_pandas_object(pool[features], index=False)
    candidate = h_pool.isin(set(h_test.to_numpy())).to_numpy()
    test_keys = set(_row_keys(test, features))
    confirmed = np.zeros(len(pool), dtype=bool)
    idx = np.flatnonzero(candidate)
    for i, key in zip(idx, _row_keys(pool.iloc[idx], features), strict=True):
        confirmed[i] = key in test_keys
    return pd.Series(confirmed, index=pool.index)


def test_twin_stats(test: pd.DataFrame, pool: pd.DataFrame, features: list[str]) -> dict:
    """Diagnostics: how many test rows have an identical stored vector in the pool."""
    pool_keys: dict[bytes, set[str]] = {}
    mask = pool_twin_mask(test, pool, features)
    for key, lab in zip(_row_keys(pool[mask], features), pool.loc[mask, LABEL_COL], strict=True):
        pool_keys.setdefault(key, set()).add(lab)
    keys = _row_keys(test, features)
    twin = [k in pool_keys for k in keys]
    other = [
        k in pool_keys and pool_keys[k] != {lab}
        for k, lab in zip(keys, test[LABEL_COL], strict=True)
    ]
    return {
        "test_rows_with_twin_in_pool": int(sum(twin)),
        "of_which_with_other_label": int(sum(other)),
        "by_family": test.loc[twin, "family"].value_counts().to_dict(),
    }


test_twin_stats.__test__ = False  # not a pytest test despite its name


# --------------------------------------------------------------------------- outputs


def build_schema(features: list[str], dtype: str) -> dict[str, Any]:
    from risqit_exp.labels import BINARY_CLASSES, MULTICLASS_CLASSES

    return {
        "dataset": "CIC-IDS2017 (MachineLearningCVE)",
        "n_features": len(features),
        "features": [{"position": i, "name": n, "dtype": dtype} for i, n in enumerate(features)],
        "id_column": ID_COL,
        "label_columns": list(META_COLS[1:]),
        "classes": {"binary": list(BINARY_CLASSES), "multiclass": list(MULTICLASS_CLASSES)},
        "families": list(FAMILIES),
    }


def composition_table(
    raw_labels: pd.Series, pool: pd.DataFrame, test: pd.DataFrame
) -> pd.DataFrame:
    initial = raw_labels.value_counts()
    pool_c = pool[LABEL_COL].value_counts()
    test_c = test[LABEL_COL].value_counts()
    rows = []
    for lab in ORIGINAL_LABELS:
        p, t = int(pool_c.get(lab, 0)), int(test_c.get(lab, 0))
        rows.append(
            {
                "clase": lab,
                "familia": FAMILY_OF[lab],
                "filas_iniciales": int(initial.get(lab, 0)),
                "filas_depuradas": p + t,
                "pool": p,
                "prueba": t,
            }
        )
    return pd.DataFrame(rows)


def run_prepare(cfg: Config) -> dict[str, Any]:
    t0 = time.perf_counter()
    raw_dir, out_dir, res_dir = (
        cfg.path("raw_dir"),
        cfg.path("processed_dir"),
        cfg.path("results_dir"),
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)

    raw, files = load_raw(raw_dir, cfg["prepare"]["cleaning_dtype"])
    raw_labels = raw[LABEL_COL].copy()
    n_initial = len(raw)
    df, clog, info = clean(raw, cfg)
    del raw
    features = info["features"]

    ts = cfg["test_set"]
    test, pool, alloc = split_test_set(df, ts["size"], ts["min_per_multiclass_family"], cfg.seed)
    del df

    # 8. Pool rows identical (as stored, float32) to a test row: removed from the pool only,
    #    so no test vector is also seen in training (P15b). The test set is left untouched.
    twins_before = test_twin_stats(test, pool, features)
    twins = pool_twin_mask(test, pool, features)
    clog.rows(
        "gemelos_float32_en_pool",
        "Filas del pool idénticas en float32 a una fila de prueba; se eliminan del pool",
        pool.loc[twins, LABEL_COL],
    )
    pool = pool.loc[~twins].reset_index(drop=True)
    twins_after = test_twin_stats(test, pool, features)
    if twins_after["test_rows_with_twin_in_pool"]:
        raise PrepareError("Quedaron filas de prueba con un gemelo float32 en el pool")

    pool_path, test_path = out_dir / "pool.parquet", out_dir / "test.parquet"
    pool.to_parquet(pool_path, index=False)
    test.to_parquet(test_path, index=False)
    schema = build_schema(features, cfg["prepare"]["storage_dtype"])
    (out_dir / "schema.json").write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n")

    fingerprints = {
        "raw_files": {f.name: file_sha256(f) for f in files},
        "pool": {
            "rows": len(pool),
            "content_sha256": frame_fingerprint(pool),
            "file_sha256": file_sha256(pool_path),
        },
        "test": {
            "rows": len(test),
            "content_sha256": frame_fingerprint(test),
            "file_sha256": file_sha256(test_path),
        },
        "schema_sha256": file_sha256(out_dir / "schema.json"),
    }
    (out_dir / "fingerprints.json").write_text(json.dumps(fingerprints, indent=2) + "\n")

    clog.to_frame().to_csv(res_dir / "depuracion.csv", index=False)
    composition = composition_table(raw_labels, pool, test)
    composition.to_csv(res_dir / "composicion_datos.csv", index=False)

    summary = {
        "rows_initial": n_initial,
        "rows_clean": len(pool) + len(test),
        "rows_pool": len(pool),
        "rows_test": len(test),
        "n_features": len(features),
        "duplicate_columns_identical": info["duplicate_columns_identical"],
        "test_family_quotas": alloc["family_quotas"],
        "test_label_quotas": alloc["label_quotas"],
        "float32_twins_before_removal": twins_before,
        "pool_rows_removed_as_twins": int(twins.sum()),
        "float32_twins_after_removal": twins_after["test_rows_with_twin_in_pool"],
        "fingerprints": {k: fingerprints[k]["content_sha256"] for k in ("pool", "test")},
        "seconds": round(time.perf_counter() - t0, 1),
    }
    (out_dir / "prepare_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    )
    return summary
