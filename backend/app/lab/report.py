"""The pre-validation report of a dataset (shown before confirming; stored as the record's
`informeConjuntoDatos` when confirmed). Every field is computed from the uploaded file."""

from typing import Literal

from pydantic import BaseModel


class ColumnInfo(BaseModel):
    name: str
    role: Literal["atributo", "etiqueta", "excluida", "seudonimizada"]
    reason: str | None = None
    personal_data: str | None = None  # kind detected (app.lab.governance.KINDS)
    port: bool = False  # looks like a port: excluded unless the analyst opts back in


class LabelOption(BaseModel):
    name: str
    distinct_values: int
    suggested: bool


class ClassCount(BaseModel):
    name: str
    rows_before: int  # after reading, before cleaning
    rows_after: int  # after cleaning and subsampling


class CleaningRule(BaseModel):
    rule: str
    description: str
    rows_removed: int
    by_class: dict[str, int] = {}


class Subsample(BaseModel):
    applied: bool
    rows_before: int
    rows_after: int
    method: str | None = None


class Estimate(BaseModel):
    model_type: str
    seconds: float


class CheckItem(BaseModel):
    item: str
    ok: bool
    reason: str | None = None


class DatasetReport(BaseModel):
    purpose: Literal["entrenamiento", "clasificacion"]
    raw_sha256: str
    size_bytes: int
    encoding: str | None = None
    delimiter: str | None = None
    rows_raw: int = 0
    columns_raw: int = 0
    columns: list[ColumnInfo] = []
    label_options: list[LabelOption] = []
    label_column: str | None = None
    task: Literal["binaria", "multiclase"] | None = None
    classes: list[ClassCount] = []
    cleaning: list[CleaningRule] = []
    constant_columns_removed: list[str] = []
    attributes: list[str] = []
    rows_final: int = 0
    subsample: Subsample | None = None
    components: int | None = None  # PCA components = qubits of the QSVC
    estimate: list[Estimate] = []
    estimate_note: str | None = None
    ports_kept: list[str] = []  # port columns the analyst chose to keep (shortcut warning)
    checklist: list[CheckItem] = []
    ok: bool = False
