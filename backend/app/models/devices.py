"""Linked devices: a per-device key that can only ADD readings to its owner's account.

Only the SHA-256 hash of the key is stored; the key itself is shown to the patient once. A key is not a login: it is
accepted by exactly one endpoint (``POST /api/v1/devices/ingest``) and cannot read, edit or delete anything.
Unlinking sets ``revoked_at`` and the key stops working on the next request.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, _now


class LinkedDevice(Base):
    __tablename__ = "linked_devices"
    __table_args__ = (UniqueConstraint("key_hash", name="uq_linked_devices_key_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False)  # first characters, to tell keys apart
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 hex of the key
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_sync_count: Mapped[int | None] = mapped_column(Integer)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    @property
    def reading_tag(self) -> str:
        """``device_id`` written on every reading this device sends (lets the patient delete them later)."""
        return f"linked:{self.id}"
