"""Commit helper for operations covered by the profile-manager guard rail."""

from typing import Any

from fastapi import HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.enums import EventType
from app.services import audit, guard
from app.services.auth import AuthContext


def guarded_commit(db: Session, request: Request, ctx: AuthContext, detail: dict[str, Any]) -> None:
    """Check the guard rail in the service, commit, and turn a violation (service or the
    database backstop) into a 409 that is itself audited."""
    try:
        guard.ensure_managers_remain(db)
        db.commit()
    except Exception as exc:
        if not (isinstance(exc, guard.LastProfileManagerError) or guard.is_guard_violation(exc)):
            raise
        db.rollback()
        audit.record(
            db,
            EventType.ACCESS_DENIED,
            user_id=ctx.user.id,
            request=request,
            detail={"motivo": "ultimo_gestor_perfiles", "intento": detail},
        )
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, guard.LAST_MANAGER_MESSAGE) from exc


class ErrorOut(BaseModel):
    detail: str
    code: str | None = Field(
        default=None,
        description="Código estable para la interfaz: «cambio_contrasena_requerido» (403 mientras "
        "el usuario no eligió su contraseña), «cuenta_pendiente» y «cuenta_rechazada» (403 del "
        "inicio de sesión con la contraseña correcta de una cuenta autorregistrada que no está "
        "activa).",
    )


_DESCRIPTIONS = {
    400: "Pedido incorrecto.",
    401: "Sin sesión, o la sesión venció o fue revocada.",
    403: "El perfil no tiene el permiso requerido, el Origin no está permitido, o el usuario "
    "todavía tiene que elegir su contraseña (code = cambio_contrasena_requerido).",
    404: "El recurso no existe.",
    409: "Conflicto con el estado actual (nombre repetido, último gestor de perfiles, transición "
    "de alerta no permitida, simulación ya iniciada o detenida, o reentrenamiento que todavía no "
    "se puede lanzar).",
    413: "El archivo supera el tamaño máximo configurado.",
    422: "Los datos no son válidos (el mensaje dice cuál).",
    429: "Demasiados pedidos en poco tiempo.",
    503: "Los modelos necesarios no están disponibles (no cargados o fallaron la verificación).",
}


def errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI `responses` entries for the given error codes, all with body {"detail": str}."""
    return {code: {"model": ErrorOut, "description": _DESCRIPTIONS[code]} for code in codes}
