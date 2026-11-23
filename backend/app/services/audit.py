"""Audit log (table registroEvento, append-only)."""

import ipaddress
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.db.enums import EventType
from app.db.models import AuditEvent


def client_ip(request: Request | None) -> str | None:
    """Client address as set by nginx (X-Real-IP); None if it is not a valid IP."""
    if request is None:
        return None
    candidate = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    try:
        return str(ipaddress.ip_address(candidate.strip()))
    except ValueError:
        return None


def record(
    db: Session,
    event_type: EventType,
    *,
    user_id: int | None,
    request: Request | None = None,
    detail: dict[str, Any] | None = None,
) -> AuditEvent:
    """Add an event to the current transaction (the caller commits)."""
    event = AuditEvent(
        user_id=user_id, event_type=event_type, ip=client_ip(request), detail=detail or {}
    )
    db.add(event)
    return event
