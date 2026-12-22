"""Authentication endpoints.

The refresh token is delivered only as an ``HttpOnly`` cookie scoped to
``/api/v1/auth`` so browser JavaScript can never read it. The short-lived
access token is returned in the JSON body and kept in memory by the client.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core import mailer
from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, error_response
from app.core.rate_limit import allow_quietly, rate_limit
from app.schemas.auth import (
    EmailChangeRequest,
    EmailRequest,
    LoginRequest,
    PasswordResetConfirm,
    RegisterRequest,
    SessionRead,
    TokenConfirm,
    TokenResponse,
)
from app.schemas.common import ErrorResponse, Message
from app.schemas.user import UserRead
from app.services import account_service, auth_service
from app.services.auth_service import IssuedTokens

router = APIRouter(prefix="/auth", tags=["auth"])

_errors: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},  # email_not_verified (REQUIRE_EMAIL_VERIFICATION)
    429: {"model": ErrorResponse},
}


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
def register(data: RegisterRequest, background: BackgroundTasks, db: DbSession, ctx: Ctx) -> UserRead:
    """Create a patient, caregiver or healthcare-professional account. When e-mail is configured, a confirmation
    link is sent; with REQUIRE_EMAIL_VERIFICATION the account cannot sign in until it is confirmed."""
    user = auth_service.register_user(db, data, ctx)
    if get_settings().mail_backend != "none":
        mail = account_service.issue_verification(db, user)
        db.commit()
        background.add_task(mailer.send_quietly, mail, "verify_email")
    return UserRead.model_validate(user)


EMAILS_PER_ADDRESS = 3  # per purpose, per RATE_LIMIT_EMAIL_WINDOW_SECONDS
_ACCEPTED = (
    "If an account can use this address, we have sent it a link. Check your inbox (and spam folder); "
    "the link expires and works once."
)


def _email_request(purpose: str, data: EmailRequest, background: BackgroundTasks, db: DbSession, ctx: Ctx) -> Message:
    """Identical answer (and timing independent of the mail provider) for every address."""
    s = get_settings()
    addr = account_service.email_hash(str(data.email))
    # Per target address as well, so one inbox cannot be flooded from many IPs. Over the limit the request is
    # dropped silently: the answer stays identical, and the count is per address whether or not an account exists.
    if allow_quietly(f"email:{purpose}:{addr}", EMAILS_PER_ADDRESS, s.rate_limit_email_window_seconds):
        if purpose == "verify_email":
            mail = account_service.request_email_verification(db, str(data.email), ctx)
        else:
            mail = account_service.request_password_reset(db, str(data.email), ctx)
        if mail is not None:
            background.add_task(mailer.send_quietly, mail, purpose)
    return Message(message=_ACCEPTED)


def _email_limit(request: Request) -> None:
    """Per client IP (429 with Retry-After). Read at request time so the limit follows the settings."""
    s = get_settings()
    rate_limit("auth:email", s.rate_limit_email_requests, s.rate_limit_email_window_seconds)(request)


@router.post(
    "/verify-email/request",
    response_model=Message,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(_email_limit)],
    responses={429: {"model": ErrorResponse}},
)
def request_email_verification(data: EmailRequest, background: BackgroundTasks, db: DbSession, ctx: Ctx) -> Message:
    """Send a new confirmation link. Same answer whether or not the address has an unconfirmed account."""
    return _email_request("verify_email", data, background, db, ctx)


@router.post(
    "/verify-email/confirm",
    response_model=Message,
    dependencies=[Depends(rate_limit("auth:token"))],
    responses={400: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
def confirm_email(data: TokenConfirm, db: DbSession, ctx: Ctx) -> Message:
    account_service.confirm_email(db, data.token, ctx)
    return Message(message="E-mail address confirmed. You can sign in.")


@router.post(
    "/password-reset/request",
    response_model=Message,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(_email_limit)],
    responses={429: {"model": ErrorResponse}},
)
def request_password_reset(data: EmailRequest, background: BackgroundTasks, db: DbSession, ctx: Ctx) -> Message:
    """Send a password-reset link. Same answer whether or not an account exists."""
    return _email_request("reset_password", data, background, db, ctx)


@router.post(
    "/password-reset/confirm",
    response_model=Message,
    dependencies=[Depends(rate_limit("auth:token"))],
    responses={400: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
def confirm_password_reset(data: PasswordResetConfirm, db: DbSession, ctx: Ctx) -> Message:
    """Set a new password with a reset link. Signs out every session of the account."""
    account_service.reset_password(db, data.token, data.new_password, ctx)
    return Message(message="Password changed. Every device was signed out; sign in with the new password.")


EMAIL_CHANGE_ACCEPTED = (
    "If the new address can be used, we have sent a confirmation link to it. Your address changes only when you "
    "open that link; it expires and works once."
)


@router.post(
    "/email-change/request",
    response_model=Message,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(_email_limit)],
    responses={400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
def request_email_change(
    data: EmailChangeRequest, background: BackgroundTasks, user: CurrentUser, db: DbSession, ctx: Ctx
) -> Message:
    """Send a confirmation link to a new address (signed in, current password required). Same answer whether or
    not another account already uses the new address."""
    s = get_settings()
    # Per account and per target address as well; over the limit the request is dropped with the same answer.
    if allow_quietly(
        f"email:change_email:{user.id}", EMAILS_PER_ADDRESS, s.rate_limit_email_window_seconds
    ) and allow_quietly(
        f"email:change_email:{account_service.email_hash(str(data.new_email))}",
        EMAILS_PER_ADDRESS,
        s.rate_limit_email_window_seconds,
    ):
        mail = account_service.request_email_change(db, user, str(data.new_email), data.current_password, ctx)
        if mail is not None:
            background.add_task(mailer.send_quietly, mail, "change_email")
    return Message(message=EMAIL_CHANGE_ACCEPTED)


@router.post(
    "/email-change/confirm",
    response_model=Message,
    dependencies=[Depends(rate_limit("auth:token"))],
    responses={400: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
def confirm_email_change(data: TokenConfirm, background: BackgroundTasks, db: DbSession, ctx: Ctx) -> Message:
    """Apply an e-mail change with the link sent to the new address. Signs out every session of the account and
    notifies the previous address."""
    notice = account_service.confirm_email_change(db, data.token, ctx)
    background.add_task(mailer.send_quietly, notice, "email_changed_notice")
    return Message(message="E-mail address changed. Every device was signed out; sign in with the new address.")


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
