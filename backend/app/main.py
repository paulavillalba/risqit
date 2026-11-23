"""FastAPI application. Serves pre-trained models; it never trains."""

from fastapi import FastAPI

from app.api import audit, auth, health, profiles, users
from app.security import origin

app = FastAPI(
    title="RisQit API",
    version="0.1.0",
    description="Detección de intrusiones híbrida clásico-cuántica sobre CIC-IDS2017.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
API_PREFIX = "/api"
# Every router of the API; tests walk this tuple to check that each route has a guard.
ROUTERS = tuple(module.router for module in (health, auth, users, profiles, audit))

origin.install(app)
for router in ROUTERS:
    app.include_router(router, prefix=API_PREFIX)
