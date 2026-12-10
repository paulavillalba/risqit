"""Live prequential evaluation of the active multiclass models on the simulated stream (item 11).

Prequential ("test-then-train") evaluation as in Gama, Žliobaitė, Bifet, Pechenizkiy and
Bouchachia (2014), "A survey on concept drift adaptation", ACM Computing Surveys 46(4): each flow
is scored when the model answers it, and the error is tracked over a sliding window of the last
`window` flows (1,000 by default) instead of the whole history, so it follows changes (here: a
model activated mid-stream). The models never learn from the stream here: the "train" step is
the retraining with the analysts' verdicts (item 9).

The dataset label of the streamed flows (`solicitud.etiquetaRealSolicitud`) is read ONLY here:
alerts, severity, verdicts and notifications never use it.
"""

from dataclasses import dataclass
from datetime import datetime

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import EventType, FlowOrigin, JobState, ModelType, Task
from app.db.models import AuditEvent, Classification, ClassificationRequest, Model

DEFAULT_WINDOW = 1000
MAX_FLOWS = 50_000  # newest sensor flows considered
MAX_POINTS = 200
LIVE_TYPES = (ModelType.RF, ModelType.XGB, ModelType.QSVC)


@dataclass(frozen=True)
class Point:
    index: int  # 1-based position of the flow in the stream (as answered by this model)
    at: datetime
    f1_macro: float
    accuracy: float
    n: int  # flows in the window (< window at the start)


@dataclass(frozen=True)
class Marker:
    at: datetime
    model_type: str
    version: str
    rollback: bool


def _macro_f1(y_true: np.ndarray, y_pred: np.ndarray, classes: np.ndarray) -> float:
    """Macro F1 over the classes present in the window (true or predicted), zero_division = 0,
    the same definition as the experiment's metrics restricted to the window."""
    f1s = []
    for c in classes:
        tp = np.sum((y_true == c) & (y_pred == c))
        fp = np.sum((y_true != c) & (y_pred == c))
        fn = np.sum((y_true == c) & (y_pred != c))
        denom = 2 * tp + fp + fn
        f1s.append(0.0 if denom == 0 else 2 * tp / denom)
    return float(np.mean(f1s)) if f1s else 0.0


def series(db: Session, window: int = DEFAULT_WINDOW) -> dict[ModelType, list[Point]]:
    out: dict[ModelType, list[Point]] = {}
    newest = (
        select(ClassificationRequest.id)
        .where(
            ClassificationRequest.origin == FlowOrigin.SENSOR,
            ClassificationRequest.true_label.is_not(None),
        )
        .order_by(ClassificationRequest.id.desc())
        .limit(MAX_FLOWS)
        .subquery()
    )
    rows = db.execute(
        select(
            Model.model_type,
            ClassificationRequest.id,
            ClassificationRequest.requested_at,
            ClassificationRequest.true_label,
            Classification.predicted_class,
        )
        .join(Classification, Classification.request_id == ClassificationRequest.id)
        .join(Model, Model.id == Classification.model_id)
        .where(
            ClassificationRequest.id.in_(select(newest.c.id)),
            Classification.state == JobState.DONE,
            Model.task == Task.MULTICLASS,
        )
        .order_by(ClassificationRequest.id)
    ).all()
    by_type: dict[ModelType, list] = {}
    for r in rows:
        by_type.setdefault(r.model_type, []).append(r)
    for model_type in LIVE_TYPES:
        flows = by_type.get(model_type, [])
        if not flows:
            continue
        y_true = np.array([f.true_label.value for f in flows])
        y_pred = np.array([f.predicted_class.value for f in flows])
        n = len(flows)
        step = max(1, n // MAX_POINTS)
        ends = list(range(step, n + 1, step))
        if ends[-1] != n:
            ends.append(n)
        points = []
        for end in ends:
            start = max(0, end - window)
            t, p = y_true[start:end], y_pred[start:end]
            classes = np.unique(np.concatenate([t, p]))
            points.append(
                Point(
                    index=end,
                    at=flows[end - 1].requested_at,
                    f1_macro=_macro_f1(t, p, classes),
                    accuracy=float(np.mean(t == p)),
                    n=len(t),
                )
            )
        out[model_type] = points
    return out


def markers(db: Session, since: datetime | None) -> list[Marker]:
    """Changes of an active multiclass model (activation or rollback) since the first flow."""
    q = select(AuditEvent).where(AuditEvent.event_type == EventType.ACTIVE_MODEL_CHANGED)
    if since is not None:
        q = q.where(AuditEvent.occurred_at >= since)
    out = []
    for e in db.execute(q.order_by(AuditEvent.id)).scalars():
        d = e.detail or {}
        if d.get("tarea") != Task.MULTICLASS.value:
            continue
        out.append(
            Marker(
                at=e.occurred_at,
                model_type=str(d.get("tipo")),
                version=str(d.get("despues")),
                rollback=bool(d.get("reversion", False)),
            )
        )
    return out
