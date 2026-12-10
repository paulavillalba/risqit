from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DB, require_permission
from app.api.errors import errors
from app.db.enums import EventType, ModelType, Permission, SettingKey, Severity, Task
from app.db.models import Model, Setting
from app.registry.loader import ArtifactIntegrityError, ArtifactMissingError
from app.registry.store import CLASSIFYING_TYPES, ActiveModels, get_store
from app.services import audit, mail, recovery
from app.services import models as model_service
from app.services.auth import AuthContext

router = APIRouter(prefix="/config", tags=["config"])
CanView = Annotated[AuthContext, Depends(require_permission(Permission.VIEW_DASHBOARD))]
CanReadSettings = Annotated[
    AuthContext,
    Depends(
        require_permission(Permission.VIEW_DASHBOARD, Permission.CLASSIFY, Permission.EDIT_SETTINGS)
    ),
]
CanConfigure = Annotated[AuthContext, Depends(require_permission(Permission.EDIT_SETTINGS))]
Store = Annotated[ActiveModels, Depends(get_store)]

# Bounds for each setting (validated as a whole before writing; docs/db-schema.md 3.12).
SETTING_BOUNDS = {
    SettingKey.BATCH_MAX_MB: (1, 50),
    SettingKey.BATCH_MAX_QSVC_ROWS: (0, 10_000),
    SettingKey.TRAINING_MAX_MINUTES: (5, 480),
    SettingKey.SIMULATION_MAX_RATE: (1, 20),
    SettingKey.ALERT_GROUPING_MINUTES: (0, 60),  # 0: never group
    SettingKey.NOTIFY_WINDOW_MINUTES: (1, 60),
    SettingKey.NOTIFY_MAX_PER_HOUR: (1, 60),
    SettingKey.ALERT_RETENTION_DAYS: (0, 3650),  # 0: keep closed alerts forever
}


class ActiveModelOut(BaseModel):
    model_type: ModelType
    task: Task
    version: str | None
    display_name: str | None
    size: int | None
    attack_proportion: float | None
    loaded: bool
    unavailable_reason: str | None


class ActiveChange(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "model_type": "qsvc",
                    "task": "binaria",
                    "version": "qsvc-binary_n2000_p50-8015d1e7",
                }
            ]
        }
    )
    model_type: ModelType
    task: Task
    version: str


class SettingOut(BaseModel):
    key: SettingKey
    value: Any
    description: str


class SettingChange(BaseModel):
    key: SettingKey
    value: int | str = Field(
        description="Un entero dentro del rango de la clave; para "
        "`notificacion_severidad_minima`, critica, alta, media o baja."
    )


def _active(db, store: ActiveModels) -> list[ActiveModelOut]:
    rows = {
        (m.model_type, m.task): m for m in db.execute(select(Model).where(Model.active)).scalars()
    }
    out = []
    for task in Task:
        for model_type in CLASSIFYING_TYPES:
            m = rows.get((model_type, task))
            out.append(
                ActiveModelOut(
                    model_type=model_type,
                    task=task,
                    version=m.version if m else None,
                    display_name=m.manifest["display_name"] if m else None,
                    size=m.size if m else None,
                    attack_proportion=float(m.attack_proportion) if m else None,
                    loaded=store.get(model_type, task) is not None,
                    unavailable_reason=store.unavailable.get((model_type, task)),
                )
            )
    return out


@router.get("/active", response_model=list[ActiveModelOut])
def get_active(ctx: CanView, db: DB, store: Store) -> list[ActiveModelOut]:
    """Modelo activo por algoritmo y tarea (RF, XGBoost y QSVC; el SVM de control no clasifica)."""
    return _active(db, store)


@router.put(
    "/active",
    response_model=list[ActiveModelOut],
    responses=errors(404, 503),
)
def put_active(
    body: ActiveChange, request: Request, ctx: CanConfigure, db: DB, store: Store
) -> list[ActiveModelOut]:
    """Cambia el modelo activo: base de datos y memoria en una misma operación."""
    try:
        model_service.set_active(
            db, store, body.model_type, body.task, body.version, actor=ctx.user.id, request=request
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except model_service.ModelUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"{exc} No se cambió el modelo activo."
        ) from exc
    except ArtifactMissingError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"Falta el artefacto ({exc}); no se cambió el modelo activo.",
        ) from exc
    except ArtifactIntegrityError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "El artefacto no pasó la verificación de integridad (SHA-256); "
            "no se cambió el modelo activo.",
        ) from exc
    return _active(db, store)


