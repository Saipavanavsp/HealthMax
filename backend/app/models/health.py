"""Health measurements, CSV import batches and per-patient display thresholds."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Float, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, UTCDateTime, _now, str_enum
from app.monitoring.catalog import MetricType


class MeasurementSource(enum.StrEnum):
    """Where a value came from. Always shown to users next to the value."""

    DEVICE = "device"  # actual measurement from a device / device export
    MANUAL = "manual"  # entered by a person
    SIMULATED = "simulated"  # synthetic demonstration data - never real
    MODEL_ESTIMATE = "model_estimate"  # produced by a model, not measured


class Measurement(Base):
    __tablename__ = "measurements"
    __table_args__ = (
        # Re-importing the same file must not create duplicates.
        UniqueConstraint("patient_id", "metric_type", "measured_at", "source", name="uq_measurement_identity"),
        Index("ix_measurements_patient_metric_time", "patient_id", "metric_type", "measured_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    metric_type: Mapped[MetricType] = mapped_column(str_enum(MetricType, "metric_type"), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)  # canonical unit (see catalog)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    measured_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    source: Mapped[MeasurementSource] = mapped_column(str_enum(MeasurementSource, "measurement_source"), nullable=False)
    device_id: Mapped[str | None] = mapped_column(String(128))
    notes: Mapped[str | None] = mapped_column(String(500))
    recorded_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    import_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("measurement_imports.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)


class MeasurementImport(Base):
    __tablename__ = "measurement_imports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[MeasurementSource] = mapped_column(str_enum(MeasurementSource, "measurement_source"), nullable=False)
    rows_total: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_imported: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_duplicate: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False)
    # [{"row": 3, "error": "..."}] - capped at 200 entries; visible only to people with access to the patient
    errors: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)


class MetricThreshold(Base):
    """Per-patient display thresholds overriding the catalogue defaults."""

    __tablename__ = "metric_thresholds"

    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    metric_type: Mapped[MetricType] = mapped_column(str_enum(MetricType, "metric_type"), primary_key=True)
    low: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)
