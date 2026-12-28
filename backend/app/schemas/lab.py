"""Lab report review and lab report vs device comparison."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.lab import ReviewStatus


class LabValueRead(BaseModel):
    test_key: str
    label: str
    kind: Literal["compare", "lab_only"]
    extracted_value: float | None
    extracted_unit: str | None
    reference_range: str | None  # exactly as printed on the report; None = "Range not given in this report"
    source_page: int | None
    note: str | None
    value: float | None  # confirmed
    unit: str | None  # confirmed
    measured_at: datetime | None
    measured_local: str | None = None  # measured_at as "YYYY-MM-DDTHH:MM" in the patient's time zone
    accepted_units: list[str]
    description: str | None = None
    description_source: str | None = None
    description_checked_on: str | None = None


class ComparisonRead(BaseModel):
    test_key: str
    label: str
    unit: str  # canonical unit both values are shown in
    status: Literal["matched", "no_match", "no_time"]
    message: str | None  # e.g. "No device reading found near this time"
    report_value: float
    measured_at: datetime | None
    device_value: float | None
    device_measured_at: datetime | None
    device_source: str | None
    difference: float | None  # device - report, canonical unit
    percent: float | None  # abs(device - report) / report * 100
    at_or_above_setting: bool
    summary: str | None


class ReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: ReviewStatus
    is_demo: bool
    collected_at_extracted: datetime | None
    collected_at_text: str | None
    collected_at: datetime | None
    extraction_note: str | None
    confirmed_at: datetime | None


class LabReviewResponse(BaseModel):
    document_id: uuid.UUID
    available: bool  # False: nothing was read (not processed yet, consent off, or processed before this feature)
    processing: bool
    can_confirm: bool
    review: ReviewRead | None = None
    values: list[LabValueRead] = []
    comparisons: list[ComparisonRead] = []
    settings: dict[str, Any]
    timezone: str  # the patient's time zone; times without an offset are read in it
    collected_local: str | None = None  # confirmed (or else read) collection time, "YYYY-MM-DDTHH:MM" in timezone
    primary_label: str = "Lab report (primary)"
    disclaimer: str = "The lab report is used as the primary value. Ask your doctor if you are unsure."


class LabValueConfirm(BaseModel):
    test_key: str = Field(max_length=40)
    value: float | None = Field(default=None, ge=0, le=100_000)  # None = not on this report
    unit: str | None = Field(default=None, max_length=24)
    measured_at: datetime | None = None  # only when this value was measured at a different time than the sample


class LabReviewConfirm(BaseModel):
    collected_at: datetime | None = None  # sample collection time (ISO 8601; without offset = patient's time zone)
    is_demo: bool = False
    values: list[LabValueConfirm] = Field(default_factory=list, max_length=50)
