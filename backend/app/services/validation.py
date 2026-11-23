"""Validating a pasted CSV row or an uploaded CSV against the models' attribute schema.

The attribute list (names and order) comes from the active models' artifacts, which carry the
same list as data/processed/schema.json (its SHA-256 is in every manifest). Every problem is
reported by attribute so the UI can say exactly what is wrong.
"""

import csv
import io
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Problem:
    attribute: str | None
    problem: str


class RowValidationError(ValueError):
    def __init__(self, problems: list[Problem]):
        super().__init__("; ".join(p.problem for p in problems))
        self.problems = problems


def _number(name: str, raw: str) -> tuple[float | None, Problem | None]:
    text = raw.strip()
    if not text:
        return None, Problem(name, "falta el valor")
    try:
        value = float(text)
    except ValueError:
        return None, Problem(name, f"no es numérico: '{text[:40]}'")
    if not math.isfinite(value):
        return None, Problem(name, "no puede ser infinito ni NaN")
    return value, None


def values_from_mapping(header: list[str], row: list[str], features: list[str]) -> dict[str, float]:
    """Validate one row given its header; returns {attribute: value} in schema order."""
    problems: list[Problem] = []
    names = [h.strip() for h in header]
    seen = set()
    for name in names:
        if name in seen:
            problems.append(Problem(name, "atributo repetido en el encabezado"))
        seen.add(name)
    for name in features:
        if name not in seen:
            problems.append(Problem(name, "falta el atributo"))
    for name in names:
        if name not in features:
            problems.append(Problem(name, "atributo desconocido"))
    if len(row) != len(names):
        problems.append(
            Problem(None, f"la fila tiene {len(row)} valores y el encabezado {len(names)} columnas")
        )
    values: dict[str, float] = {}
    if not problems:
        for name, raw in zip(names, row, strict=True):
            value, problem = _number(name, raw)
            if problem:
                problems.append(problem)
            else:
                values[name] = value
    if problems:
        raise RowValidationError(problems)
    return {name: values[name] for name in features}


def parse_pasted_row(text: str, features: list[str]) -> dict[str, float]:
    """One CSV row, optionally preceded by its header line. Without a header, the values must
    follow the schema order."""
    lines = [line for line in text.strip().splitlines() if line.strip()]
    if not lines:
        raise RowValidationError([Problem(None, "la fila está vacía")])
    if len(lines) > 2:
        raise RowValidationError([Problem(None, "pegá una sola fila (con o sin encabezado)")])
    parsed = list(csv.reader(lines))
    if len(parsed) == 2:
        return values_from_mapping(parsed[0], parsed[1], features)
    row = parsed[0]
    if len(row) != len(features):
        raise RowValidationError(
            [
                Problem(
                    None,
                    f"se esperaban {len(features)} valores en el orden del esquema"
                    f" y hay {len(row)}",
                )
            ]
        )
    return values_from_mapping(features, row, features)


@dataclass
class BatchParse:
    rows: list[tuple[int, dict[str, float]]]  # (CSV line number, values)
    invalid: list[tuple[int, list[Problem]]]


def parse_batch(content: bytes, features: list[str]) -> BatchParse:
    """CSV with a header line; each data row is validated independently."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise RowValidationError([Problem(None, "el archivo no está en UTF-8")]) from exc
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        raise RowValidationError([Problem(None, "el archivo está vacío")])
    header_problems = [
        Problem(n, "falta el atributo") for n in features if n not in {h.strip() for h in header}
    ]
    if header_problems:
        raise RowValidationError(header_problems)
    result = BatchParse(rows=[], invalid=[])
    for line_no, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        try:
            result.rows.append((line_no, values_from_mapping(header, row, features)))
        except RowValidationError as exc:
            result.invalid.append((line_no, exc.problems))
    return result
