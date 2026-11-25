"""Live event stream (Server-Sent Events): notifications, new readings, workflow progress.

``GET /api/v1/stream`` with the usual ``Authorization: Bearer`` header (browsers use ``fetch``, not
``EventSource``, so the token is never put in a URL). Events are signals with ids and statuses; clients fetch the
data through the REST API. Every 30 s the stream re-checks the session and the user's accessible patients; it
closes when the access token expires (the client reconnects with a fresh one) or when the session ends.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import _bearer
from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, EmailNotVerifiedError, RateLimitedError
from app.core.security import decode_access_token
from app.db.session import get_sessionmaker
from app.models.user import Role, User
from app.realtime import broker
from app.services.access_control import accessible_patient_ids
from app.services.auth_service import session_is_active

router = APIRouter(tags=["stream"])
HEARTBEAT_S = 15.0
RECHECK_S = 30.0
MAX_STREAMS_PER_USER = 5


def _state(user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[bool, set[str]]:
    with get_sessionmaker()() as db:
        user = db.get(User, user_id)
        if (
            user is None
            or not user.is_active
            or user.deleted_at is not None
            or not session_is_active(db, session_id)
            or _unverified(user)
        ):
            return False, set()
        if user.role is Role.ADMIN:
            return True, set()  # administrators get their own events only, never patient events
        return True, {str(p) for p in accessible_patient_ids(db, user)}


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _authenticate(token: str) -> tuple[uuid.UUID, uuid.UUID, float]:
    """Validate the bearer token with a short-lived database session that is closed before streaming starts.

    The stream must not use the request-scoped ``get_db`` dependency: FastAPI closes yield dependencies only after
    the response ends, so every open stream held a pooled connection for up to an hour and ~15 open tabs exhausted
    the pool, stalling the whole API (Phase 7 finding P7-18)."""
    try:
        payload = decode_access_token(token)
        user_id, session_id = uuid.UUID(payload["sub"]), uuid.UUID(payload["sid"])
        expires_at = float(payload["exp"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise AuthenticationError("Invalid or expired access token.") from exc
    with get_sessionmaker()() as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active or user.deleted_at is not None:
            raise AuthenticationError("Account is unavailable.")
        if not session_is_active(db, session_id):
            raise AuthenticationError("Session has ended. Please sign in again.")
        if _unverified(user):
            raise EmailNotVerifiedError()
    return user_id, session_id, expires_at


def _unverified(user: User) -> bool:
    """P7-10: the same rule as app.api.deps.get_current_user."""
    return get_settings().require_email_verification and user.email_verified_at is None


@router.get("/stream", response_class=StreamingResponse)
async def stream(
    request: Request,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    max_seconds: Annotated[float | None, Query(gt=0, le=3600, description="Close after this long (tests)")] = None,
) -> StreamingResponse:
    """Server-Sent Events. Event types: ``ready``, ``notification``, ``notification_read``, ``measurements``,
    ``agent_step``, ``agent_run``, ``care_team`` (access changed), ``bye`` (reconnect). Holds no database
    connection while open."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthenticationError("Not authenticated.")
    user_id, session_id, expires_at = await run_in_threadpool(_authenticate, creds.credentials)
    if broker.subscriber_count(user_id) >= MAX_STREAMS_PER_USER:
        raise RateLimitedError("Too many open live connections. Close another tab and try again.")
    deadline = min(expires_at, time.time() + (max_seconds or 3600))

    async def refresh(sub: broker.Subscriber) -> bool:
        """Re-read the accessible patients. If a grant or revocation was applied by the broker during the read, the
        read may predate it: read again rather than overwrite (a stale read could re-add a revoked patient)."""
        while True:
            version = sub.access_version
            ok, patients = await run_in_threadpool(_state, user_id, session_id)
            if not ok:
                return False
            if broker.set_patients(sub, patients, version):
                return True

    async def events() -> AsyncIterator[str]:
        # Subscribe before reading access, so no grant or revocation can fall between the two; until the read is
        # stored the subscription has no patients (fail closed).
        async with broker.subscribe(user_id) as sub:
            if not await refresh(sub):
                yield _sse("bye", {"reason": "session_ended"})
                return
            n = len(sub.patient_ids)
            yield _sse("ready", {"patients": n, "reconnect_after_s": round(deadline - time.time())})
            last_check = last_beat = time.monotonic()
            while time.time() < deadline:
                if await request.is_disconnected():
                    return
                try:
                    ev = await asyncio.wait_for(sub.queue.get(), timeout=1.0)
                except TimeoutError:
                    ev = None
                if ev is not None:
                    kind = str(ev.get("type", "message"))
                    if kind == "care_team":  # access granted or revoked: re-read the accessible patients now
                        ok = await refresh(sub)
                        last_check = time.monotonic()
                        if not ok:
                            yield _sse("bye", {"reason": "session_ended"})
                            return
                    # "access" is broker routing data (care-team changes), never sent to the browser.
                    yield _sse(kind, {k: v for k, v in ev.items() if k not in ("type", "users", "access")})
                now = time.monotonic()
                if now - last_check > RECHECK_S:
                    last_check = now
                    if not await refresh(sub):
                        yield _sse("bye", {"reason": "session_ended"})
                        return
                if now - last_beat > HEARTBEAT_S:
                    last_beat = now
                    yield ": keep-alive\n\n"
            yield _sse("bye", {"reason": "token_expiring"})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
