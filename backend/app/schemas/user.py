from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal
from zoneinfo import available_timezones

from pydantic import EmailStr, Field, field_validator

from app.models.user import RelationshipStatus, RelationshipType, Role, VerificationStatus
from app.schemas.common import ORMModel

PASSWORD_MIN = 12
PASSWORD_MAX = 128


def validate_password_strength(value: str) -> str:
    if len(value) < PASSWORD_MIN or len(value) > PASSWORD_MAX:
        raise ValueError(f"Password must be between {PASSWORD_MIN} and {PASSWORD_MAX} characters")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("Password must contain at least one letter and one number")
    if value.strip() != value:
        raise ValueError("Password must not start or end with whitespace")
    return value


class PatientProfileRead(ORMModel):
    date_of_birth: date | None
    sex_at_birth: str | None
    height_cm: float | None
    timezone: str
    consent_data_sharing: bool
    consent_ai_processing: bool
    consent_ai_memory: bool


class ProfessionalProfileRead(ORMModel):
    specialty: str | None
    organization: str | None
    license_number: str | None
    verification_status: VerificationStatus
    verified_at: datetime | None


class UserRead(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    is_active: bool
    email_verified: bool = False
    created_at: datetime
    last_login_at: datetime | None
    patient_profile: PatientProfileRead | None = None
    professional_profile: ProfessionalProfileRead | None = None


class UserBrief(ORMModel):
    id: uuid.UUID
    full_name: str
    email: str
    role: Role


class PatientProfileUpdate(ORMModel):
    date_of_birth: date | None = None
    sex_at_birth: Literal["female", "male", "intersex", "prefer_not_to_say"] | None = None
    height_cm: float | None = Field(default=None, ge=30, le=272)
    timezone: str | None = None
    consent_data_sharing: bool | None = None
    consent_ai_processing: bool | None = None
    consent_ai_memory: bool | None = None

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date | None) -> date | None:
        if v is not None and (v > date.today() or v.year < 1900):
            raise ValueError("Date of birth must be between 1900 and today")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and v not in available_timezones():
            raise ValueError("Unknown IANA timezone")
        return v


class ProfessionalProfileUpdate(ORMModel):
    specialty: str | None = Field(default=None, max_length=120)
    organization: str | None = Field(default=None, max_length=200)
    license_number: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9\-/ ]*$")


class UserUpdate(ORMModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    patient_profile: PatientProfileUpdate | None = None
    professional_profile: ProfessionalProfileUpdate | None = None

    @field_validator("full_name")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("Name must not be blank")
        return v


class PasswordChange(ORMModel):
    current_password: str = Field(max_length=PASSWORD_MAX)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _strength(cls, v: str) -> str:
        return validate_password_strength(v)


class AccountDeleteRequest(ORMModel):
    password: str = Field(max_length=PASSWORD_MAX)
    confirm: Literal["DELETE"]


class CareTeamInvite(ORMModel):
    email: EmailStr
    relationship_type: RelationshipType


class CareRelationshipRead(ORMModel):
    id: uuid.UUID
    patient: UserBrief
    member: UserBrief
    relationship_type: RelationshipType
    status: RelationshipStatus
    created_at: datetime
    revoked_at: datetime | None


class AdminUserUpdate(ORMModel):
    is_active: bool | None = None
    verification_status: VerificationStatus | None = None
