"""Reports (contract 2.4.0): every export is one `Report` (title, readable filters, Spanish
column headers, rows of Python values) served as CSV or PDF, and every download is audited.

CSV for a Spanish-locale Excel: UTF-8 with BOM, ";" separator, decimal comma, dates as
dd/mm/aaaa hh:mm:ss (Argentina time), booleans "Sí"/"No", labels instead of codes (the routes
pass labels). Every text cell that a spreadsheet could interpret as a formula (starting with
= + - @, tab or carriage return) is prefixed with an apostrophe (OWASP "CSV injection");
numbers are formatted by us, so a negative number is never altered.

PDF: generated on the server (app.services.pdf) with the logo, the title, the filters, who
generated it and when, the table with its header row repeated on every page, landscape when
the table is wide, and "Página X de Y".
"""

import csv
import io
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Any

from fastapi import Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.db.enums import EventType
from app.services import audit

DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
SEPARATOR = ";"
try:  # Argentina time for readable dates (no DST since 2009, so a fixed offset is exact)
    from zoneinfo import ZoneInfo

    LOCAL_TZ: timezone | Any = ZoneInfo("America/Argentina/Buenos_Aires")
except Exception:  # pragma: no cover - images without tzdata
    LOCAL_TZ = timezone(timedelta(hours=-3), "ART")

# OpenAPI description of every download (the 200 is a file, not JSON).
CSV_RESPONSE = {
    200: {
        "description": "Archivo CSV para Excel en español (UTF-8 con BOM, separador «;», coma "
        "decimal).",
        "content": {"text/csv": {"schema": {"type": "string"}}},
    }
}
PDF_RESPONSE = {
    200: {
        "description": "Reporte PDF (logo, filtros, autor y fecha, «Página X de Y»).",
        "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
    }
}
PDF_MAX_ROWS = 2_000


@dataclass
class Report:
    name: str  # file name stem, fixed by the route (never user input)
    title: str
    columns: list[str]
    rows: list[Sequence[Any]]
    filters: list[tuple[str, str]] = field(default_factory=list)  # readable, for the PDF
    audit_filters: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    # Columns shown in the PDF (indexes); None = all. Wide reports (e.g. 68 attributes) keep
    # every column in the CSV and a readable subset in the PDF.
    pdf_columns: list[int] | None = None
    # Decimal places for float columns (index -> places); default: up to 4, trailing zeros cut.
    decimals: dict[int, int] = field(default_factory=dict)


def local_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(LOCAL_TZ)


def fmt_datetime(value: datetime) -> str:
    return local_time(value).strftime("%d/%m/%Y %H:%M:%S")


def fmt_number(value: float | int | Decimal, places: int | None = None) -> str:
    """Decimal comma, no thousands separator (Excel in Spanish reads it as a number)."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    v = float(value)
    if math.isnan(v) or math.isinf(v):
        return ""
    if places is not None:
        text = f"{v:.{places}f}"
    else:
        text = f"{v:.6f}".rstrip("0").rstrip(".") if abs(v) < 1e15 else f"{v:.6e}"
    if text in ("-0", ""):
        text = "0"
    return text.replace(".", ",")


def safe_text(text: str) -> str:
    return "'" + text if text.startswith(DANGEROUS) else text


def safe_cell(value: Any, places: int | None = None) -> str:
    """One CSV cell as text (see the module docstring)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, (int, float, Decimal)):
        return fmt_number(value, places)
    if isinstance(value, datetime):
        return fmt_datetime(value)
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, Enum):
        value = value.value
    return safe_text(str(value))


def to_csv(header: Sequence[str], rows: Iterable[Sequence[Any]], decimals=None) -> str:
    decimals = decimals or {}
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=SEPARATOR, lineterminator="\r\n")
    writer.writerow([safe_text(str(h)) for h in header])
    for row in rows:
        writer.writerow([safe_cell(v, decimals.get(i)) for i, v in enumerate(row)])
    return buffer.getvalue()


