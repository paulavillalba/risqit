"""Turning `solicitud` + `clasificacion` rows into the API's ClassificationOut."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.schemas import ClassificationOut, ModelResult
from app.db.enums import FlowOrigin, JobState, ModelType
from app.db.models import Classification, ClassificationRequest, User

TYPE_ORDER = {ModelType.RF: 0, ModelType.XGB: 1, ModelType.QSVC: 2, ModelType.SVM: 3}


def load_requests(db: Session, ids: Sequence[int]) -> list[ClassificationRequest]:
    rows = (
        db.execute(
            select(ClassificationRequest)
            .where(ClassificationRequest.id.in_(ids))
            .options(
                selectinload(ClassificationRequest.classifications).selectinload(
                    Classification.model
                )
            )
            .execution_options(populate_existing=True)
        )
        .scalars()
        .all()
    )
    order = {i: n for n, i in enumerate(ids)}
    return sorted(rows, key=lambda r: order[r.id])


def to_out(
    db: Session, requests: Sequence[ClassificationRequest], *, with_features: bool = False
) -> list[ClassificationOut]:
    user_ids = {r.user_id for r in requests}
    users = dict(db.execute(select(User.id, User.username).where(User.id.in_(user_ids))).all())
    out = []
    for r in requests:
        results = sorted(
            (
                ModelResult(
                    model_type=c.model.model_type,
                    display_name=c.model.manifest["display_name"],
                    version=c.model.version,
                    state=c.state,
                    predicted_class=c.predicted_class,
                    score=c.score,
                    score_label=c.model.manifest["score_label"],
                    time_ms=c.time_ms,
                    error=c.error,
                    attempts=c.attempts,
                )
                for c in r.classifications
            ),
            key=lambda m: TYPE_ORDER[m.model_type],
        )
        done = {m.predicted_class for m in results if m.state == JobState.DONE}
        out.append(
            ClassificationOut(
                request_id=r.id,
                task=r.task,
                origin=r.origin,
                requested_at=r.requested_at,
                username=users.get(r.user_id, ""),
                test_flow_id=r.test_flow_id,
                # The dataset label of a stream flow is only for the live evaluation: never
                # shown next to the models' answers (it would bias the analyst's verdict).
                true_label=None if r.origin == FlowOrigin.SENSOR else r.true_label,
                stream_flow_id=r.stream_flow_id,
                source_ip=str(r.source_ip) if r.source_ip else None,
                destination_ip=str(r.destination_ip) if r.destination_ip else None,
                destination_port=r.destination_port,
                protocol=r.protocol,
                results=results,
                disagreement=len(done) > 1,
                features=r.features if with_features else None,
            )
        )
    return out
