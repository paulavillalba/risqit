"""Shared synthetic builders for tests (moved out of the removed alerts tests, 01/12)."""

from datetime import UTC, datetime

from app.db.enums import FlowOrigin, JobState, ModelType, Task, TrafficClass
from app.db.models import Classification, ClassificationRequest
from app.registry.store import STORE
from tests.artifacts import FEATURES

A, B = TrafficClass.ATTACK, TrafficClass.BENIGN
RF, XGB, QSVC = ModelType.RF, ModelType.XGB, ModelType.QSVC


def make_request(db, user_id: int, preds: dict[ModelType, TrafficClass | None]) -> int:
    """A synthetic manual request with chosen predictions (None = QSVC still pending)."""
    req = ClassificationRequest(
        user_id=user_id,
        origin=FlowOrigin.MANUAL,
        task=Task.BINARY,
        features={f: 0.0 for f in FEATURES},
    )
    now = datetime.now(UTC)
    for model_type, cls in preds.items():
        model = STORE.get(model_type, Task.BINARY)
        if cls is None:
            req.classifications.append(
                Classification(model_id=model.model_id, state=JobState.PENDING)
            )
        else:
            req.classifications.append(
                Classification(
                    model_id=model.model_id,
                    state=JobState.DONE,
                    predicted_class=cls,
                    score=0.9,
                    time_ms=1.0,
                    attempts=1,
                    started_at=now,
                    finished_at=now,
                )
            )
    db.add(req)
    db.commit()
    return req.id
