"""Classification requests (RF-CLA-01, RF-CLA-02, RNF-03, RNF-04).

- Test flow: the three active models answer at once with the predictions the experiment stored
  for that flow (test_predictions.parquet, verified by SHA-256), plus the true label.
- Manual row / batch: RF and XGBoost predict in the request; the QSVC row is queued as
  `pendiente` for the quantum worker. A failure of one model never touches the others' rows.
"""

import time
import uuid
from datetime import UTC, datetime

import numpy as np
from sqlalchemy.orm import Session

from app.db.enums import FlowOrigin, JobState, ModelType, Task, TrafficClass
from app.db.models import Classification, ClassificationRequest
from app.registry.inference import predict
from app.registry.loader import LoadedModel
from app.registry.store import CLASSIFYING_TYPES, ActiveModels
from app.services import alerts


class ModelsUnavailableError(RuntimeError):
    pass


class TestFlowNotFoundError(LookupError):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def active_models(store: ActiveModels, task: Task) -> dict[ModelType, LoadedModel]:
    models = {m.model_type: m for m in store.for_task(task)}
    missing = [t.value for t in CLASSIFYING_TYPES if t not in models]
    if missing:
        raise ModelsUnavailableError(
            f"No hay modelo activo disponible para: {', '.join(missing)} ({task.value})."
        )
    feature_lists = {tuple(m.features) for m in models.values()}
    if len(feature_lists) != 1:
        raise ModelsUnavailableError("Los modelos activos no comparten el mismo esquema.")
    return models


def features_of(models: dict[ModelType, LoadedModel]) -> list[str]:
    return models[ModelType.RF].features


def _done(model: LoadedModel, predicted: str, score: float, time_ms: float) -> Classification:
    t = now()
    return Classification(
        model_id=model.model_id,
        state=JobState.DONE,
        predicted_class=TrafficClass(predicted),
        score=float(score),
        time_ms=float(time_ms),
        attempts=1,
        started_at=t,
        finished_at=t,
    )


def _failed(model: LoadedModel, error: str) -> Classification:
    t = now()
    return Classification(
        model_id=model.model_id,
        state=JobState.FAILED,
        error=error[:500],
        attempts=1,
        started_at=t,
        finished_at=t,
    )


def _queued(model: LoadedModel) -> Classification:
    return Classification(model_id=model.model_id, state=JobState.PENDING)


def classify_test_flow(
    db: Session,
    store: ActiveModels,
    user_id: int,
    task: Task,
    flow_id: int,
    origin: FlowOrigin = FlowOrigin.TEST,
) -> ClassificationRequest:
    models = active_models(store, task)
    rows = {}
    for model_type, model in models.items():
        if flow_id not in model.predictions.index:
            raise TestFlowNotFoundError(f"El flujo {flow_id} no está en el conjunto de prueba.")
        rows[model_type] = model.predictions.loc[flow_id]
    request = ClassificationRequest(
        user_id=user_id,
        origin=origin,
        task=task,
        test_flow_id=flow_id,
        true_label=TrafficClass(str(rows[ModelType.RF]["y_true"])),
    )
    for model_type, model in models.items():
        row = rows[model_type]
        request.classifications.append(
            _done(model, str(row["y_pred"]), float(row["score"]), model.inference_ms or 0.0)
        )
    db.add(request)
    db.flush()
    alerts.ensure_alert(db, request.id)
    db.commit()
    return request


def _classic(model: LoadedModel, x: np.ndarray) -> tuple[list[str], list[float], float] | str:
    """Predict with a classical model; returns (classes, scores, ms per row) or an error."""
    try:
        t0 = time.perf_counter()
        out = predict(model.model_obj, x)
        elapsed_ms = (time.perf_counter() - t0) * 1000 / len(x)
        return out.predicted, out.score, elapsed_ms
    except Exception as exc:  # isolated: the other models still answer
        return f"{exc.__class__.__name__}: {exc}"


def classify_rows(
    db: Session,
    store: ActiveModels,
    user_id: int,
    task: Task,
    rows: list[dict[str, float]],
    *,
    origin: FlowOrigin,
    qsvc_limit: int | None = None,
) -> tuple[list[ClassificationRequest], uuid.UUID | None]:
    """Manual (one row) or batch: RF/XGB now, QSVC queued (up to `qsvc_limit` rows)."""
    models = active_models(store, task)
    features = features_of(models)
    x = np.array([[r[f] for f in features] for r in rows], dtype=np.float64)
    batch_id = uuid.uuid4() if origin == FlowOrigin.BATCH else None
    classic = {t: _classic(models[t], x) for t in (ModelType.RF, ModelType.XGB)}
    requests = []
    for i, values in enumerate(rows):
        request = ClassificationRequest(
            user_id=user_id, origin=origin, task=task, features=values, batch_id=batch_id
        )
        for model_type, result in classic.items():
            if isinstance(result, str):
                request.classifications.append(_failed(models[model_type], result))
            else:
                predicted, scores, ms = result
                request.classifications.append(
                    _done(models[model_type], predicted[i], scores[i], ms)
                )
        if qsvc_limit is None or i < qsvc_limit:
            request.classifications.append(_queued(models[ModelType.QSVC]))
        db.add(request)
        requests.append(request)
    db.flush()
    for request in requests:
        alerts.ensure_alert(db, request.id)
    db.commit()
    return requests, batch_id


def summarize(
    requests: list[ClassificationRequest], models: dict[ModelType, LoadedModel]
) -> dict[str, dict[str, int]]:
    by_id = {m.model_id: t.value for t, m in models.items()}
    counts: dict[str, dict[str, int]] = {}
    for request in requests:
        for c in request.classifications:
            if c.state == JobState.DONE and c.predicted_class is not None:
                bucket = counts.setdefault(by_id[c.model_id], {})
                bucket[c.predicted_class.value] = bucket.get(c.predicted_class.value, 0) + 1
    return counts
