"""FastAPI application. Serves pre-trained models; it never trains."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.api import (
    audit,
    auth,
    classify,
    config,
    health,
    history,
    metrics,
    models,
    profiles,
    users,
)
from app.api.errors import errors
from app.config import get_settings
from app.db.session import get_engine
from app.registry import scan
from app.registry.store import STORE
from app.security import origin
from app.services import models as model_service

log = logging.getLogger("risqit.api")


def start_registry() -> None:
    """Register new artifacts and load the active models. Never prevents the API from starting:
    a failure leaves the models unavailable (reported by GET /api/config/active)."""
    settings = get_settings()
    try:
        with Session(get_engine(), expire_on_commit=False) as db:
            report = scan.scan(db, Path(settings.artifacts_dir), Path(settings.results_dir))
            model_service.load_active(db, STORE)
        log.info(
            "Registro: %d nuevos, %d rechazados, %d ya registrados, %d activados.",
            len(report.registered),
            len(report.rejected),
            report.already_registered,
            len(report.activated),
        )
    except Exception:
        log.exception("No se pudo escanear o cargar los modelos al iniciar.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if get_settings().registry_autoload:
        start_registry()
    yield


app = FastAPI(
    title="RisQit API",
    version="1.0.0",  # frozen contract (docs/openapi.json)
    description="Detección de intrusiones híbrida clásico-cuántica sobre CIC-IDS2017.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
    lifespan=lifespan,
)
API_PREFIX = "/api"
# Every router of the API; tests walk this tuple to check that each route has a guard.
ROUTERS = tuple(
    module.router
    for module in (health, auth, users, profiles, audit, models, config, metrics, classify, history)
)

origin.install(app)
for router in ROUTERS:
    # Every non-public route can answer 401 (no session) and 403 (permission or Origin).
    common = {} if router is health.router else errors(401, 403)
    app.include_router(router, prefix=API_PREFIX, responses=common)
