"""Stored ML outputs: activity predictions, fall-like events (with human review), anomaly runs."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, UTCDateTime, _now, str_enum


class InputSource(enum.StrEnum):
    """Where the motion signal analysed by a model came from."""

    DEVICE = "device"  # recorded by the person's device
    SIMULATED = "simulated"  # synthetic demonstration signal
    PUBLIC_DATASET = "public_dataset"  # demo recording from a public research dataset (not this patient)


class FallEventStatus(enum.StrEnum):
    PENDING_REVIEW = "pending_review"
    CONFIRMED = "confirmed"  # a person confirmed a fall happened
    FALSE_ALARM = "false_alarm"


class ActivityPrediction(Base):
    __tablename__ = "activity_predictions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[InputSource] = mapped_column(str_enum(InputSource, "input_source"), nullable=False)
    model_version: Mapped[str] = mapped_column(String(32), nullable=False)
    model_variant: Mapped[str] = mapped_column(String(32), nullable=False)
    dominant_activity: Mapped[str | None] = mapped_column(String(32))
    summary: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    windows: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False, index=True)


class FallEvent(Base):
    __tablename__ = "fall_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    rule_score: Mapped[float] = mapped_column(Float, nullable=False)
    model_probability: Mapped[float | None] = mapped_column(Float)
    model_version: Mapped[str | None] = mapped_column(String(32))
    sensitivity: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[InputSource] = mapped_column(str_enum(InputSource, "input_source"), nullable=False)
    explanation: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    status: Mapped[FallEventStatus] = mapped_column(
        str_enum(FallEventStatus, "fall_event_status"),
        default=FallEventStatus.PENDING_REVIEW,
        nullable=False,
        index=True,
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    review_note: Mapped[str | None] = mapped_column(String(500))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))


class FallDetectionSettings(Base):
    __tablename__ = "fall_detection_settings"

    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sensitivity: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)


class AnomalyRun(Base):
    __tablename__ = "anomaly_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False, index=True)
    analysis_start: Mapped[date | None] = mapped_column(Date)
    analysis_end: Mapped[date | None] = mapped_column(Date)
    baseline_start: Mapped[date | None] = mapped_column(Date)
    baseline_end: Mapped[date | None] = mapped_column(Date)
    baseline_days: Mapped[int] = mapped_column(Integer, nullable=False)
    flagged_days: Mapped[int] = mapped_column(Integer, nullable=False)
    includes_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ml_consent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)

    findings: Mapped[list[AnomalyFinding]] = relationship(
        back_populates="run", cascade="all, delete-orphan", lazy="selectin", order_by="AnomalyFinding.day"
    )


class AnomalyFinding(Base):
    """One flagged day within a run."""

    __tablename__ = "anomaly_findings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("anomaly_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    day: Mapped[date] = mapped_column(Date, nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    methods_flagged: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    robust_z_max: Mapped[float | None] = mapped_column(Float)
    deviations: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)

    run: Mapped[AnomalyRun] = relationship(back_populates="findings")
