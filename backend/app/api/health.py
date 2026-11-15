from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import Engine

from app.db.session import database_is_reachable, get_engine

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    database: str


@router.get("/health", response_model=HealthResponse)
def health(response: Response, engine: Annotated[Engine, Depends(get_engine)]) -> HealthResponse:
    """Liveness + database reachability. Public route (no session required)."""
    if database_is_reachable(engine):
        return HealthResponse(status="ok", database="ok")
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(status="degraded", database="unreachable")
