"""Domain exceptions mapped to consistent HTTP error responses."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: object = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Uniform error envelope: ``{"error": {code, message, request_id, details}}``."""
    body = {
        "error": {
            "code": code,
            "message": message,
            "request_id": getattr(request.state, "request_id", None),
            "details": details,
        }
    }
    return JSONResponse(body, status_code=status_code, headers=headers)


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, details: Any = None, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers = headers


class AuthenticationError(AppError):
    status_code = 401
    code = "unauthenticated"

    def __init__(self, message: str = "Authentication required", **kw: Any):
        kw.setdefault("headers", {"WWW-Authenticate": "Bearer"})
        super().__init__(message, **kw)


class InvalidPasswordError(AppError):
    """Wrong password for a re-authentication step while already signed in (not a 401)."""

    status_code = 400
    code = "invalid_password"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "forbidden"

    def __init__(self, message: str = "You do not have permission to perform this action", **kw: Any):
        super().__init__(message, **kw)


class EmailNotVerifiedError(AppError):
    """The account has not confirmed its e-mail address (REQUIRE_EMAIL_VERIFICATION, P7-10)."""

    status_code = 403
    code = "email_not_verified"

    def __init__(
        self, message: str = "Confirm your e-mail address to continue. Check your inbox for the link.", **kw: Any
    ):
        super().__init__(message, **kw)


class InvalidTokenError(AppError):
    """An e-mail link that is unknown, expired, already used or superseded. One message for every cause."""

    status_code = 400
    code = "invalid_or_expired_link"

    def __init__(self, message: str = "This link is invalid or has expired. Request a new one.", **kw: Any):
        super().__init__(message, **kw)


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class AccountLockedError(AppError):
    status_code = 423
    code = "account_locked"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"
