"""Live events for the event stream (Server-Sent Events).

Events are small signals ("there is a new notification", "new readings for patient P", "workflow W moved to step
S"); clients then fetch the data through the normal, authorised REST endpoints. Events carry ids, kinds, counts
and statuses, never health values or document text.

Delivery: an event names its audience, either explicit ``users`` or a ``patient_id``. A patient event reaches only
subscribers who currently have read access to that patient (each subscription refreshes its set of accessible
patients every 30 s and closes when the access token it was opened with expires).

Transport: with ``REDIS_URL`` set, events go through Redis pub/sub, so every backend process receives them;
otherwise they are fanned out inside this process. Events are queued on the database session with
:func:`queue_event` and published only after a successful commit.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("app.realtime")
CHANNEL = "healthmax:events"
_QUEUE_SIZE = 200


@dataclass(eq=False)
class Subscriber:
    user_id: uuid.UUID
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=lambda: asyncio.Queue(_QUEUE_SIZE))
    patient_ids: set[str] = field(default_factory=set)
    dropped: int = 0
    # Bumped (under _lock) whenever the broker changes patient_ids; a database re-read started before a change is
    # discarded instead of overwriting it (see set_patients).
    access_version: int = 0

    def accepts(self, ev: dict[str, Any]) -> bool:
        if str(self.user_id) in ev.get("users", ()):
            return True
        pid = ev.get("patient_id")
        return pid is not None and "users" not in ev and str(pid) in self.patient_ids

    def offer(self, ev: dict[str, Any]) -> None:  # runs on the subscriber's loop
        try:
            self.queue.put_nowait(ev)
        except asyncio.QueueFull:
            self.dropped += 1


_lock = threading.Lock()
_subscribers: set[Subscriber] = set()
_redis_task: asyncio.Task[None] | None = None


def _apply_access_change(ev: dict[str, Any]) -> None:
    """A committed care-team grant or revocation updates the member's open subscriptions *before* any later event is
    filtered (caller holds ``_lock``). Without this, a reading saved right after a grant was filtered against the old
    patient set and silently dropped, because the stream re-reads access only after it has processed the
    ``care_team`` event (PR #1 CI, 2026-11-24). The event is server-generated after the commit; the stream still
    re-reads the authoritative set from the database on ``care_team`` and every 30 s."""
    access = ev.get("access")
    if ev.get("type") != "care_team" or not isinstance(access, dict):
        return
    member, patient = str(access.get("member")), str(access.get("patient"))
    for s in _subscribers:
        if str(s.user_id) == member:
            if access.get("granted") is True:
                s.patient_ids = {*s.patient_ids, patient}
            else:
                s.patient_ids = {p for p in s.patient_ids if p != patient}
            s.access_version += 1


def set_patients(sub: Subscriber, patients: set[str], read_at_version: int) -> bool:
    """Store a database read of the accessible patients, unless access changed while it was being read (then the
    caller reads again). Prevents a stale read from re-adding a patient whose access was just revoked."""
    with _lock:
        if sub.access_version != read_at_version:
            return False
        sub.patient_ids = patients
        return True


def _resync_all() -> None:
    """After the Redis listener reconnects: events published while it was away (a revocation among them) are lost,
    because pub/sub does not buffer. Fail closed: every subscription stops receiving patient events and is told to
    re-read its access from the database (the stream does this on ``care_team``)."""
    with _lock:
        subs = list(_subscribers)
        for s in subs:
            s.patient_ids = set()
            s.access_version += 1
    for s in subs:
        with contextlib.suppress(RuntimeError):
            s.loop.call_soon_threadsafe(s.offer, {"type": "care_team", "users": [str(s.user_id)], "resync": True})


def _fan_out(ev: dict[str, Any]) -> None:
    with _lock:
        _apply_access_change(ev)
        subs = [s for s in _subscribers if s.accepts(ev)]
    for s in subs:
        with contextlib.suppress(RuntimeError):  # loop closed
            s.loop.call_soon_threadsafe(s.offer, ev)


def publish(ev: dict[str, Any]) -> None:
    """Thread-safe. Never raises: live updates are best effort, the REST API stays the source of truth."""
    ev = {k: v for k, v in ev.items() if v is not None}
    if "users" in ev:
        ev["users"] = [str(u) for u in ev["users"]]
    if "patient_id" in ev:
        ev["patient_id"] = str(ev["patient_id"])
    url = get_settings().redis_url
    if url:
        try:
            import redis

            redis.Redis.from_url(url, socket_timeout=1).publish(CHANNEL, json.dumps(ev, default=str))
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("realtime.redis_publish_failed", error_type=type(exc).__name__)
    _fan_out(ev)


# ------------------------------------------------------------------ publish after commit


def queue_event(db: Session, ev: dict[str, Any]) -> None:
    db.info.setdefault("realtime_events", []).append(ev)


@sa_event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    for ev in session.info.pop("realtime_events", []):
        publish(ev)


@sa_event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop("realtime_events", None)


# ------------------------------------------------------------------ subscribing


async def _redis_listener(url: str) -> None:
    import redis.asyncio as aioredis

    reconnecting = False
    while True:
        client = aioredis.Redis.from_url(url)
        pubsub = client.pubsub()
        try:
            await pubsub.subscribe(CHANNEL)
            if reconnecting:
                _resync_all()
                log.info("realtime.redis_listener_resubscribed")
            async for msg in pubsub.listen():
                if msg.get("type") == "message":
                    with contextlib.suppress(ValueError, TypeError):
                        _fan_out(json.loads(msg["data"]))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - reconnect after a pause
            log.warning("realtime.redis_listener_error", error_type=type(exc).__name__)
        finally:  # close the connection on errors and on cancellation (shutdown), so none is left subscribed
            with contextlib.suppress(Exception):
                await pubsub.aclose()
            with contextlib.suppress(Exception):
                await client.aclose()
        reconnecting = True
        await asyncio.sleep(2)


def _ensure_listener() -> None:
    global _redis_task
    url = get_settings().redis_url
    if url and (_redis_task is None or _redis_task.done()):
        _redis_task = asyncio.get_running_loop().create_task(_redis_listener(url))


@contextlib.asynccontextmanager
async def subscribe(user_id: uuid.UUID) -> AsyncIterator[Subscriber]:
    sub = Subscriber(user_id=user_id, loop=asyncio.get_running_loop())
    _ensure_listener()
    with _lock:
        _subscribers.add(sub)
    try:
        yield sub
    finally:
        with _lock:
            _subscribers.discard(sub)


def subscriber_count(user_id: uuid.UUID | None = None) -> int:
    with _lock:
        return sum(1 for s in _subscribers if user_id is None or s.user_id == user_id)
