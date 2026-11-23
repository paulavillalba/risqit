"""Service settings, read only from environment variables (secrets never live in the repo)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str = "postgresql+psycopg://risqit:risqit@localhost:5432/risqit"
    session_secret: str = ""
    public_origin: str = "https://localhost"
    artifacts_dir: str = "/artifacts"
    results_dir: str = "/results"
    # Scan /artifacts and load the active models when the API starts (tests turn it off).
    registry_autoload: bool = True
    worker_poll_seconds: float = 1.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
