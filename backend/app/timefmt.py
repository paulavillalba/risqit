"""The one shared date/time formatter of the service (27/11).

Timestamps are stored and sent in UTC; every date shown to a person (PDF, CSV, mail) is in
Argentina time, whatever the server's time zone. Argentina has no DST since 2009, so the
fixed offset fallback is exact.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone, tzinfo

try:
    from zoneinfo import ZoneInfo

    LOCAL_TZ: tzinfo = ZoneInfo("America/Argentina/Buenos_Aires")
except Exception:  # pragma: no cover - images without tzdata
    LOCAL_TZ = timezone(timedelta(hours=-3), "ART")


def local_time(value: datetime) -> datetime:
    """A naive datetime is UTC (the database stores UTC)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(LOCAL_TZ)


def fmt_datetime(value: datetime) -> str:
    return local_time(value).strftime("%d/%m/%Y %H:%M:%S")


def now_local() -> datetime:
    return datetime.now(LOCAL_TZ)
