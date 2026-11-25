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
    # An empty ./artifacts or ./results mount (Docker Desktop + WSL restarting containers before
    # WSL is ready) is reported for this long, then the API exits so Docker restarts it with its
    # mounts. 0 turns the restart off.
    mount_restart_seconds: float = 45.0
    # Startup report of the active models, read by `python -m app.cli selfcheck` (make up/e2e).
    registry_status_file: str = "/tmp/risqit-registry.json"
    worker_poll_seconds: float = 1.0
    # Lab (increment 6B): processed datasets, user-trained models and results (named volume).
    lab_dir: str = "/lab"
    # HMAC-SHA256 key for pseudonymized columns; pseudonymization is refused if empty.
    pseudonym_secret: str = ""
    # The experiment's configuration (grids, CV, seeds), read-only, for the trainer.
    experiment_config: str = "/config/experiment.yaml"
    # Common test set (contract 2.4.0): test.parquet and schema.json only, read-only, verified
    # against the active models' manifests before use. Empty directory = attributes unavailable.
    testset_dir: str = "/testset"

    # Outgoing mail (password recovery and the test email). MAIL_MODE=smtp uses the real server
    # below (e.g. Gmail with an app password); MAIL_MODE=mailpit uses the local Mailpit catcher
    # (tests, e2e and offline demos). Secrets live only in .env.
    mail_mode: str = "mailpit"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_starttls: bool = True
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    mail_from_name: str = "RisQit"
    mailpit_host: str = "mailpit"
    mailpit_smtp_port: int = 1025
    mail_timeout_seconds: float = 20.0
    # Seconds to wait before each retry (3 attempts in all); tests shorten them.
    mail_retry_delays: list[float] = [3.0, 10.0]


@lru_cache
def get_settings() -> Settings:
    return Settings()
