"""Startup check of the read-only mounts (./artifacts, ./results).

With Docker Desktop + WSL 2, containers restarted by Docker before the WSL distribution is ready
get their bind mounts as empty directories (seen on 25/11: /artifacts and /results empty in the
api and the worker, while the database still had six active models). Restarting the container
mounts them again, so a process that finds an empty mount reports why and then exits to let the
restart policy (`unless-stopped`) start it again with the mounts in place.
"""

from pathlib import Path

RESTART_HINT = (
    "El servicio se reinicia solo para volver a montarlo; si sigue igual, "
    "ejecutá `make down && make up`."
)


def is_empty(path: Path) -> bool:
    return not path.is_dir() or not any(path.iterdir())


def problems(
    artifacts_dir: Path, *, models_registered: bool, results_dir: Path | None = None
) -> list[str]:
    """Mounts that are empty although they cannot be: models registered in the database with no
    artifacts on disk, or a results directory without the committed results."""
    found = []
    if models_registered and is_empty(artifacts_dir):
        found.append(
            f"El directorio de artefactos {artifacts_dir} está vacío, pero la base tiene modelos "
            "registrados: el montaje de ./artifacts no está disponible."
        )
    if results_dir is not None and is_empty(results_dir):
        found.append(
            f"El directorio de resultados {results_dir} está vacío: el montaje de ./results no "
            "está disponible."
        )
    return found
