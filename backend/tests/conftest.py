"""Test fixtures against a real PostgreSQL (the ephemeral `db-test` service of the `test` profile).

The schema is migrated once into a template database; each test that needs the database gets a
fresh copy (CREATE DATABASE ... TEMPLATE), so tests are isolated and see the migration's seeds.
All users, passwords and events created here are synthetic test data.
"""

import os
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.api.deps import _session_factory
from app.config import get_settings
from app.db.models import Profile, User
from app.db.session import get_engine
from app.main import app, start_registry
from app.registry.store import STORE
from app.registry.testset import TESTSET
from app.security import passwords
from app.services.mail import OUTBOX

ORIGIN = "https://localhost"
SECRET = "test-only-secret-not-used-anywhere-else"
PASSWORD = "synthetic-test-passphrase-42"  # passes the policy; synthetic
BACKEND_DIR = Path(__file__).resolve().parents[1]
TEMPLATE_DB = "risqit_template"
# The experiment's configuration: repo checkout locally, /config inside the test container.
EXPERIMENT_CONFIG = next(
    p
    for p in (BACKEND_DIR.parent / "config" / "experiment.yaml", Path("/config/experiment.yaml"))
    if p.is_file()
)

# Argon2 is deliberately slow; hash the shared test password once.
_PASSWORD_HASH = passwords.hash_password(PASSWORD)


def _base_url() -> URL:
    return make_url(os.environ["DATABASE_URL"])


def _admin_engine():
    return create_engine(_base_url().set(database="postgres"), isolation_level="AUTOCOMMIT")


def alembic_config(url: URL) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["url"] = url.render_as_string(hide_password=False)
    cfg.attributes["configure_logger"] = False
    return cfg


def create_database(name: str, template: str | None = None) -> URL:
    engine = _admin_engine()
    with engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        suffix = f' TEMPLATE "{template}"' if template else ""
        conn.execute(text(f'CREATE DATABASE "{name}"{suffix}'))
    engine.dispose()
    return _base_url().set(database=name)


def drop_database(name: str) -> None:
    engine = _admin_engine()
    with engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    engine.dispose()


@pytest.fixture(scope="session")
def template_db() -> Iterator[str]:
    url = create_database(TEMPLATE_DB)
    command.upgrade(alembic_config(url), "head")
    yield TEMPLATE_DB
    drop_database(TEMPLATE_DB)


@pytest.fixture
def db_url(template_db, monkeypatch, tmp_path_factory) -> Iterator[URL]:
    name = f"risqit_t_{uuid.uuid4().hex[:10]}"
    url = create_database(name, template=template_db)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    monkeypatch.setenv("SESSION_SECRET", SECRET)
    monkeypatch.setenv("PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("REGISTRY_AUTOLOAD", "false")
    monkeypatch.setenv("LAB_DIR", str(tmp_path_factory.mktemp("lab")))
    monkeypatch.setenv("PSEUDONYM_SECRET", "synthetic-test-pseudonym-secret")
    monkeypatch.setenv("EXPERIMENT_CONFIG", str(EXPERIMENT_CONFIG))
    monkeypatch.setenv("MAIL_RETRY_DELAYS", "[0.05, 0.05]")
    STORE.clear()
    TESTSET.clear()
    get_settings.cache_clear()
    get_engine.cache_clear()
    _session_factory.cache_clear()
    yield url
    OUTBOX.wait()  # background mail threads write to this database: let them finish
    get_engine().dispose()
    STORE.clear()
    get_settings.cache_clear()
    get_engine.cache_clear()
    _session_factory.cache_clear()
    drop_database(name)


@pytest.fixture
def db(db_url) -> Iterator[Session]:
    engine = create_engine(db_url)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(db_url) -> Iterator[TestClient]:
    with TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN}) as c:
        yield c


def new_client() -> TestClient:
    return TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN})


def make_user(
    db: Session, username: str, profile: str = "Administrador", *, active: bool = True
) -> User:
    profile_id = db.execute(select(Profile.id).where(Profile.name == profile)).scalar_one()
    user = User(
        username=username, password_hash=_PASSWORD_HASH, profile_id=profile_id, active=active
    )
    db.add(user)
    db.commit()
    return user


def login(client: TestClient, username: str, password: str = PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def logged_in(db: Session, username: str, profile: str = "Administrador") -> TestClient:
    """Synthetic user with the given profile and a client already logged in."""
    make_user(db, username, profile)
    c = new_client()
    assert login(c, username).status_code == 200
    return c


@pytest.fixture(scope="session")
def synthetic_artifacts(tmp_path_factory) -> tuple[Path, Path]:
    """Synthetic artifacts/ and results/ built once per session (read-only for tests)."""
    from tests.artifacts import build

    return build(tmp_path_factory.mktemp("synthetic"))


@pytest.fixture
def artifact_dirs(synthetic_artifacts, tmp_path) -> tuple[Path, Path]:
    """A private copy that a test may tamper with."""
    artifacts, results = synthetic_artifacts
    shutil.copytree(artifacts, tmp_path / "artifacts")
    shutil.copytree(results, tmp_path / "results")
    shutil.copytree(artifacts.parent / "testset", tmp_path / "testset")
    return tmp_path / "artifacts", tmp_path / "results"


def point_registry(monkeypatch, artifacts: Path, results: Path) -> None:
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts))
    monkeypatch.setenv("RESULTS_DIR", str(results))
    # The synthetic common test set is built next to artifacts/ (tests/artifacts.py).
    monkeypatch.setenv("TESTSET_DIR", str(artifacts.parent / "testset"))
    monkeypatch.setenv("REGISTRY_STATUS_FILE", str(artifacts.parent / "registry-status.json"))
    get_settings.cache_clear()
    TESTSET.clear()


@pytest.fixture
def registry(db_url, synthetic_artifacts, monkeypatch):
    """Synthetic artifacts registered and the active models loaded, as at API startup."""
    point_registry(monkeypatch, *synthetic_artifacts)
    start_registry()
    return synthetic_artifacts
