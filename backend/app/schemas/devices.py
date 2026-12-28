from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.monitoring.catalog import MetricType
from app.schemas.health import MeasurementCreate


class LinkedDeviceRead(BaseModel):
    id: uuid.UUID
    name: str
    key_prefix: str
    created_at: datetime
    last_sync_at: datetime | None
    last_sync_count: int | None
    revoked_at: datetime | None
    active: bool
    readings: int


class LinkDeviceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class LinkedDeviceCreated(BaseModel):
    device: LinkedDeviceRead
    key: str = Field(description="Shown once. Only its hash is stored; it cannot be shown again.")
    ingest_path: str = "/api/v1/devices/ingest"


class DeletedReadings(BaseModel):
    deleted: int


class DeviceIngest(BaseModel):
    """Readings sent by a linked device with its key (``X-Device-Key`` header). The account comes from the key."""

    model_config = ConfigDict(extra="ignore")  # a patient_id or device_id in the body is ignored, never used

    source: Literal["device", "simulated_device"] = "device"
    measurements: list[MeasurementCreate] = Field(min_length=1, max_length=1000)


class ImportMetricCount(BaseModel):
    metric_type: MetricType
    label: str
    count: int
    first: datetime | None
    last: datetime | None


class UnsupportedType(BaseModel):
    type: str
    count: int


class ImportPreview(BaseModel):
    file_type: Literal["csv", "zip", "xml"]
    total: int
    metrics: list[ImportMetricCount]
    unsupported: int
    unsupported_types: list[UnsupportedType]
    rejected: int
    errors: list[dict[str, object]]
    notes: list[str]
    will_skip_other_app: int = 0


class ImportResult(ImportPreview):
    import_id: uuid.UUID
    added: int
    skipped: int
    duplicates: int
    skipped_other_app: int
