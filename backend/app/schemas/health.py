from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.health import MeasurementSource
from app.monitoring.catalog import Aggregation, Category, MetricType
from app.schemas.common import ORMModel

SOURCE_LABELS: dict[MeasurementSource, str] = {
    MeasurementSource.DEVICE: "Measured by device",
    MeasurementSource.MANUAL: "Entered by a person",
    MeasurementSource.SIMULATED: "Simulated demonstration data",
    MeasurementSource.MODEL_ESTIMATE: "Model estimate (not measured)",
}

# Sources a client may write directly. Simulated data comes only from the
# simulator endpoint; model estimates only from ML services.
WritableSource = Literal["manual", "device"]


class MetricInfo(BaseModel):
    type: MetricType
    label: str
    unit: str
    category: Category
    aggregation: Aggregation
    plausible_min: float
    plausible_max: float
    default_low: float | None
    default_high: float | None
    decimals: int
    accepted_units: list[str]


class MeasurementCreate(BaseModel):
    metric_type: MetricType
    value: float
    unit: str | None = Field(default=None, max_length=16)
    measured_at: datetime
    source: WritableSource = "manual"
    device_id: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("measured_at")
    @classmethod
    def _ts(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("measured_at must include a UTC offset (e.g. 2026-01-15T08:00:00Z)")
        v = v.astimezone(UTC).replace(microsecond=0)
        if v > datetime.now(UTC) + timedelta(minutes=5):
            raise ValueError("measured_at is in the future")
        if v.year < 1900:
            raise ValueError("measured_at is before 1900")
        return v


class MeasurementBatchCreate(BaseModel):
    """Device / IoT ingestion: up to 1000 readings in one request."""

    device_id: str = Field(min_length=1, max_length=128)
    source: Literal["device", "simulated_device"] = "device"
    measurements: list[MeasurementCreate] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _apply_device(self) -> MeasurementBatchCreate:
        for m in self.measurements:
            m.device_id = self.device_id
        return self


class MeasurementRead(ORMModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    metric_type: MetricType
    value: float
    unit: str
    measured_at: datetime
    source: MeasurementSource
    source_label: str = ""
    device_id: str | None
    notes: str | None
    recorded_by_id: uuid.UUID | None
    import_id: uuid.UUID | None
    created_at: datetime

    @model_validator(mode="after")
    def _label(self) -> MeasurementRead:
        self.source_label = SOURCE_LABELS[self.source]
        return self


class BatchResult(BaseModel):
    created: int
    duplicates: int
    rejected: int
    errors: list[dict[str, object]]


class ImportRead(ORMModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    filename: str
    source: MeasurementSource
    rows_total: int
    rows_imported: int
    rows_duplicate: int
    rows_rejected: int
    errors: list[dict[str, object]] | None
    created_at: datetime


class ThresholdRead(BaseModel):
    metric_type: MetricType
    low: float | None
    high: float | None
    is_default: bool


class ThresholdUpdate(BaseModel):
    metric_type: MetricType
    low: float | None = None
    high: float | None = None

    @model_validator(mode="after")
    def _order(self) -> ThresholdUpdate:
        if self.low is not None and self.high is not None and self.low >= self.high:
            raise ValueError("low must be less than high")
        return self


class DailyPointRead(BaseModel):
    date: date
    count: int
    value: float | None
    min: float | None
    max: float | None


class TrendSummary(BaseModel):
    count: int
    days_with_data: int
    mean: float | None
    min: float | None
    max: float | None
    stdev: float | None


class LatestReading(BaseModel):
    value: float
    measured_at: datetime
    source: MeasurementSource
    source_label: str


class TrendResponse(BaseModel):
    patient_id: uuid.UUID
    metric: MetricInfo
    timezone: str
    period_start: date
    period_end: date
    daily: list[DailyPointRead]
    summary: TrendSummary
    previous_period_mean: float | None
    change_percent: float | None
    latest: LatestReading | None
    thresholds: ThresholdRead
    readings_below_low: int
    readings_above_high: int
    source_counts: dict[str, int]
    includes_simulated: bool
    notice: str
    generated_at: datetime


class OverviewItem(BaseModel):
    metric: MetricInfo
    latest: LatestReading | None
    seven_day_mean: float | None
    sparkline: list[float | None]  # last 7 local days (daily aggregate)
    out_of_range_latest: bool


class OverviewResponse(BaseModel):
    patient_id: uuid.UUID
    timezone: str
    items: list[OverviewItem]
    includes_simulated: bool
    generated_at: datetime


class SimulateRequest(BaseModel):
    days: int = Field(default=30, ge=1, le=180)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)


class SimulateResult(BaseModel):
    created: int
    replaced: int
    period_start: date
    period_end: date
    injected_episode_start: date | None
    injected_episode_end: date | None
    notice: str
