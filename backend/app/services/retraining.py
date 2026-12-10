"""Retraining with the analysts' verdicts (item 9, migration 0013).

An administrator launches it when there are at least MIN_VERDICTS verdicts. The trainer trains
the active multiclass algorithms (RF and XGBoost, plus the QSVC unless "solo clásicos") on:

- the reference training subsample of the active models' condition (repetition 0, exactly the
  rows the reference models saw; `make retrain-base` → data/retrain), plus
- every flow of every alert with a verdict recorded before the launch, labeled with the verdict.

Never the common test set: the trainer refuses any flow of it (by flow_id and by identical
float32 content). Each new model is evaluated once on the common test set, registered INACTIVE
in `modelo` (path "lab:…" in the lab volume, SHA-256 of the joblib and of the predictions,
manifest) and shown side by side with the active one; an administrator activates it.
"""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.enums import JobState, ModelType, Task
from app.db.models import Alert, AlertFlow, ClassificationRequest, Model, Retraining, Verdict
from app.lab.estimate import training_seconds
from app.registry.manifest import condition_id

MIN_VERDICTS = 20
CLASSIC = ("rf", "xgb")
WITH_QSVC = ("rf", "xgb", "qsvc")
INDEX_FILE = "retrain.json"


class RetrainingError(ValueError):
    """Message in Spanish, shown as is."""


@dataclass(frozen=True)
class Readiness:
    verdicts: int
    verdict_flows: int
    condition: str | None
    base_rows: int | None
    base_reason: str | None
    estimate_classic_s: float | None
    estimate_qsvc_s: float | None
    busy: bool

    @property
    def reasons(self) -> list[str]:
        out = []
        if self.verdicts < MIN_VERDICTS:
            out.append(f"Se necesitan al menos {MIN_VERDICTS} veredictos (hay {self.verdicts}).")
        if self.base_reason:
            out.append(self.base_reason)
        if self.busy:
            out.append("Ya hay un reentrenamiento pendiente o en proceso.")
        return out


def keys_for(classic_only: bool) -> tuple[str, ...]:
    return CLASSIC if classic_only else WITH_QSVC


def active_condition(db: Session) -> str | None:
    """The condition of the active multiclass models (the most common one; RF breaks a tie)."""
    rows = db.execute(
        select(Model.model_type, Model.size, Model.attack_proportion).where(
            Model.active, Model.task == Task.MULTICLASS
        )
    ).all()
    if not rows:
        return None
    ids = {r.model_type: condition_id(Task.MULTICLASS, r.size, r.attack_proportion) for r in rows}
    counts = Counter(ids.values())
    top = max(counts.values())
    tied = [c for c, n in counts.items() if n == top]
    return ids.get(ModelType.RF) if ids.get(ModelType.RF) in tied else sorted(tied)[0]


def base_index() -> dict[str, Any] | None:
    path = Path(get_settings().retrain_dir) / INDEX_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def base_entry(condition: str | None) -> tuple[dict[str, Any] | None, str | None]:
    if condition is None:
        return None, "No hay modelos multiclase activos."
    index = base_index()
    if index is None:
        return None, (
            "Falta la base del reentrenamiento (data/retrain): hay que correr «make retrain-base»."
        )
    entry = index.get("conditions", {}).get(condition)
    if entry is None:
        return None, f"La base del reentrenamiento no tiene la condición {condition}."
    return entry, None


def _verdict_query(before=None):
    q = select(Verdict.id)
    if before is not None:
        q = q.where(Verdict.recorded_at <= before)
    return q


def counts(db: Session, before=None) -> tuple[int, int]:
    """(verdicts, flows with attributes of the alerts with a verdict)."""
    verdict_ids = _verdict_query(before).subquery()
    verdicts = db.execute(select(func.count()).select_from(verdict_ids)).scalar_one()
    flows = db.execute(
        select(func.count(AlertFlow.id))
        .join(Verdict, Verdict.alert_id == AlertFlow.alert_id)
        .join(ClassificationRequest, ClassificationRequest.id == AlertFlow.request_id)
        .where(Verdict.id.in_(select(verdict_ids)), ClassificationRequest.features.is_not(None))
    ).scalar_one()
    return verdicts, flows


