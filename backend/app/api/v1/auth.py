"""Authentication endpoints.

The refresh token is delivered only as an ``HttpOnly`` cookie scoped to
``/api/v1/auth`` so browser JavaScript can never read it. The short-lived
access token is returned in the JSON body and kept in memory by the client.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, error_response
from app.core.rate_limit import rate_limit
from app.schemas.auth import LoginRequest, RegisterRequest, SessionRead, TokenResponse
from app.schemas.common import ErrorResponse, Message
from app.schemas.user import UserRead
from app.services import auth_service
from app.services.auth_service import IssuedTokens

router = APIRouter(prefix="/auth", tags=["auth"])

_errors: dict[int | str, dict[str, Any]] = {401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}}


def _cookie_path() -> str:
    return f"{get_settings().api_v1_prefix}/auth"


def _set_refresh_cookie(response: Response, tokens: IssuedTokens) -> None:
    s = get_settings()
    response.set_cookie(
        s.refresh_cookie_name,
        tokens.refresh_token,
        max_age=tokens.refresh_expires_in,
        httponly=True,
        secure=s.cookie_secure,
        samesite=s.cookie_samesite,
        path=_cookie_path(),
    )


def _clear_refresh_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(
        s.refresh_cookie_name, path=_cookie_path(), httponly=True, secure=s.cookie_secure, samesite=s.cookie_samesite
    )


def _token_response(tokens: IssuedTokens) -> TokenResponse:
    return TokenResponse(
        access_token=tokens.access_token, expires_in=tokens.expires_in, user=UserRead.model_validate(tokens.user)
    )


def _refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(get_settings().refresh_cookie_name)


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth:register"))],
    responses={409: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
def register(data: RegisterRequest, db: DbSession, ctx: Ctx) -> UserRead:
    """Create a patient, caregiver or healthcare-professional account."""
    return UserRead.model_validate(auth_service.register_user(db, data, ctx))


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("auth:login"))],
    responses={**_errors, 423: {"model": ErrorResponse}},
)
def login(data: LoginRequest, response: Response, db: DbSession, ctx: Ctx) -> TokenResponse:
    tokens = auth_service.login(db, data.email, data.password, ctx)
    _set_refresh_cookie(response, tokens)
    return _token_response(tokens)


@router.post(
    "/refresh", response_model=TokenResponse, dependencies=[Depends(rate_limit("auth:refresh", 60))], responses=_errors
)
def refresh(request: Request, response: Response, db: DbSession, ctx: Ctx) -> TokenResponse | JSONResponse:
    """Rotate the refresh-token cookie and return a new access token."""
    try:
        tokens = auth_service.refresh(db, _refresh_cookie(request), ctx)
    except AuthenticationError as exc:
        # Return (not raise) so the stale cookie is cleared on the error response.
        err = error_response(request, exc.status_code, exc.code, exc.message, headers=exc.headers)
        _clear_refresh_cookie(err)
        return err
    _set_refresh_cookie(response, tokens)
    return _token_response(tokens)


@router.post("/logout", response_model=Message)
def logout(request: Request, response: Response, db: DbSession, ctx: Ctx) -> Message:
    """End the current session. Works with the refresh cookie even if the access token expired."""
    auth_service.logout(db, _refresh_cookie(request), ctx)
    _clear_refresh_cookie(response)
    return Message(message="Signed out.")


@router.get("/sessions", response_model=list[SessionRead])
def list_sessions(request: Request, user: CurrentUser, db: DbSession) -> list[SessionRead]:
    current = request.state.session_id
    return [
        SessionRead(
            id=t.family_id,
            started_at=t.session_started_at,
            last_refreshed_at=t.created_at,
            expires_at=t.expires_at,
            ip_address=t.ip_address,
            user_agent=t.user_agent,
            current=t.family_id == current,
        )
        for t in auth_service.list_active_sessions(db, user.id)
    ]


@router.delete("/sessions/{session_id}", response_model=Message, responses={404: {"model": ErrorResponse}})
def revoke_session(session_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> Message:
    auth_service.revoke_session(db, user, session_id, ctx)
    return Message(message="Session revoked.")
