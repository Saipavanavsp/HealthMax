from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class CarePatient(BaseModel):
    patient_id: uuid.UUID
    full_name: str
    relationship: str | None  # caregiver | healthcare_professional (None: yourself)
    last_reading_at: datetime | None
    readings_24h: int
    out_of_range_24h: dict[str, int]  # metric label -> readings outside thresholds
    pending_fall_reviews: int
    last_anomaly_flagged_days: int | None
    last_anomaly_at: datetime | None
    unread_notifications: int
    latest_report_id: uuid.UUID | None
    latest_report_title: str | None
    latest_report_at: datetime | None
    includes_simulated: bool
    ai_consent: bool
    attention: list[str]
    priority: int  # 3 fall-like review, 2 out of range / unusual days, 1 no recent data, 0 nothing
    can_write: bool


class CareOverview(BaseModel):
    patients: list[CarePatient]
    generated_at: datetime
    notice: str
