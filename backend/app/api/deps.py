"""Shared FastAPI dependencies: DB session, current user, role guards."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, EmailNotVerifiedError, PermissionDeniedError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import Role, User
from app.services.auth_service import session_is_active
from app.services.context import RequestContext

_bearer = HTTPBearer(auto_error=False, description="Access token from /api/v1/auth/login")

DbSession = Annotated[Session, Depends(get_db)]


def get_request_context(request: Request) -> RequestContext:
    return RequestContext.from_request(request)


Ctx = Annotated[RequestContext, Depends(get_request_context)]


def get_current_user(
    request: Request,
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthenticationError("Not authenticated.")
    try:
        payload = decode_access_token(creds.credentials)
        user_id = uuid.UUID(payload["sub"])
        session_id = uuid.UUID(payload["sid"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise AuthenticationError("Invalid or expired access token.") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise AuthenticationError("Account is unavailable.")
    if not session_is_active(db, session_id):
        raise AuthenticationError("Session has ended. Please sign in again.")
    # P7-10: one rule for every authenticated endpoint (including sessions that began before the flag was enabled).
    if get_settings().require_email_verification and user.email_verified_at is None:
        raise EmailNotVerifiedError()

    request.state.user_id = str(user.id)
    request.state.session_id = session_id
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[[User], User]:
    allowed = set(roles)

    def checker(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise PermissionDeniedError()
        return user

    return checker


AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
PatientUser = Annotated[User, Depends(require_roles(Role.PATIENT))]
