"""Dry-run analysis of an uploaded CSV (persists nothing) and the processed table it produces.

Same cleaning rules and order as the experiment (P14–P16): columns are excluded first
(non-numeric, personal data or identifiers), then rows with ±inf/NaN, exact duplicates (first
kept) and contradictory duplicates (all removed) in float64, then constant columns. A dataset to
classify only loses rows it cannot be classified with (±inf/NaN): removing duplicates or columns
would change what the user asked to classify, and the attributes must match the trained models.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from app.lab import csvio, estimate, governance
from app.lab.report import (
    CheckItem,
    ClassCount,
    CleaningRule,
    ColumnInfo,
    DatasetReport,
    Estimate,
    LabelOption,
    Subsample,
)

SEED = 42
LABEL = "__etiqueta__"
ROW = "__fila__"
PSEUDO = "__seud__"
RESERVED_PREFIX = "__"
LABEL_HINTS = ("label", "class", "clase", "etiqueta", "target", "tipo", "attack", "ataque")
MAX_LABEL_OPTIONS_DISTINCT = 50


@dataclass(frozen=True)
class Limits:
    max_mb: int
    min_attributes: int
    max_classes: int
    min_rows_per_class: int
    max_train_rows: int
    max_classify_rows: int
    retention_days: int


@dataclass
class Analysis:
    report: DatasetReport
    frame: pd.DataFrame | None  # processed table (only when report.ok)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _to_float(values: list[str]) -> tuple[np.ndarray | None, str | None]:
    out = np.empty(len(values), dtype=np.float64)
    for i, v in enumerate(values):
        text = v.strip()
        if not text:
            out[i] = np.nan
            continue
        try:
            out[i] = float(text)
        except ValueError:
            # Decimal comma (CSV saved by a Spanish-locale Excel or exported by RisQit):
            # "0,25" or "-1,5e-3". Only possible in ";"- or tab-separated files.
            if not _DECIMAL_COMMA.fullmatch(text):
                return None, text[:40]
            out[i] = float(text.replace(",", "."))
    return out, None


_DECIMAL_COMMA = re.compile(r"[-+]?\d+,\d+(?:[eE][-+]?\d+)?")


def _label_options(header: list[str], columns: dict[str, list[str]]) -> list[LabelOption]:
    options = []
    for name in header:
        distinct = len({v.strip() for v in columns[name] if v.strip()})
        if 2 <= distinct <= MAX_LABEL_OPTIONS_DISTINCT:
            suggested = any(h in name.lower() for h in LABEL_HINTS)
            options.append(LabelOption(name=name, distinct_values=distinct, suggested=suggested))
    return sorted(options, key=lambda o: (not o.suggested, o.distinct_values, o.name))


def _by_class(labels: pd.Series | None, mask: np.ndarray) -> dict[str, int]:
    if labels is None:
        return {}
    return {str(k): int(v) for k, v in labels[mask].value_counts().sort_index().items()}


def analyze(
    content: bytes,
    purpose: str,
    label_column: str | None,
    pseudonymize: list[str],
    limits: Limits,
    secret: str,
    results_dir: Path,
    keep_ports: list[str] = (),  # type: ignore[assignment]
) -> Analysis:
    report = DatasetReport(
        purpose=purpose, raw_sha256=sha256_bytes(content), size_bytes=len(content)
    )
    checks = report.checklist
    checks.append(CheckItem(item=f"Archivo de hasta {limits.max_mb} MB", ok=True))
    try:
        parsed = csvio.parse(content)
    except csvio.CsvError as exc:
        checks.append(
            CheckItem(
                item="CSV legible, con encabezado y filas completas", ok=False, reason=str(exc)
            )
        )
        return Analysis(report, None)
    checks.append(CheckItem(item="CSV legible, con encabezado y filas completas", ok=True))
    report.encoding = parsed.encoding
    report.delimiter = csvio.DELIMITER_NAMES[parsed.delimiter]
    report.rows_raw, report.columns_raw = len(parsed.rows), len(parsed.header)
    raw_cols = {name: [r[i] for r in parsed.rows] for i, name in enumerate(parsed.header)}
    report.label_options = _label_options(parsed.header, raw_cols)

    # --- label column -------------------------------------------------------------------
    labels: pd.Series | None = None
    if label_column is not None and label_column not in raw_cols:
        checks.append(
            CheckItem(
                item="Columna de etiqueta",
                ok=False,
                reason=f"La columna '{label_column}' no existe en el archivo.",
            )
        )
        label_column = None
    elif purpose == "entrenamiento" and label_column is None:
        checks.append(
            CheckItem(
                item="Columna de etiqueta",
                ok=False,
                reason="Elegí la columna con la clase (etiqueta) de cada fila.",
            )
        )
    elif label_column is not None:
        checks.append(CheckItem(item="Columna de etiqueta", ok=True))
        labels = pd.Series([v.strip() for v in raw_cols[label_column]], dtype=object)
    report.label_column = label_column

    # --- columns: personal data, reserved names, non-numeric -------------------------------
    features: dict[str, np.ndarray] = {}
    pseudo_cols: list[str] = []
    detected: dict[str, str] = {}
    ports: list[str] = []
    for name in parsed.header:
        if name == label_column:
            report.columns.append(ColumnInfo(name=name, role="etiqueta"))
            continue
        kind = governance.detect(name, raw_cols[name])
        if kind is not None:
            detected[name] = kind
            if name in pseudonymize:
                pseudo_cols.append(name)
                report.columns.append(
                    ColumnInfo(
                        name=name,
                        role="seudonimizada",
                        personal_data=kind,
                        reason=f"Parece {governance.KINDS[kind]}: se guarda seudonimizada "
                        "(HMAC-SHA256) y no se usa como atributo.",
                    )
                )
            else:
                report.columns.append(
                    ColumnInfo(
                        name=name,
                        role="excluida",
                        personal_data=kind,
                        reason=f"Parece {governance.KINDS[kind]}: se excluye (datos personales o "
                        "identificadores; Ley 25.326).",
                    )
                )
            continue
        port = governance.is_port(name)
        if port:
            ports.append(name)
            if name not in keep_ports:
                report.columns.append(
                    ColumnInfo(name=name, role="excluida", reason=governance.PORT_REASON, port=True)
                )
                continue
        if name.startswith(RESERVED_PREFIX):
            report.columns.append(
                ColumnInfo(
                    name=name, role="excluida", reason="Nombre reservado (empieza con '__')."
                )
            )
            continue
        values, bad = _to_float(raw_cols[name])
        if values is None:
            report.columns.append(
                ColumnInfo(
                    name=name, role="excluida", reason=f"No numérica (por ejemplo, '{bad}')."
                )
            )
            continue
        features[name] = values
        if port:
            report.ports_kept.append(name)
            report.columns.append(
                ColumnInfo(
                    name=name, role="atributo", reason=governance.PORT_KEPT_REASON, port=True
                )
            )
        else:
            report.columns.append(ColumnInfo(name=name, role="atributo"))

    not_ports = sorted(set(keep_ports) - set(ports))
    if not_ports:
        checks.append(
            CheckItem(
                item="Columnas de puertos a incluir",
                ok=False,
                reason="Solo se pueden incluir columnas detectadas como puertos; no lo son: "
                f"{', '.join(not_ports)}.",
            )
        )
    wrong = sorted(set(pseudonymize) - set(detected))
    if wrong:
        checks.append(
            CheckItem(
                item="Columnas a seudonimizar",
                ok=False,
                reason="Solo se pueden seudonimizar columnas detectadas como "
                f"datos personales; no lo son: {', '.join(wrong)}.",
            )
        )
    if pseudo_cols and not secret:
        checks.append(
            CheckItem(
                item="Columnas a seudonimizar",
                ok=False,
                reason="El servidor no tiene configurado PSEUDONYM_SECRET.",
            )
        )

    # --- rows -----------------------------------------------------------------------------
    frame = pd.DataFrame(features, dtype=np.float64)
    frame[ROW] = np.arange(2, len(parsed.rows) + 2)
    for name in pseudo_cols:
        frame[PSEUDO + name] = raw_cols[name]
    if labels is not None:
        frame[LABEL] = labels.to_numpy()
    feat_names = list(features)

    def drop(rule: str, description: str, mask: np.ndarray) -> None:
        nonlocal frame
        report.cleaning.append(
            CleaningRule(
                rule=rule,
                description=description,
                rows_removed=int(mask.sum()),
                by_class=_by_class(frame[LABEL] if LABEL in frame else None, mask),
            )
        )
        frame = frame.loc[~mask].reset_index(drop=True)

    if LABEL in frame:
        report.classes = []  # filled below
        drop(
            "etiqueta_vacia",
            "Filas sin valor en la columna de etiqueta",
            (frame[LABEL] == "").to_numpy(),
        )
    before_counts = frame[LABEL].value_counts() if LABEL in frame else None
    if feat_names:
        values = frame[feat_names].to_numpy()
        drop(
            "no_finitos",
            "Filas con valores vacíos, NaN o ±infinito en algún atributo",
            ~np.isfinite(values).all(axis=1),
        )
    if purpose == "entrenamiento" and feat_names and LABEL in frame:
        keys = feat_names + [LABEL]
        drop(
            "duplicados_exactos",
            "Filas idénticas (atributos y etiqueta); se deja la primera",
            frame.duplicated(subset=keys, keep="first").to_numpy(),
        )
        per_vector = frame.groupby(feat_names, dropna=False)[LABEL].transform("nunique")
        drop(
            "duplicados_contradictorios",
            "Filas con los mismos atributos y distinta etiqueta; se eliminan todas",
            (per_vector > 1).to_numpy(),
        )
        constant = [c for c in feat_names if frame[c].nunique(dropna=False) <= 1]
        if constant:
            frame = frame.drop(columns=constant)
            feat_names = [c for c in feat_names if c not in constant]
            for col in report.columns:
                if col.name in constant:
                    col.role, col.reason = "excluida", "Constante después de la limpieza."
        report.constant_columns_removed = constant
    report.attributes = feat_names

    # --- subsample --------------------------------------------------------------------------
    limit = limits.max_train_rows if purpose == "entrenamiento" else limits.max_classify_rows
    rows_clean = len(frame)
    if rows_clean > limit:
        stratify = frame[LABEL] if LABEL in frame and frame[LABEL].nunique() > 1 else None
        try:
            keep, _ = train_test_split(
                np.arange(rows_clean), train_size=limit, stratify=stratify, random_state=SEED
            )
        except ValueError:  # a class too small to stratify: plain random sample
            keep, _ = train_test_split(np.arange(rows_clean), train_size=limit, random_state=SEED)
            stratify = None
        frame = frame.iloc[np.sort(keep)].reset_index(drop=True)
        method = (
            "estratificada por clase, semilla 42"
            if stratify is not None
            else "aleatoria, semilla 42"
        )
        report.subsample = Subsample(
            applied=True, rows_before=rows_clean, rows_after=limit, method=method
        )
    else:
        report.subsample = Subsample(applied=False, rows_before=rows_clean, rows_after=rows_clean)
    report.rows_final = len(frame)

    # --- classes, task, checks ---------------------------------------------------------------
    if LABEL in frame:
        after = frame[LABEL].value_counts()
        names = sorted(set(before_counts.index) | set(after.index))
        report.classes = [
            ClassCount(
                name=str(n),
                rows_before=int(before_counts.get(n, 0)),
                rows_after=int(after.get(n, 0)),
            )
            for n in names
            if after.get(n, 0) > 0
        ]
        n_classes = len(report.classes)
        if n_classes >= 2:
            report.task = "binaria" if n_classes == 2 else "multiclase"
    checks.append(
        CheckItem(
            item=f"Al menos {limits.min_attributes} atributos numéricos después de limpiar",
            ok=len(feat_names) >= limits.min_attributes,
            reason=None
            if len(feat_names) >= limits.min_attributes
            else f"Quedan {len(feat_names)} atributos numéricos utilizables.",
        )
    )
    checks.append(
        CheckItem(
            item="Quedan filas después de limpiar",
            ok=len(frame) > 0,
            reason=None if len(frame) else "La limpieza eliminó todas las filas.",
        )
    )
    if purpose == "entrenamiento" and LABEL in frame:
        n_classes = len(report.classes)
        ok_classes = 2 <= n_classes <= limits.max_classes
        checks.append(
            CheckItem(
                item=f"Entre 2 y {limits.max_classes} clases",
                ok=ok_classes,
                reason=None if ok_classes else f"Hay {n_classes} clase(s).",
            )
        )
        low = [c for c in report.classes if c.rows_after < limits.min_rows_per_class]
        checks.append(
            CheckItem(
                item=f"Al menos {limits.min_rows_per_class} filas por clase",
                ok=not low,
                reason=None
                if not low
                else "Clases con menos filas: "
                + ", ".join(f"{c.name} ({c.rows_after})" for c in low)
                + ".",
            )
        )
    if len(feat_names) >= 2:
        report.components = max(2, min(8, len(feat_names)))
    if purpose == "entrenamiento" and report.task and report.rows_final:
        est = estimate.training_seconds(results_dir, report.task, report.rows_final)
        if est:
            report.estimate = [Estimate(model_type=k, seconds=v) for k, v in est.items()]
            report.estimate_note = estimate.NOTE
    report.ok = all(c.ok for c in checks)
    if not report.ok:
        return Analysis(report, None)
    for name in pseudo_cols:
        frame[PSEUDO + name] = [
            governance.pseudonymize(secret, name, v) for v in frame[PSEUDO + name]
        ]
    return Analysis(report, frame)
