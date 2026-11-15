from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.schemas.common import ORMModel


class AuditLogRead(ORMModel):
    id: uuid.UUID
    created_at: datetime
    actor_id: uuid.UUID | None
    action: str
    resource_type: str | None
    resource_id: str | None
    status: str
    ip_address: str | None
    request_id: str | None
    details: dict[str, Any] | None


class PlatformStats(ORMModel):
    users_by_role: dict[str, int]
    active_users: int
    active_sessions: int
    pending_professional_verifications: int
    audit_events_last_24h: int
