"""Registering artifacts (POST /api/models/scan and API startup).

For each new folder under /artifacts: read the manifest, verify both SHA-256 against it, and
insert the `modelo` row plus its `metricaModelo` rows (CV and test of r = 0 from the manifest,
mean ± SD over the 5 repetitions from results/). A folder that fails any check is not
registered and the rejection is audited. Afterwards, the initial active models recorded in
docs/db-schema.md (section 7, decision 5) are activated where a (type, task) has none.

Reference results (replanteo 01/12): the manifests committed in results/referencia/ register the
reference experiment's models that have no artifact folder, with `artifact_verified = false`
(results only: the dashboard shows them, classification needs the artifact). When the artifact
appears later, its SHA-256 are verified against the registered manifest and the row is marked
verified.
"""

import csv
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.enums import (
    EventType,
    MetricName,
    MetricScope,
    Task,
    TrafficClass,
)
from app.db.models import Model, ModelMetric
from app.registry import reference
from app.registry.manifest import (
    MODEL,
    PREDICTIONS,
    ManifestError,
    ManifestInfo,
    condition_id,
    file_sha256,
    parse_manifest,
    read_manifest,
)
from app.registry.store import CLASSIFYING_TYPES
from app.services import audit

SCAN_LOCK_KEY = 7_420_290_002

# Decision 5 of docs/db-schema.md: binary 4000/0.20 (closest to the test set's 18.4 % attack
# share, best binary condition), multiclass 4000/0.50 (the only 4000 condition).
INITIAL_ACTIVE = {
    Task.BINARY: (4000, Decimal("0.20")),
    Task.MULTICLASS: (4000, Decimal("0.50")),
}

F1_CSV = "resumen_grilla_f1.csv"
TIMES_CSV = "resumen_grilla_tiempos.csv"
TEST_SCALARS = (
    MetricName.ACCURACY,
    MetricName.PRECISION_MACRO,
    MetricName.RECALL_MACRO,
    MetricName.F1_MACRO,
    MetricName.PRECISION_MICRO,
    MetricName.RECALL_MICRO,
    MetricName.F1_MICRO,
)
TIMING = {
    MetricName.CV_SEARCH_S: "cv_search_s",
    MetricName.CV_KERNEL_S: "cv_kernel_s",
    MetricName.TRAIN_S: "train_s",
    MetricName.TRAIN_KERNEL_S: "train_kernel_s",
    MetricName.INFERENCE_MS: "inference_per_sample_ms",
}
REPETITION_TIMES = {
    MetricName.CV_SEARCH_S: "busqueda_cv_s",
    MetricName.TRAIN_S: "entrenamiento_final_s",
    MetricName.INFERENCE_MS: "inferencia_ms_por_flujo",
}
PER_CLASS_KEYS = {
    MetricName.PRECISION: "precision",
    MetricName.RECALL: "recall",
    MetricName.F1: "f1",
    MetricName.SUPPORT: "support",
}


@dataclass
class ScanReport:
    registered: list[str] = field(default_factory=list)
    rejected: list[dict[str, str]] = field(default_factory=list)
    already_registered: int = 0
    activated: list[str] = field(default_factory=list)
    results_only: list[str] = field(default_factory=list)  # registered from results/referencia
    verified: list[str] = field(default_factory=list)  # results-only rows whose artifact arrived


def _metric(scope, name, value, std=None, count=None, cls=None) -> ModelMetric | None:
    if value is None:
        return None
    return ModelMetric(
        scope=scope,
        name=name,
        traffic_class=TrafficClass(cls) if cls is not None else None,
        value=float(value),
        std=None if std is None else float(std),
        count=count,
    )


