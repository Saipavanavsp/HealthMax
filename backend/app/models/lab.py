"""Values read from a patient's lab report (medical_report document) and the patient's review of them.

Nothing read from a report is compared with device readings until a person with write access to the patient has
confirmed (or corrected) it. The comparison itself is computed on demand from the confirmed values and the
patient's measurements, so it never goes stale and never changes a device reading.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, _now, str_enum


class ReviewStatus(enum.StrEnum):
    NEEDS_REVIEW = "needs_review"  # read from the report, not yet confirmed by a person
    CONFIRMED = "confirmed"  # confirmed or corrected by the patient (or a professional with write access)


class ReportReview(Base):
    """One per processed private medical report."""

    __tablename__ = "report_reviews"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[ReviewStatus] = mapped_column(str_enum(ReviewStatus, "report_review_status"), nullable=False)
    # Demo reports are compared only with simulated readings; real reports only with device readings.
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    collected_at_extracted: Mapped[datetime | None] = mapped_column(UTCDateTime())  # sample collection time read
    collected_at_text: Mapped[str | None] = mapped_column(String(120))  # the text it was read from
    collected_at: Mapped[datetime | None] = mapped_column(UTCDateTime())  # confirmed sample collection time
    extraction_note: Mapped[str | None] = mapped_column(String(300))  # why something was left blank
    confirmed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # Hash of the differences last notified, so the same differences are never notified twice.
    notified_signature: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)


class ReportLabValue(Base):
    """One test result on a report, as read and as confirmed. Values are kept in the unit printed on the report."""

    __tablename__ = "report_lab_values"
    __table_args__ = (UniqueConstraint("document_id", "test_key", name="uq_report_lab_values_doc_test"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("report_reviews.document_id", ondelete="CASCADE"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    test_key: Mapped[str] = mapped_column(String(40), nullable=False)  # see app.reports_compare.tests
    extracted_value: Mapped[float | None] = mapped_column(Float)
    extracted_unit: Mapped[str | None] = mapped_column(String(24))
    reference_range: Mapped[str | None] = mapped_column(String(80))  # exactly as printed; never filled in
    source_page: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))  # e.g. why the value was left blank
    value: Mapped[float | None] = mapped_column(Float)  # confirmed
    unit: Mapped[str | None] = mapped_column(String(24))  # confirmed
    measured_at: Mapped[datetime | None] = mapped_column(UTCDateTime())  # confirmed time if not the sample time
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)
