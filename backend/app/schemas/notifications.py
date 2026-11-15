from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.notifications import NotificationKind, NotificationSeverity
from app.schemas.common import ORMModel


class NotificationRead(ORMModel):
    id: uuid.UUID
    patient_id: uuid.UUID | None
    kind: NotificationKind
    severity: NotificationSeverity
    title: str
    body: str | None
    link: str | None
    data: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    read_at: datetime | None


class NotificationPage(BaseModel):
    items: list[NotificationRead]
    total: int
    unread: int
    page: int
    page_size: int


class UnreadCount(BaseModel):
    unread: int


class NotificationPreferences(BaseModel):
    disabled_kinds: list[NotificationKind] = Field(default_factory=list)
    live_updates: bool = True
    available_kinds: list[NotificationKind] = Field(default_factory=lambda: list(NotificationKind))
    channels: list[str] = Field(
        default_factory=lambda: ["in_app"],
        description="Only in-app delivery exists; nothing is sent by e-mail, SMS or push.",
    )


class NotificationPreferencesUpdate(BaseModel):
    disabled_kinds: list[NotificationKind] = Field(default_factory=list, max_length=20)
    live_updates: bool = True
