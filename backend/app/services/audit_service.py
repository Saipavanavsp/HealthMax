"""Audit trail helpers. Callers own the transaction (``db.commit()``)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.services.context import RequestContext


def record(
    db: Session,
    action: str,
    *,
    ctx: RequestContext | None = None,
    actor_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | uuid.UUID | None = None,
    status: str = "success",
    details: dict[str, Any] | None = None,
) -> AuditLog:
    ctx = ctx or RequestContext()
    entry = AuditLog(
        action=action,
        actor_id=actor_id,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        status=status,
        ip_address=ctx.ip_address,
        user_agent=ctx.user_agent,
        request_id=ctx.request_id,
        details=details,
    )
    db.add(entry)
    return entry
