"""The quantum queue is the `clasificacion` table itself (docs/db-schema.md, section 3.9).

A job is claimed with ONE atomic statement (UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP
LOCKED LIMIT 1) RETURNING), so two workers can never take the same row. Only QSVC rows are ever
`pendiente`: classical rows are written already completed (or failed) by the API.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.enums import FlowOrigin, JobState, TrafficClass
from app.db.models import Classification, ClassificationRequest, Model
from app.services import alerts

MAX_ATTEMPTS = 3
TIMEOUT_S = 60.0
RECOVERED_ERROR = "Interrumpida: el trabajador se reinició mientras la procesaba."


@dataclass(frozen=True)
class Job:
    classification_id: int
    attempts: int
    version: str
    path: str
    sha256: str
    features: list[str]
    values: dict[str, Any]


def claim(db: Session) -> Job | None:
    """Take the oldest pending job (or None) and commit the claim."""
    next_id = (
        select(Classification.id)
        .where(Classification.state == JobState.PENDING)
        .order_by(Classification.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    stmt = (
        update(Classification)
        .where(Classification.id == next_id)
        .values(state=JobState.RUNNING, started_at=func.now(), attempts=Classification.attempts + 1)
        .returning(
            Classification.id,
            Classification.attempts,
            Classification.model_id,
            Classification.request_id,
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        db.commit()
        return None
    model = db.get(Model, row.model_id)
    request = db.get(ClassificationRequest, row.request_id)
    db.commit()
    return Job(
        classification_id=row.id,
        attempts=row.attempts,
        version=model.version,
        path=model.path,
        sha256=model.sha256,
        features=list(model.manifest["data"]["features"]),
        values=dict(request.features or {}),
    )


def _now() -> datetime:
    return datetime.now(UTC)


def complete(db: Session, job_id: int, predicted: str, score: float, time_ms: float) -> None:
    """Store the QSVC answer and, for a flow of the simulated stream, recompute its alert
    (contract 5.0.0) in the same transaction."""
    db.execute(
        update(Classification)
        .where(Classification.id == job_id)
        .values(
            state=JobState.DONE,
            predicted_class=TrafficClass(predicted),
            score=score,
            time_ms=time_ms,
            error=None,
            finished_at=_now(),
        )
    )
    request_id = db.execute(
        select(Classification.request_id).where(Classification.id == job_id)
    ).scalar_one()
    request = db.get(ClassificationRequest, request_id)
    if request is not None and request.origin == FlowOrigin.SENSOR:
        alerts.on_flow_classified(db, request)
    db.commit()


def fail(db: Session, job_id: int, error: str) -> JobState:
    """Back to `pendiente` while attempts remain; `fallido` after the third one."""
    row = db.get(Classification, job_id)
    if row.attempts >= MAX_ATTEMPTS:
        row.state, row.finished_at = JobState.FAILED, _now()
    else:
        row.state, row.started_at = JobState.PENDING, None
    row.error = error[:1000]
    state = row.state
    db.commit()
    return state


def recover(db: Session) -> int:
    """At startup: jobs left `en_proceso` by a crash are retried or failed. Returns how many."""
    rows = (
        db.execute(
            select(Classification)
            .where(Classification.state == JobState.RUNNING)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.error = RECOVERED_ERROR
        if row.attempts >= MAX_ATTEMPTS:
            row.state, row.finished_at = JobState.FAILED, _now()
        else:
            row.state, row.started_at = JobState.PENDING, None
    db.commit()
    return len(rows)