def _audit(db: Session, report: Report, fmt: str, actor: int, http: Request) -> None:
    audit.record(
        db,
        EventType.EXPORT,
        user_id=actor,
        request=http,
        detail={
            "reporte": report.name,
            "formato": fmt,
            "filas": len(report.rows),
            "filtros": {k: _plain(v) for k, v in report.audit_filters.items()},
        },
    )
    db.commit()


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return float(value)
    return value


def _download(content: bytes, media: str, name: str, ext: str) -> Response:
    stamp = datetime.now(LOCAL_TZ).strftime("%Y%m%d-%H%M%S")
    return Response(
        content=content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{name}-{stamp}.{ext}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


def csv_report(db: Session, report: Report, *, actor: int, http: Request) -> Response:
    """Audited CSV download."""
    _audit(db, report, "csv", actor, http)
    text = "﻿" + to_csv(report.columns, report.rows, report.decimals)
    return _download(text.encode("utf-8"), "text/csv; charset=utf-8", report.name, "csv")


def pdf_report(
    db: Session, report: Report, *, actor: int, actor_name: str, http: Request
) -> Response:
    """Audited PDF download."""
    from app.services import pdf  # reportlab is imported only when a PDF is requested

    _audit(db, report, "pdf", actor, http)
    content = pdf.render(report, generated_by=actor_name, generated_at=datetime.now(UTC))
    return _download(content, "application/pdf", report.name, "pdf")


def csv_response(
    db: Session,
    *,
    name: str,
    header: Sequence[str],
    rows: list[Sequence[Any]],
    actor: int,
    http: Request,
    filters: dict | None = None,
) -> Response:
    """Plain audited CSV (kept for simple exports)."""
    report = Report(
        name=name, title=name, columns=list(header), rows=rows, audit_filters=filters or {}
    )
    return csv_report(db, report, actor=actor, http=http)


# --- Readable labels (the CSV and the PDF show these, never the stored codes) ----------------

ORIGIN = {
    "prueba": "Flujo de prueba",
    "manual": "Registro manual",
    "lote": "Lote CSV",
    "simulacion": "Simulación en vivo",
}
TASK = {"binaria": "Binaria", "multiclase": "Multiclase"}
JOB_STATE = {
    "pendiente": "Pendiente",
    "en_proceso": "En proceso",
    "completado": "Completado",
    "fallido": "Fallido",
}
ALERT_STATE = {
    "nueva": "Nueva",
    "en_revision": "En revisión",
    "confirmada": "Confirmada",
    "falso_positivo": "Falso positivo",
}
SEVERITY = {"alta": "Alta", "media": "Media", "baja": "Baja"}
FEEDBACK_ORIGIN = {"alerta": "Cierre de alerta", "historial": "Historial"}
MODEL = {
    "rf": "Random Forest",
    "xgb": "XGBoost",
    "qsvc": "QSVC (simulado)",
    "svm": "SVM clásico (control)",
}
ROLE = {"control": "Control", "compared": "Comparado"}


def label(mapping: dict[str, str], value: Any) -> str | None:
    if value is None:
        return None
    key = value.value if isinstance(value, Enum) else str(value)
    return mapping.get(key, key)


def filters_text(pairs: Iterable[tuple[str, Any]]) -> list[tuple[str, str]]:
    """Readable filter list for the PDF; unset filters are left out."""
    out = []
    for name, value in pairs:
        if value is None or value == "":
            continue
        if isinstance(value, datetime):
            value = fmt_datetime(value)
        elif isinstance(value, bool):
            value = "Sí" if value else "No"
        out.append((name, str(value)))
    return out


def actor_name(user) -> str:
    """How the PDF names who generated it: "Full Name (username)" or the username."""
    return f"{user.full_name} ({user.username})" if user.full_name else user.username