def estimate(rows: int | None, keys: tuple[str, ...]) -> float | None:
    """Seconds, from the experiment's REAL timings (app.lab.estimate), plus a margin for the
    evaluation on the common test set. None if results/ has no timings."""
    if not rows:
        return None
    per_model = training_seconds(Path(get_settings().results_dir), "multiclase", rows)
    if per_model is None or any(per_model.get(k) is None for k in keys):
        return None
    return round(sum(per_model[k] for k in keys) * 1.1, 1)


def readiness(db: Session) -> Readiness:
    verdicts, flows = counts(db)
    condition = active_condition(db)
    entry, reason = base_entry(condition)
    rows = (entry["rows"] + flows) if entry else None
    busy = db.execute(
        select(func.count(Retraining.id)).where(
            Retraining.state.in_((JobState.PENDING, JobState.RUNNING))
        )
    ).scalar_one()
    return Readiness(
        verdicts=verdicts,
        verdict_flows=flows,
        condition=condition,
        base_rows=entry["rows"] if entry else None,
        base_reason=reason,
        estimate_classic_s=estimate(rows, CLASSIC),
        estimate_qsvc_s=estimate(rows, WITH_QSVC),
        busy=bool(busy),
    )


def create(db: Session, user_id: int, classic_only: bool) -> Retraining:
    ready = readiness(db)
    if ready.reasons:
        raise RetrainingError(" ".join(ready.reasons))
    job = Retraining(
        user_id=user_id,
        classic_only=classic_only,
        verdicts=ready.verdicts,
        verdict_flows=ready.verdict_flows,
        base_rows=ready.base_rows,
        condition=ready.condition,
        estimate_s=ready.estimate_classic_s if classic_only else ready.estimate_qsvc_s,
    )
    db.add(job)
    db.flush()
    return job


def verdict_frame(db: Session, job: Retraining, features: list[str]) -> pd.DataFrame:
    """The flows of the alerts with a verdict recorded before the launch, labeled with it.
    flow_id is the stream's flow id (never a test flow: the stream excludes them, and the
    trainer checks again)."""
    rows = db.execute(
        select(
            ClassificationRequest.stream_flow_id,
            ClassificationRequest.id,
            ClassificationRequest.features,
            Verdict.true_class,
        )
        .join(AlertFlow, AlertFlow.request_id == ClassificationRequest.id)
        .join(Alert, Alert.id == AlertFlow.alert_id)
        .join(Verdict, Verdict.alert_id == Alert.id)
        .where(
            Verdict.recorded_at <= job.created_at,
            ClassificationRequest.features.is_not(None),
        )
        .order_by(ClassificationRequest.id)
    ).all()
    records = []
    for flow_id, request_id, values, true_class in rows:
        missing = [f for f in features if f not in values]
        if missing:
            raise RetrainingError(f"El flujo {request_id} no tiene los atributos del modelo.")
        records.append(
            {
                # Flows without a stream id (none today) get a negative id that never matches.
                "flow_id": int(flow_id) if flow_id is not None else -int(request_id),
                "label": true_class.value,
                **{f: float(values[f]) for f in features},
            }
        )
    return pd.DataFrame.from_records(records, columns=["flow_id", "label", *features])


def version_for(key: str, job: Retraining) -> str:
    return f"{key}-{job.condition}-reentrenamiento{job.id}"


def model_path(job_id: int, key: str) -> str:
    return f"lab:reentrenamientos/{int(job_id)}/{key}"


def complete_manifest(manifest: dict, key: str, job: Retraining) -> dict:
    """The fields the registry's manifest parser needs (same as the reference experiment's)."""
    size = int(job.condition[len("multiclass_n") :][:4])
    prop = int(job.condition[-2:]) / 100
    return manifest | {
        "format": "risqit-run/1",
        "origen": "reentrenamiento",
        "version_id": version_for(key, job),
        "condition": {"id": job.condition, "size": size, "attack_proportion": prop},
        "repetition": 0,
        "retraining": {
            "id": job.id,
            "verdicts": job.verdicts,
            "verdict_flows": manifest["data"].get("verdict_flows"),
            "base_rows": manifest["data"].get("base_rows"),
            "classic_only": job.classic_only,
        },
        "importance": None,
        "clipping": {},
    }
