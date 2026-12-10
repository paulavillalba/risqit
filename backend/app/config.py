"""Service settings, read only from environment variables (secrets never live in the repo)."""

import ipaddress
import re
from functools import cached_property, lru_cache
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$"
)


def _valid_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(_HOSTNAME.match(host))


def parse_origins(value: str) -> tuple[str, ...]:
    """PUBLIC_ORIGIN: one origin or a comma-separated list, normalized as browsers send them.

    Each entry must be exactly `https://host[:port]` (no path, query, user or fragment); the
    host is lowercased and the default port 443 dropped. Anything else is rejected at startup,
    so a typo never silently widens or empties the allowlist."""
    origins: list[str] = []
    for raw in value.split(","):
        entry = raw.strip().rstrip("/")
        if not entry:
            continue
        parts = urlsplit(entry)
        try:
            port = parts.port
        except ValueError:
            port = -1
        if (
            parts.scheme.lower() != "https"
            or not parts.hostname
            or not _valid_host(parts.hostname.lower())
            or parts.username is not None
            or parts.password is not None
            or parts.path
            or parts.query
            or parts.fragment
            or port == -1
        ):
            raise ValueError(
                f"PUBLIC_ORIGIN: «{entry}» no es un origen válido; "
                "se espera https://host o https://host:puerto, separados por comas."
            )
        host = parts.hostname.lower()
        if ":" in host:  # IPv6 literal
            host = f"[{host}]"
        origin = f"https://{host}" if port in (None, 443) else f"https://{host}:{port}"
        if origin not in origins:
            origins.append(origin)
    if not origins:
        raise ValueError("PUBLIC_ORIGIN está vacío: se necesita al menos un origen https://.")
    return tuple(origins)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str = "postgresql+psycopg://risqit:risqit@localhost:5432/risqit"
    session_secret: str = ""
    # Origins the app is opened from (comma-separated, e.g. https://localhost plus a tailnet
    # name). The Origin check accepts exactly these; the first is the default for links.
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
    # The simulated stream (contract 5.0.0): stream.parquet + stream.json written by `make
    # stream`, read-only. Never the common test set (checked before use).
    stream_dir: str = "/stream"
    # Retraining base (item 9): the reference multiclass training subsamples of repetition 0
    # (`make retrain-base`, data/retrain), read-only. Never the common test set (checked).
    retrain_dir: str = "/retrain"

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

    @field_validator("public_origin")
    @classmethod
    def _valid_origins(cls, value: str) -> str:
        parse_origins(value)
        return value

    @cached_property
    def allowed_origins(self) -> tuple[str, ...]:
        return parse_origins(self.public_origin)


@lru_cache
def get_settings() -> Settings:
    return Settings()