@router.get("/settings", response_model=list[SettingOut])
def get_settings_route(ctx: CanReadSettings, db: DB) -> list[SettingOut]:
    """Parámetros del sistema."""
    rows = db.execute(select(Setting).order_by(Setting.id)).scalars()
    return [SettingOut(key=r.key, value=r.value, description=r.description) for r in rows]


@router.put("/settings", response_model=SettingOut)
def put_setting(body: SettingChange, request: Request, ctx: CanConfigure, db: DB) -> SettingOut:
    """Cambia un parámetro del sistema (validado por clave)."""
    if body.key == SettingKey.NOTIFY_MIN_SEVERITY:
        if body.value not in {s.value for s in Severity}:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "La severidad mínima tiene que ser critica, alta, media o baja.",
            )
    elif body.key == SettingKey.ALERT_RETENTION_ACTION:
        if body.value not in ("anonimizar", "eliminar"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "La acción de retención tiene que ser anonimizar o eliminar.",
            )
    else:
        if not isinstance(body.value, int) or isinstance(body.value, bool):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "El valor tiene que ser un número entero."
            )
        low, high = SETTING_BOUNDS[body.key]
        if not low <= body.value <= high:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"El valor debe estar entre {low} y {high}."
            )
    row = db.execute(select(Setting).where(Setting.key == body.key)).scalar_one()
    before, row.value = row.value, body.value
    audit.record(
        db,
        EventType.SETTING_CHANGED,
        user_id=ctx.user.id,
        request=request,
        detail={"clave": body.key.value, "antes": before, "despues": body.value},
    )
    db.commit()
    return SettingOut(key=row.key, value=row.value, description=row.description)


def setting_value(db, key: SettingKey) -> int:
    return int(db.execute(select(Setting.value).where(Setting.key == key)).scalar_one())


# --- Outgoing mail (contract 2.4.0) ---------------------------------------------------------


class MailStatus(BaseModel):
    mode: str
    server: str | None
    sender: str | None
    configured: bool
    problem: str | None
    mailpit_ui: str | None


class MailTestJob(BaseModel):
    id: str
    to: str
    state: str  # enviando | enviado | fallido
    attempt: int
    attempts: int
    error: str | None


def _job_out(job) -> MailTestJob:
    return MailTestJob(
        id=job.id,
        to=job.to,
        state=job.state,
        attempt=job.attempt,
        attempts=job.attempts,
        error=job.error,
    )


@router.get("/mail", response_model=MailStatus)
def mail_status(ctx: CanConfigure) -> MailStatus:
    """Cómo se envían los correos (MAIL_MODE del .env), sin mostrar secretos."""
    try:
        cfg = mail.config()
    except mail.MailConfigError as exc:
        return MailStatus(
            mode="smtp",
            server=None,
            sender=None,
            configured=False,
            problem=str(exc),
            mailpit_ui=None,
        )
    return MailStatus(
        mode=cfg.mode,
        server=cfg.description,
        sender=cfg.sender,
        configured=True,
        problem=None,
        mailpit_ui="/mailpit/" if cfg.mode == "mailpit" else None,
    )


@router.post(
    "/mail/test",
    response_model=MailTestJob,
    status_code=status.HTTP_202_ACCEPTED,
)
def mail_test(ctx: CanConfigure) -> MailTestJob:
    """«Probar envío de correo»: manda un correo de prueba al usuario que lo pide. El envío
    ocurre fuera del pedido (con reintentos); la interfaz consulta el resultado con
    `GET /api/config/mail/test/{job_id}`. El resultado queda en el registro de eventos."""
    if not ctx.user.email:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Tu usuario no tiene correo: cargalo en «Mi cuenta» y volvé a probar.",
        )
    subject, text, html = recovery.test_email(ctx.user.full_name or ctx.user.username)
    job = mail.OUTBOX.send(
        kind="prueba",
        to=ctx.user.email,
        subject=subject,
        text=text,
        html=html,
        actor_id=ctx.user.id,
        audit_detail={"idUsuario": ctx.user.id},
    )
    return _job_out(job)


@router.get("/mail/test/{job_id}", response_model=MailTestJob, responses=errors(404))
def mail_test_status(job_id: str, ctx: CanConfigure) -> MailTestJob:
    """Estado del correo de prueba: enviando (con el intento actual), enviado o fallido (con el
    error del servidor explicado en español)."""
    job = mail.OUTBOX.job(job_id)
    if job is None or job.kind != "prueba":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El envío no existe.")
    return _job_out(job)
