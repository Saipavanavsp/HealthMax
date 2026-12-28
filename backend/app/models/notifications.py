"""In-app notifications and per-user notification preferences.

Notifications are delivered in the app only (and pushed live over the event stream). No e-mail, SMS or push channel
exists, so nothing leaves the system. A notification about a patient is shown only while its recipient still has
access to that patient (re-checked whenever notifications are read).
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, UTCDateTime, _now, str_enum


class NotificationKind(enum.StrEnum):
    THRESHOLD = "threshold"  # readings outside the patient's thresholds (one per metric per day)
    FALL_LIKE_EVENT = "fall_like_event"  # a fall-like event waits for human review
    UNUSUAL_CHANGE = "unusual_change"  # an anomaly analysis flagged days
    APPROVAL_REQUESTED = "approval_requested"  # an agent action waits for your approval
    APPROVAL_DECIDED = "approval_decided"  # your request was approved, rejected or expired
    REPORT_SHARED = "report_shared"  # a report was shared with you
    DOCUMENT_PROCESSED = "document_processed"  # your document is ready or failed
    REPORT_COMPARISON = "report_comparison"  # a confirmed lab report differs from a nearby device reading
    SYSTEM = "system"


class NotificationSeverity(enum.StrEnum):
    INFO = "info"
    ATTENTION = "attention"  # worth looking at
    URGENT = "urgent"  # needs a person soon (e.g. a fall-like event); still not an emergency service


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    patient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[NotificationKind] = mapped_column(str_enum(NotificationKind, "notification_kind"), nullable=False)
    severity: Mapped[NotificationSeverity] = mapped_column(
        str_enum(NotificationSeverity, "notification_severity"), default=NotificationSeverity.INFO, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(300))  # an in-app path
    source_type: Mapped[str | None] = mapped_column(String(40))
    source_id: Mapped[str | None] = mapped_column(String(64))
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)  # counts, codes only
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class NotificationPreference(Base):
    """Which kinds a user wants. Missing row = defaults (everything on)."""

    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    disabled_kinds: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    live_updates: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)
