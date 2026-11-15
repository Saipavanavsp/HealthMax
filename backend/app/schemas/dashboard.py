from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.schemas.user import CareRelationshipRead, UserRead


class SecurityEvent(BaseModel):
    action: str
    status: str
    created_at: datetime
    ip_address: str | None


class DashboardSummary(BaseModel):
    user: UserRead
    profile_completion: int  # 0-100, computed from the role's profile fields
    missing_profile_fields: list[str]
    active_sessions: int
    care_team: list[CareRelationshipRead]
    recent_security_events: list[SecurityEvent]
    generated_at: datetime
