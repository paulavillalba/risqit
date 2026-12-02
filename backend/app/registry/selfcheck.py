"""Startup self-check of the active models.

The API writes what it loaded at startup to a small JSON file inside its container;
`python -m app.cli selfcheck` (run by `make up`, `make e2e` and `make smoke-real` right after the
stack comes up) reads it and fails, with the reason of each model, unless every active model of
both tasks is loaded and the mounts are in place.

Results-only mode (replanteo 01/12): on a fresh clone without ./artifacts, the reference
experiment is registered only from its committed results and no model can classify. That is an
expected state, not a failure: the self-check passes and says so (`results_only`).
"""

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from app.config import get_settings
from app.db.enums import Task
from app.registry.store import CLASSIFYING_TYPES, ActiveModels


def status_path() -> Path:
    return Path(get_settings().registry_status_file)


def clear_status() -> None:
    status_path().unlink(missing_ok=True)


def write_status(
    store: ActiveModels, mount_problems: list[str], *, results_only: bool = False
) -> None:
    models = []
    for task in Task:
        for model_type in CLASSIFYING_TYPES:
            loaded = store.get(model_type, task)
            models.append(
                {
                    "model_type": model_type.value,
                    "task": task.value,
                    "version": loaded.version if loaded else None,
                    "loaded": loaded is not None,
                    "reason": store.unavailable.get((model_type, task)),
                }
            )
    payload = {
        "written_at": datetime.now(UTC).isoformat(),
        "pid": os.getpid(),
        "mount_problems": mount_problems,
        "results_only": results_only,
        "startup_error": store.startup_error,
        "models": models,
    }
    path = status_path()
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)  # atomic: the CLI never reads half a file
    except OSError:
        pass  # the report is a convenience; the API keeps serving without it


def evaluate(payload: dict) -> list[str]:
    """Problems that make the self-check fail (empty list = healthy)."""
    found = list(payload.get("mount_problems") or [])
    if payload.get("startup_error"):
        found.append(payload["startup_error"])
    if payload.get("results_only"):
        return found  # no artifact at all: the models cannot load, and that is expected
    for m in payload.get("models", []):
        if not m["loaded"]:
            reason = m["reason"] or "no hay modelo activo en la base."
            found.append(f"{m['model_type']} {m['task']}: {reason}")
    if not payload.get("models"):
        found.append("El informe de inicio no trae modelos.")
    return found


def wait_and_check(timeout_s: float = 90.0, poll_s: float = 1.0) -> tuple[dict | None, list[str]]:
    """Wait for the API's startup report and evaluate it."""
    deadline = time.monotonic() + timeout_s
    path = status_path()
    while not path.is_file():
        if time.monotonic() > deadline:
            return None, [
                f"La API no escribió el informe de inicio ({path}) en {timeout_s:.0f} s: "
                "revisá `docker compose logs api`."
            ]
        time.sleep(poll_s)
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload, evaluate(payload)