def manifest_metrics(raw: dict[str, Any]) -> list[ModelMetric]:
    rows: list[ModelMetric | None] = []
    test = raw["test"]["metrics"]
    for name in TEST_SCALARS:
        rows.append(_metric(MetricScope.TEST, name, test.get(name.value)))
    for cls, values in test.get("per_class", {}).items():
        for name, key in PER_CLASS_KEYS.items():
            rows.append(_metric(MetricScope.TEST, name, values.get(key), cls=cls))
    for name, key in TIMING.items():
        rows.append(_metric(MetricScope.TEST, name, raw["timing"].get(key)))

    summary = raw["cv"].get("summary", {})
    folds = len(raw["cv"].get("folds", [])) or None
    for name in TEST_SCALARS:
        if (s := summary.get(name.value)) is not None:
            rows.append(_metric(MetricScope.CV, name, s["mean"], s["std"], folds))
    for cls, values in summary.get("per_class", {}).items():
        for name, key in PER_CLASS_KEYS.items():
            if isinstance(s := values.get(key), dict):
                rows.append(_metric(MetricScope.CV, name, s["mean"], s["std"], folds, cls))
    return [r for r in rows if r is not None]


def _read_csv(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as fh:
        return {(row["condicion"], row["modelo"]): row for row in csv.DictReader(fh)}


def repetition_metrics(info: ManifestInfo, results_dir: Path) -> list[ModelMetric]:
    key = (condition_id(info.task, info.size, info.attack_proportion), info.display_name)
    rows: list[ModelMetric | None] = []
    if f1 := _read_csv(results_dir / F1_CSV).get(key):
        rows.append(
            _metric(
                MetricScope.TEST_REPETITIONS,
                MetricName.F1_MACRO,
                f1["f1_macro_mean"],
                f1["f1_macro_std"],
                int(f1["repeticiones"]),
            )
        )
    if times := _read_csv(results_dir / TIMES_CSV).get(key):
        for name, col in REPETITION_TIMES.items():
            rows.append(
                _metric(
                    MetricScope.TEST_REPETITIONS,
                    name,
                    times[f"{col}_mean"],
                    times[f"{col}_std"],
                    int(times["repeticiones"]),
                )
            )
    return [r for r in rows if r is not None]


def _reject(db: Session, report: ScanReport, folder: str, reason: str, request, actor) -> None:
    report.rejected.append({"version": folder, "reason": reason})
    audit.record(
        db,
        EventType.ARTIFACT_REJECTED,
        user_id=actor,
        request=request,
        detail={"carpeta": folder, "motivo": reason, "etapa": "registro"},
    )


def _artifact_mismatch(folder: Path, info: ManifestInfo) -> str | None:
    for file, expected in ((MODEL, info.model_sha256), (PREDICTIONS, info.predictions_sha256)):
        path = folder / file
        if not path.is_file() or file_sha256(path) != expected:
            return f"SHA-256 de {file} no coincide con el manifiesto"
    return None


def _register(
    db: Session, folder: Path, results_dir: Path, report: ScanReport, request, actor
) -> None:
    try:
        info = read_manifest(folder)
    except ManifestError as exc:
        _reject(db, report, folder.name, str(exc), request, actor)
        return
    if reason := _artifact_mismatch(folder, info):
        _reject(db, report, folder.name, reason, request, actor)
        return
    _insert(db, info, results_dir, report, request, actor, verified=True)


def _insert(
    db: Session,
    info: ManifestInfo,
    results_dir: Path,
    report: ScanReport,
    request,
    actor,
    *,
    verified: bool,
) -> None:
    model = Model(
        version=info.version,
        model_type=info.model_type,
        task=info.task,
        size=info.size,
        attack_proportion=info.attack_proportion,
        path=info.version,
        sha256=info.model_sha256,
        predictions_sha256=info.predictions_sha256,
        manifest=info.raw,
        artifact_verified=verified,
    )
    try:
        with db.begin_nested():
            db.add(model)
            db.flush()
            for metric in manifest_metrics(info.raw) + repetition_metrics(info, results_dir):
                metric.model_id = model.id
                db.add(metric)
            db.flush()
    except Exception as exc:  # a malformed manifest must not abort the whole scan
        _reject(
            db,
            report,
            info.version,
            f"no se pudo registrar: {exc.__class__.__name__}",
            request,
            actor,
        )
        return
    (report.registered if verified else report.results_only).append(info.version)
    detail = {"version": info.version, "hashModelo": info.model_sha256}
    if not verified:
        detail["origen"] = "resultados_referencia"  # without the artifact
    audit.record(db, EventType.MODEL_REGISTERED, user_id=actor, request=request, detail=detail)


def _verify_results_only(db: Session, row: Model, folder: Path, report, request, actor) -> None:
    """A model registered from the reference results whose artifact is now on disk: verify it
    against the registered manifest (never the folder's own manifest, which could differ)."""
    try:
        info = parse_manifest(row.manifest, row.version)
    except ManifestError as exc:  # pragma: no cover - the row was validated on registration
        _reject(db, report, folder.name, str(exc), request, actor)
        return
    if reason := _artifact_mismatch(folder, info):
        _reject(db, report, folder.name, reason, request, actor)
        return
    row.artifact_verified = True
    report.verified.append(row.version)
    audit.record(
        db,
        EventType.MODEL_REGISTERED,
        user_id=actor,
        request=request,
        detail={
            "version": row.version,
            "hashModelo": row.sha256,
            "origen": "artefacto_verificado",
        },
    )


def _register_reference(
    db: Session, results_dir: Path, known: set[str], report: ScanReport, request, actor
) -> None:
    try:
        manifests = reference.load(results_dir)
    except reference.SnapshotError as exc:
        _reject(db, report, reference.SNAPSHOT, str(exc), request, actor)
        return
    for version, raw in sorted(manifests.items()):
        if version in known:
            continue
        try:
            info = parse_manifest(raw, version)
        except ManifestError as exc:
            _reject(db, report, version, str(exc), request, actor)
            continue
        _insert(db, info, results_dir, report, request, actor, verified=False)
        known.add(version)


def activate_initial(db: Session, report: ScanReport, request, actor) -> None:
    for task, (size, prop) in INITIAL_ACTIVE.items():
        for model_type in CLASSIFYING_TYPES:
            has_active = db.execute(
                select(func.count())
                .select_from(Model)
                .where(Model.model_type == model_type, Model.task == task, Model.active)
            ).scalar_one()
            if has_active:
                continue
            candidate = (
                db.execute(
                    select(Model)
                    .where(
                        Model.model_type == model_type,
                        Model.task == task,
                        Model.size == size,
                        Model.attack_proportion == prop,
                    )
                    .order_by(Model.id)
                )
                .scalars()
                .first()
            )
            if candidate is None:
                continue
            candidate.active = True
            candidate.activated_at = candidate.activated_at or func.now()
            report.activated.append(candidate.version)
            audit.record(
                db,
                EventType.ACTIVE_MODEL_CHANGED,
                user_id=actor,
                request=request,
                detail={
                    "tipo": model_type.value,
                    "tarea": task.value,
                    "antes": None,
                    "despues": candidate.version,
                    "motivo": "activacion_inicial",
                },
            )


def scan(
    db: Session,
    artifacts_dir: Path,
    results_dir: Path,
    *,
    actor: int | None = None,
    request: Request | None = None,
) -> ScanReport:
    """Register new artifacts and commit. Serialized across processes by an advisory lock."""
    db.execute(select(func.pg_advisory_xact_lock(SCAN_LOCK_KEY)))
    report = ScanReport()
    rows = {m.version: m for m in db.execute(select(Model)).scalars()}
    known = set(rows)
    folders = (
        sorted(p for p in artifacts_dir.iterdir() if p.is_dir()) if artifacts_dir.is_dir() else []
    )
    for folder in folders:
        if folder.name in known:
            row = rows[folder.name]
            if not row.artifact_verified and (folder / MODEL).is_file():
                _verify_results_only(db, row, folder, report, request, actor)
            else:
                report.already_registered += 1
        elif (folder / "manifest.json").is_file():
            _register(db, folder, results_dir, report, request, actor)
            known.add(folder.name)
    _register_reference(db, results_dir, known, report, request, actor)
    activate_initial(db, report, request, actor)
    db.commit()
    return report
