"""FastAPI application: the console and detection engine of the RisQit NIDS (contract 5.0.0).

It serves the reference experiment's pre-trained models, runs the simulated stream (sensor) and
keeps alerts, verdicts and the audit log. It never trains."""

import logging
import os
import signal
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import (
    alerts,
    audit,
    auth,
    classify,
    config,
    health,
    history,
    live,
    metrics,
    models,
    monitoring,
    profiles,
    retraining,
    soc,
    users,
)
from app.api.deps import CodedHTTPError
from app.api.errors import errors
from app.config import get_settings
from app.db.models import Model
from app.db.session import get_engine
from app.registry import mounts, scan, selfcheck
from app.registry.store import STORE
from app.registry.testset import TESTSET, TestSetUnavailableError
from app.security import origin
from app.services import models as model_service

log = logging.getLogger("risqit.api")


def configure_logging() -> None:
    """INFO for the service's own loggers (risqit.*): uvicorn only configures its own, so the
    registry's startup report used to be dropped and only warnings reached `docker compose logs`."""
    logger = logging.getLogger("risqit")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.propagate = False


def start_registry() -> list[str]:
    """Register new artifacts and load the active models. Never prevents the API from starting:
    a failure leaves the models unavailable with the reason (GET /api/config/active and
    /api/system/status). Returns the mount problems found (empty when the mounts are fine)."""
    settings = get_settings()
    artifacts_dir, results_dir = Path(settings.artifacts_dir), Path(settings.results_dir)
    found: list[str] = []
    results_only = False
    try:
        with Session(get_engine(), expire_on_commit=False) as db:
            # Models registered with their artifact (not the results-only ones of a fresh clone).
            registered = (
                db.execute(
                    select(func.count()).select_from(Model).where(Model.artifact_verified)
                ).scalar_one()
                > 0
            )
            found = mounts.problems(
                artifacts_dir, models_registered=registered, results_dir=results_dir
            )
            for problem in found:
                log.error("%s %s", problem, mounts.RESTART_HINT)
            if registered and mounts.is_empty(artifacts_dir):
                # Nothing to scan or load: say why every active model is missing.
                model_service.mark_active_unavailable(
                    db, STORE, f"{found[0]} {mounts.RESTART_HINT}"
                )
            else:
                report = scan.scan(db, artifacts_dir, results_dir)
                log.info(
                    "Registro: %d nuevos, %d solo resultados, %d verificados, %d rechazados, "
                    "%d ya registrados, %d activados.",
                    len(report.registered),
                    len(report.results_only),
                    len(report.verified),
                    len(report.rejected),
                    report.already_registered,
                    len(report.activated),
                )
                model_service.load_active(db, STORE)
                results_only = not db.execute(
                    select(func.count()).select_from(Model).where(Model.artifact_verified)
                ).scalar_one()
                if results_only:
                    log.warning(
                        "Modo solo resultados: no hay artefactos en ./artifacts. El Panel muestra "
                        "el experimento de referencia; para clasificar hay que obtener los modelos "
                        "(README)."
                    )
        if not (registered and mounts.is_empty(artifacts_dir)):
            try:  # verify the common test set now, so the first flow detail is fast
                TESTSET.get(STORE)
            except TestSetUnavailableError as exc:
                log.warning("Atributos del conjunto de prueba no disponibles: %s", exc)
    except Exception as exc:
        log.exception("No se pudo escanear o cargar los modelos al iniciar.")
        STORE.startup_error = f"No se pudo escanear o cargar los modelos al iniciar: {exc}"
    model_service.log_startup_report(STORE)
    selfcheck.write_status(STORE, found, results_only=results_only)
    return found


def _restart_for_mounts(delay_s: float) -> None:
    """Exit after `delay_s` (meanwhile the API reports the reason) so Docker's restart policy
    starts the container again with its mounts."""

    def stop() -> None:
        log.error("Reinicio del servicio para volver a montar ./artifacts y ./results.")
        os.kill(os.getpid(), signal.SIGTERM)

    timer = threading.Timer(delay_s, stop)
    timer.daemon = True
    timer.start()


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    if settings.registry_autoload:
        configure_logging()
        log.info("Orígenes permitidos: %s", ", ".join(settings.allowed_origins))
        selfcheck.clear_status()  # a report from a previous run never passes the self-check
        if start_registry() and settings.mount_restart_seconds > 0:
            _restart_for_mounts(settings.mount_restart_seconds)
    yield


app = FastAPI(
    title="RisQit API",
    version="5.0.0",  # frozen contract (docs/openapi.json)
    description=(
        "Sistema de detección de intrusiones de red (NIDS) con aprendizaje automático: un "
        "sensor de tráfico simulado (CIC-IDS2017), un motor de detección con Random Forest, "
        "XGBoost y un QSVC simulado, alertas con triaje y notificaciones (NIST SP 800-94)."
    ),
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
    lifespan=lifespan,
)
API_PREFIX = "/api"
# Every router of the API; tests walk this tuple to check that each route has a guard.
ROUTERS = (
    *(
        m.router
        for m in (health, auth, users, profiles, audit, models, config, metrics, classify, history)
    ),
    monitoring.router,
    alerts.router,
    soc.router,
    retraining.router,
    live.router,
)

origin.install(app)


@app.exception_handler(CodedHTTPError)
async def _coded_error(_: Request, exc: CodedHTTPError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail, "code": exc.code}, status_code=exc.status_code)


for router in ROUTERS:
    # Every non-public route can answer 401 (no session) and 403 (permission or Origin).
    common = {} if router is health.router else errors(401, 403)
    app.include_router(router, prefix=API_PREFIX, responses=common)
