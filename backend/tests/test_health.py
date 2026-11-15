from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.db.session import get_engine
from app.main import app


def _client_with(engine) -> TestClient:
    app.dependency_overrides[get_engine] = lambda: engine
    return TestClient(app)


def teardown_function():
    app.dependency_overrides.clear()


def test_health_ok_when_database_reachable():
    # In-memory SQLite stands in for Postgres: this test only checks the route logic.
    response = _client_with(create_engine("sqlite://")).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_degraded_when_database_unreachable():
    engine = create_engine("postgresql+psycopg://x:x@127.0.0.1:1/none?connect_timeout=1")
    response = _client_with(engine).get("/api/health")
    assert response.status_code == 503
    assert response.json()["database"] == "unreachable"


def test_openapi_served_under_api_prefix():
    assert _client_with(create_engine("sqlite://")).get("/api/openapi.json").status_code == 200
