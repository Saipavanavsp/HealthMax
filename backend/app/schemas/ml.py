from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.ml import FallEventStatus, InputSource
from app.schemas.common import ORMModel

Vec3 = tuple[float, float, float]


def _check_time(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("recorded_at must include a UTC offset")
    v = v.astimezone(UTC)
    if v > datetime.now(UTC) + timedelta(minutes=5):
        raise ValueError("recorded_at is in the future")
    return v


class SignalInput(BaseModel):
    recorded_at: datetime = Field(description="Time of the first sample")
    sample_rate_hz: float = Field(ge=10, le=500)
    acc_unit: Literal["g", "m/s2"] = "g"
    acc: list[Vec3] = Field(min_length=1, description="Accelerometer samples [x, y, z], including gravity")
    source: Literal["device", "simulated", "public_dataset"] = "device"

    @field_validator("recorded_at")
    @classmethod
    def _t(cls, v: datetime) -> datetime:
        return _check_time(v)

    @property
    def duration_s(self) -> float:
        return round(len(self.acc) / self.sample_rate_hz, 2)


class ActivityPredictRequest(SignalInput):
    gyro: list[Vec3] = Field(min_length=1, description="Gyroscope samples [x, y, z] in rad/s")
    model: Literal["primary", "feature_model", "cnn", "cnn_lstm"] = "primary"
    store: bool = True

    @model_validator(mode="after")
    def _same_length(self) -> ActivityPredictRequest:
        if len(self.gyro) != len(self.acc):
            raise ValueError("acc and gyro must have the same number of samples")
        return self


class FallPredictRequest(SignalInput):
    gyro: list[Vec3] | None = None
    record: bool = Field(default=True, description="Store fall-like candidates as events for review (agents: false)")

    @model_validator(mode="after")
    def _same_length(self) -> FallPredictRequest:
        if self.gyro is not None and len(self.gyro) != len(self.acc):
            raise ValueError("acc and gyro must have the same number of samples")
        return self


class ModelInfo(BaseModel):
    name: str
    version: str | None
    variant: str | None = None
    trained_on: str | None = None
    synthetic_training_data: bool = False
    test_metrics: dict[str, Any] | None = None


class WindowPredictionRead(BaseModel):
    index: int
    start_s: float  # offset from recorded_at
    end_s: float
    start_time: datetime  # absolute prediction timestamps
    end_time: datetime
    label: str
    confidence: float
    probabilities: dict[str, float]


class ActivityPredictResponse(BaseModel):
    prediction_id: uuid.UUID | None
    model: ModelInfo
    source: InputSource
    duration_s: float
    windows: list[WindowPredictionRead]
    summary: dict[str, Any]
    notice: str


class ActivityPredictionRead(ORMModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    recorded_at: datetime
    duration_s: float
    source: InputSource
    model_version: str
    model_variant: str
    dominant_activity: str | None
    summary: dict[str, Any]
    created_at: datetime


class DemoRecordingInfo(BaseModel):
    id: str
    title: str
    description: str | None = None
    source: str
    synthetic: bool
    sample_rate_hz: float
    duration_s: float
    expected_fall_like: bool | None = None
    segments: list[dict[str, Any]] | None = None


class DemoRecording(DemoRecordingInfo):
    acc_unit: str
    acc: list[list[float]]
    gyro: list[list[float]] | None


class FallCandidateRead(BaseModel):
    peak_time_s: float
    occurred_at: datetime
    fall_like: bool
    confidence: float
    rule_score: float
    rule_fall_like: bool
    model_probability: float | None
    criteria: list[dict[str, Any]]
    phases: dict[str, Any]
    event_id: uuid.UUID | None
    # pending_review = stored and waiting for a person; not_recorded = below threshold or recording turned off
    verification_status: Literal["pending_review", "not_recorded"]


class FallPredictResponse(BaseModel):
    model: ModelInfo
    method: Literal["rules", "rules+classifier"]
    sensitivity: float
    detection_enabled: bool
    candidates: list[FallCandidateRead]
    events_created: int
    notice: str


class FallEventRead(ORMModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    occurred_at: datetime
    detected_at: datetime
    confidence: float
    rule_score: float
    model_probability: float | None
    model_version: str | None
    sensitivity: float
    source: InputSource
    explanation: dict[str, Any]
    status: FallEventStatus
    reviewed_by_id: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None


class FallReviewRequest(BaseModel):
    status: Literal["confirmed", "false_alarm"]
    note: str | None = Field(default=None, max_length=500)


class FallSettingsRead(BaseModel):
    enabled: bool
    sensitivity: float
    is_default: bool


class FallSettingsUpdate(BaseModel):
    enabled: bool
    sensitivity: float = Field(ge=0.05, le=0.95)


class AnomalyRequest(BaseModel):
    analysis_days: int = Field(default=14, ge=3, le=30)
    baseline_days: int = Field(default=42, ge=14, le=120)
    methods: list[Literal["robust_z", "isolation_forest", "autoencoder"]] | None = None
    # Today is incomplete (e.g. steps so far), which would look "unusual"; excluded unless asked for.
    include_today: bool = False


class DeviationRead(BaseModel):
    feature: str
    label: str
    unit: str
    value: float
    baseline_median: float
    baseline_low: float
    baseline_high: float
    z: float
    direction: Literal["higher", "lower"]
    text: str


class AnomalyDayRead(BaseModel):
    date: date
    flagged: bool
    methods_flagged: list[str]
    robust_z_max: float | None
    if_score: float | None
    ae_error: float | None
    confidence: str
    severity: str
    deviations: list[DeviationRead]
    missing_features: list[str]


class AnomalyRunRead(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    created_at: datetime
    analysis_start: date | None
    analysis_end: date | None
    baseline_start: date | None
    baseline_end: date | None
    baseline_days: int
    flagged_days: int
    includes_simulated: bool
    ml_consent: bool
    methods_run: list[str]
    methods_skipped: dict[str, str]
    features_used: list[str]
    features_skipped: dict[str, str]
    thresholds: dict[str, float]
    days: list[AnomalyDayRead]
    notice: str


class AnomalyRunSummary(ORMModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    created_at: datetime
    analysis_start: date | None
    analysis_end: date | None
    flagged_days: int
    includes_simulated: bool
