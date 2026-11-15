"""FastAPI application. Serves pre-trained models; it never trains."""

from fastapi import FastAPI

from app.api import health

app = FastAPI(
    title="RisQit API",
    version="0.1.0",
    description="Detección de intrusiones híbrida clásico-cuántica sobre CIC-IDS2017.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
app.include_router(health.router, prefix="/api")
