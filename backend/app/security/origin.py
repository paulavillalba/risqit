"""Origin check on state-changing requests (CSRF defense on top of SameSite=Strict)."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db.enums import EventType
from app.db.session import get_engine
from app.services import audit

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
ORIGIN_REJECTED = "Origen no permitido."


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def verify_origin(request: Request, call_next):
        if request.method in UNSAFE_METHODS and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin not in get_settings().allowed_origins:
                _audit_rejection(app, request, origin)
                return JSONResponse({"detail": ORIGIN_REJECTED}, status_code=403)
        return await call_next(request)


def _audit_rejection(app: FastAPI, request: Request, origin: str | None) -> None:
    from app.api.deps import _session_factory  # local import: avoids a cycle at startup

    engine = app.dependency_overrides.get(get_engine, get_engine)()
    try:
        with _session_factory(engine)() as db:
            audit.record(
                db,
                EventType.ACCESS_DENIED,
                user_id=None,
                request=request,
                detail={
                    "motivo": "origen",
                    "origen": (origin or "")[:200],
                    "metodo": request.method,
                    "ruta": request.url.path,
                },
            )
            db.commit()
    except Exception:  # auditing must never turn a 403 into a 500
        pass
