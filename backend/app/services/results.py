"""Turning `solicitud` + `clasificacion` rows into the API's ClassificationOut."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.schemas import AlertRef, ClassificationOut, ModelResult, Verdict
from app.db.enums import JobState, ModelType
from app.db.models import Alert, Classification, ClassificationRequest, Feedback, User
from app.services.alerts import severity_expr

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
    ids = [r.id for r in requests]
    feedback = {
        f.request_id: f
        for f in db.execute(select(Feedback).where(Feedback.request_id.in_(ids))).scalars()
    }
    alerts = {
        a.request_id: (a, sev)
        for a, sev in db.execute(
            select(Alert, severity_expr()).where(Alert.request_id.in_(ids))
        ).all()
    }
    user_ids = {r.user_id for r in requests} | {f.user_id for f in feedback.values()}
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
                true_label=r.true_label,
                results=results,
                disagreement=len(done) > 1,
                features=r.features if with_features else None,
                verdict=Verdict(
                    true_class=fb.true_class,
                    origin=fb.origin.value,
                    username=users.get(fb.user_id, ""),
                    recorded_at=fb.recorded_at,
                )
                if (fb := feedback.get(r.id))
                else None,
                alert=AlertRef(id=al[0].id, state=al[0].state.value, severity=al[1])
                if (al := alerts.get(r.id))
                else None,
            )
        )
    return out
