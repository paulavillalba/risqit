"""CSV exports (reports). Every text cell that a spreadsheet could interpret as a formula
(starting with = + - @, tab or carriage return) is prefixed with an apostrophe (OWASP "CSV
injection"). Numbers are written as numbers, so negative values are not altered."""

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.db.enums import EventType
from app.services import audit

DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
# OpenAPI description of every CSV download (the 200 is a file, not JSON).
CSV_RESPONSE = {
    200: {
        "description": "Archivo CSV (UTF-8 con BOM).",
        "content": {"text/csv": {"schema": {"type": "string"}}},
    }
}


def safe_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "sí" if value else "no"
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    text = str(value)
    return "'" + text if text.startswith(DANGEROUS) else text


def to_csv(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([safe_cell(h) for h in header])
    for row in rows:
        writer.writerow([safe_cell(v) for v in row])
    return buffer.getvalue()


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
    """Audited CSV download. `name` is fixed by the route (never user input)."""
    audit.record(
        db,
        EventType.EXPORT,
        user_id=actor,
        request=http,
        detail={"reporte": name, "filas": len(rows), "filtros": filters or {}},
    )
    db.commit()
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return Response(
        content="﻿" + to_csv(header, rows),  # BOM: Excel opens UTF-8 correctly
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}-{stamp}.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )
