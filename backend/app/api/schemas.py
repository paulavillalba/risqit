"""Response/request schemas shared by the model, metrics and classification routes."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.db.enums import FlowOrigin, JobState, ModelType, Task, TrafficClass
from app.db.models import Model
from app.registry.manifest import condition_id


class MetricValue(BaseModel):
    value: float
    std: float | None = None
    n: int | None = None


class ModelOut(BaseModel):
    version: str
    model_type: ModelType
    display_name: str
    role: str  # "compared" or "control" (SVM clásico)
    score_label: str
    task: Task
    size: int
    attack_proportion: float
    condition: str
    active: bool
    sha256: str
    registered_at: datetime


def model_out(m: Model) -> ModelOut:
    return ModelOut(
        version=m.version,
        model_type=m.model_type,
        display_name=m.manifest["display_name"],
        role=m.manifest["role"],
        score_label=m.manifest["score_label"],
        task=m.task,
        size=m.size,
        attack_proportion=float(m.attack_proportion),
        condition=condition_id(m.task, m.size, m.attack_proportion),
        active=m.active,
        sha256=m.sha256,
        registered_at=m.registered_at,
    )


class ModelResult(BaseModel):
    """One model's result for a classification request."""

    model_type: ModelType
    display_name: str
    version: str
    state: JobState
    predicted_class: TrafficClass | None
    score: float | None
    score_label: str
    time_ms: float | None
    error: str | None
    attempts: int


class Verdict(BaseModel):
    """The analyst's verdict on the true class (retroalimentacion)."""

    true_class: TrafficClass
    origin: str  # "alerta" | "historial"
    username: str
    recorded_at: datetime


class AlertRef(BaseModel):
    id: int
    state: str
    severity: str


class ClassificationOut(BaseModel):
    request_id: int
    task: Task
    origin: FlowOrigin
    requested_at: datetime
    username: str
    test_flow_id: int | None
    true_label: TrafficClass | None
    results: list[ModelResult]
    disagreement: bool  # completed models predicted different classes
    features: dict[str, Any] | None = None
    verdict: Verdict | None = None
    alert: AlertRef | None = None
