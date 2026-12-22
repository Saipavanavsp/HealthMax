"""Users, role-specific profiles and care relationships."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UTCDateTime, _now, str_enum


class Role(enum.StrEnum):
    PATIENT = "patient"
    CAREGIVER = "caregiver"
    PROFESSIONAL = "healthcare_professional"
    ADMIN = "admin"


class VerificationStatus(enum.StrEnum):
    UNVERIFIED = "unverified"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class RelationshipType(enum.StrEnum):
    CAREGIVER = "caregiver"
    PROFESSIONAL = "healthcare_professional"


class RelationshipStatus(enum.StrEnum):
    ACTIVE = "active"
    REVOKED = "revoked"


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[Role] = mapped_column(str_enum(Role, "user_role"), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    password_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # Set when the user proved control of the address (P7-10). Enforced at sign-in and on every authenticated request
    # when REQUIRE_EMAIL_VERIFICATION is on (required in staging and production).
    email_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    patient_profile: Mapped[PatientProfile | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )
    professional_profile: Mapped[ProfessionalProfile | None] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="selectin",
        foreign_keys="ProfessionalProfile.user_id",
    )

    def __repr__(self) -> str:
        return f"User(id={self.id!s}, role={self.role!s})"  # no PII in repr


class PatientProfile(Base):
    __tablename__ = "patient_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    sex_at_birth: Mapped[str | None] = mapped_column(String(32))
    height_cm: Mapped[float | None] = mapped_column(Float)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    consent_data_sharing: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_ai_processing: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_ai_memory: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)

    user: Mapped[User] = relationship(back_populates="patient_profile")


class ProfessionalProfile(Base):
    """Self-reported professional details. Never shown as verified unless an admin verified them."""

    __tablename__ = "professional_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    specialty: Mapped[str | None] = mapped_column(String(120))
    organization: Mapped[str | None] = mapped_column(String(200))
    license_number: Mapped[str | None] = mapped_column(String(64))
    verification_status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus, "verification_status"),
        default=VerificationStatus.UNVERIFIED,
        nullable=False,
    )
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    verified_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)

    user: Mapped[User] = relationship(back_populates="professional_profile", foreign_keys=[user_id])


class CareRelationship(Base):
    """Grants a caregiver or professional access to a patient's data. Created by the patient."""

    __tablename__ = "care_relationships"
    __table_args__ = (UniqueConstraint("patient_id", "member_id", name="uq_care_relationship_pair"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_type: Mapped[RelationshipType] = mapped_column(
        str_enum(RelationshipType, "relationship_type"), nullable=False
    )
    status: Mapped[RelationshipStatus] = mapped_column(
        str_enum(RelationshipStatus, "relationship_status"),
        default=RelationshipStatus.ACTIVE,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    patient: Mapped[User] = relationship(foreign_keys=[patient_id], lazy="joined")
    member: Mapped[User] = relationship(foreign_keys=[member_id], lazy="joined")
