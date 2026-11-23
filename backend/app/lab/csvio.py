"""Reading an uploaded CSV in memory (nothing is written to disk).

Encoding: UTF-8 (with or without BOM), else Latin-1. Delimiter: the candidate among
`, ; TAB |` that splits the first lines into the same number (> 1) of fields. A header line is
required. Rows with a different number of fields than the header make the file malformed.
"""

import csv
import io
from dataclasses import dataclass

DELIMITERS = (",", ";", "\t", "|")
DELIMITER_NAMES = {",": "coma", ";": "punto y coma", "\t": "tabulación", "|": "barra vertical"}
MAX_COLUMNS = 500
SNIFF_LINES = 20


class CsvError(ValueError):
    """Unreadable or malformed CSV, with a Spanish message for the report."""


@dataclass(frozen=True)
class ParsedCsv:
    encoding: str
    delimiter: str
    header: list[str]
    rows: list[list[str]]


def decode(content: bytes) -> tuple[str, str]:
    try:
        return content.decode("utf-8-sig"), "UTF-8"
    except UnicodeDecodeError:
        return content.decode("latin-1"), "Latin-1"


def detect_delimiter(text: str) -> str:
    """The candidate that splits the header into the most fields (> 1) and that most of the
    first lines agree with; rows that disagree are reported later as malformed."""
    lines = [ln for ln in text.splitlines()[:SNIFF_LINES] if ln.strip()]
    if not lines:
        raise CsvError("El archivo está vacío.")
    best = None
    for d in DELIMITERS:
        try:
            counts = [len(row) for row in csv.reader(lines, delimiter=d)]
        except csv.Error:
            continue
        header = counts[0]
        if header < 2:
            continue
        score = (sum(c == header for c in counts), header)
        if best is None or score > best[1]:
            best = (d, score)
    if best is None:
        raise CsvError(
            "No se pudo detectar el separador: el encabezado no se divide en columnas con coma, "
            "punto y coma, tabulación ni barra vertical."
        )
    return best[0]


def _looks_numeric(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        return False


def parse(content: bytes) -> ParsedCsv:
    text, encoding = decode(content)
    if "\x00" in text:
        raise CsvError("El archivo no es un CSV de texto (contiene bytes nulos).")
    delimiter = detect_delimiter(text)
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter, strict=True))
    except csv.Error as exc:
        raise CsvError(f"CSV malformado: {exc}.") from exc
    rows = [r for r in rows if any(cell.strip() for cell in r)]
    header = [h.strip() for h in rows[0]]
    if len(header) > MAX_COLUMNS:
        raise CsvError(f"El archivo tiene {len(header)} columnas; el máximo es {MAX_COLUMNS}.")
    if any(not h for h in header):
        raise CsvError("El encabezado tiene columnas sin nombre.")
    if len(set(header)) != len(header):
        dup = sorted({h for h in header if header.count(h) > 1})
        raise CsvError(f"El encabezado repite columnas: {', '.join(dup)}.")
    if all(_looks_numeric(h) for h in header):
        raise CsvError(
            "La primera fila parece datos, no un encabezado: el CSV debe tener encabezado."
        )
    data = rows[1:]
    bad = [i + 2 for i, r in enumerate(data) if len(r) != len(header)]
    if bad:
        shown = ", ".join(str(n) for n in bad[:5])
        raise CsvError(
            f"CSV malformado: {len(bad)} filas no tienen {len(header)} columnas "
            f"(líneas {shown}{'…' if len(bad) > 5 else ''})."
        )
    if not data:
        raise CsvError("El archivo solo tiene encabezado, sin filas de datos.")
    return ParsedCsv(encoding, delimiter, header, data)
