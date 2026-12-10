"""Shared queue operations for the lab tables `entrenamiento` and `clasificacionConjunto`
(same pattern as the quantum queue: one atomic UPDATE … FOR UPDATE SKIP LOCKED)."""

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.enums import JobState, WorkerType
from app.db.models import DatasetClassification, Retraining, Training, Worker

MAX_ATTEMPTS = {Training: 2, DatasetClassification: 3, Retraining: 1}
RECOVERED = "Interrumpida: el servicio se reinició mientras la procesaba."


def now() -> datetime:
    return datetime.now(UTC)


def claim(db: Session, cls) -> tuple[int, int] | None:
    next_id = (
        select(cls.id)
        .where(cls.state == JobState.PENDING)
        .order_by(cls.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    row = db.execute(
        update(cls)
        .where(cls.id == next_id)
        .values(state=JobState.RUNNING, started_at=func.now(), attempts=cls.attempts + 1)
        .returning(cls.id, cls.attempts)
    ).first()
    db.commit()
    return (row.id, row.attempts) if row else None


def fail(db: Session, cls, job_id: int, error: str) -> JobState:
    row = db.get(cls, job_id)
    if row.attempts >= MAX_ATTEMPTS[cls]:
        row.state, row.finished_at = JobState.FAILED, now()
    else:
        row.state, row.started_at = JobState.PENDING, None
    row.error = error[:1000]
    state = row.state
    db.commit()
    return state


def recover(db: Session, cls) -> int:
    rows = (
        db.execute(
            select(cls).where(cls.state == JobState.RUNNING).with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.error = RECOVERED
        if row.attempts >= MAX_ATTEMPTS[cls]:
            row.state, row.finished_at = JobState.FAILED, now()
        else:
            row.state, row.started_at = JobState.PENDING, None
    db.commit()
    return len(rows)


def heartbeat(db: Session, name: str, worker_type: WorkerType, started_at: datetime) -> None:
    """Upsert the process's row in `trabajador` (status page: alive if seen in the last 30 s)."""
    from sqlalchemy.dialects.postgresql import insert

    stmt = insert(Worker).values(
        name=name, worker_type=worker_type, started_at=started_at, heartbeat_at=func.now()
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=[Worker.__table__.c.nombreTrabajador],
            set_={
                "tipoTrabajador": worker_type,
                "fechaInicioTrabajador": started_at,
                "fechaLatidoTrabajador": func.now(),
            },
        )
    )
    db.commit()
