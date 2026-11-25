"""In-memory active models of the API process, keyed by (model type, task).

Swaps are atomic (one dict assignment under a lock) and happen only after the database
transaction that changed the active model has committed.
"""

import threading

from app.db.enums import ModelType, Task
from app.registry.loader import LoadedModel

CLASSIFYING_TYPES = (
    ModelType.RF,
    ModelType.XGB,
    ModelType.QSVC,
)  # the SVM control never classifies


class ActiveModels:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._models: dict[tuple[ModelType, Task], LoadedModel] = {}
        self.unavailable: dict[tuple[ModelType, Task], str] = {}  # why a model is not loaded
        self.startup_error: str | None = None  # the startup scan itself failed

    def get(self, model_type: ModelType, task: Task) -> LoadedModel | None:
        return self._models.get((model_type, task))

    def all(self) -> list[LoadedModel]:
        return list(self._models.values())

    def for_task(self, task: Task) -> list[LoadedModel]:
        return [m for t in CLASSIFYING_TYPES if (m := self.get(t, task)) is not None]

    def swap(self, model: LoadedModel) -> None:
        with self._lock:
            models = dict(self._models)
            models[(model.model_type, model.task)] = model
            self._models = models
            self.unavailable.pop((model.model_type, model.task), None)

    def mark_unavailable(self, model_type: ModelType, task: Task, reason: str) -> None:
        with self._lock:
            models = dict(self._models)
            models.pop((model_type, task), None)
            self._models = models
            self.unavailable[(model_type, task)] = reason

    def clear(self) -> None:
        with self._lock:
            self._models = {}
            self.unavailable = {}
            self.startup_error = None


STORE = ActiveModels()


def get_store() -> ActiveModels:
    return STORE
