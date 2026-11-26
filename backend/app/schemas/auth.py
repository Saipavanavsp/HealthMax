from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.user import PASSWORD_MAX, UserRead, validate_password_strength


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str = Field(min_length=1, max_length=200)
    # Administrators cannot self-register; they are created with the CLI.
    role: Literal["patient", "caregiver", "healthcare_professional"] = "patient"

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return validate_password_strength(v)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name must not be blank")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class EmailRequest(BaseModel):
    """Ask for a verification or password-reset e-mail. The answer is the same whether or not the account exists."""

    email: EmailStr


class TokenConfirm(BaseModel):
    token: str = Field(min_length=1, max_length=128)


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=1, max_length=128)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return validate_password_strength(v)


class EmailChangeRequest(BaseModel):
    """Ask to move the account to a new address. A link is sent to the new address; nothing changes until it is
    opened. Requires the current password."""

    new_email: EmailStr
    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserRead


class SessionRead(BaseModel):
    id: uuid.UUID
    started_at: datetime
    last_refreshed_at: datetime
    expires_at: datetime
    ip_address: str | None
    user_agent: str | None
    current: bool
