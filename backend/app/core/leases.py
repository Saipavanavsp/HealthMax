"""Work leases: exactly-one execution of background work across API replicas (P7-19 / P7-23).

Agent workflows and document jobs run in a worker pool inside an API process. With several replicas sharing one
database, two problems appear: two replicas can pick up the same interrupted item at startup, and work owned by a
replica that died is only recovered when *that* replica restarts. Leases solve both:

* **Claim** - before running an item, a worker sets ``lease_owner``/``lease_expires_at`` with one conditional UPDATE
  that succeeds only if no live lease exists. Exactly one replica wins; the others skip the item.
* **Heartbeat** - a daemon thread renews this process's leases every third of the lease period, so long LLM calls
  or large PDFs keep their lease without per-step bookkeeping.
* **Release** - when the item finishes (or pauses for an approver) the lease is cleared.
* **Takeover** - a periodic sweep in every replica re-queues items whose lease expired (owner crashed or was
  partitioned). Takeover never skips safety: workflows resume from their checkpoint, side effects are idempotent,
  nothing is approved or released by recovery.

The lease is an efficiency and duplication guard; correctness on the rare double-run (e.g. a replica paused for longer
than the lease, then resumed) still rests on the existing idempotent steps and terminal-status checks.
"""

from __future__ import annotations

import os
import secrets
import socket
import threading
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, update

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import utcnow
from app.db.session import get_sessionmaker

log = get_logger(__name__)

WORKER_ID = f"{socket.gethostname()[:48]}:{os.getpid()}:{secrets.token_hex(4)}"

_owned: dict[Any, set[uuid.UUID]] = {}
_lock = threading.Lock()
_heartbeat: threading.Thread | None = None
_stop = threading.Event()


def lease_seconds() -> int:
    return get_settings().work_lease_seconds


def available(model: Any) -> Any:
    """SQL condition: nobody holds a live lease on the row."""
    return or_(model.lease_expires_at.is_(None), model.lease_expires_at < utcnow())


def claim(model: Any, item_id: uuid.UUID, owner: str | None = None) -> bool:
    """Take the lease on one row. True for exactly one caller while the lease is live."""
    now = utcnow()
    with get_sessionmaker()() as db:
        result = db.execute(
            update(model)
            .where(model.id == item_id, or_(model.lease_expires_at.is_(None), model.lease_expires_at < now))
            .values(lease_owner=owner or WORKER_ID, lease_expires_at=now + timedelta(seconds=lease_seconds()))
            .execution_options(synchronize_session=False)
        )
        db.commit()
    won = int(result.rowcount or 0) == 1  # type: ignore[attr-defined]
    if won and owner is None:
        with _lock:
            _owned.setdefault(model, set()).add(item_id)
        _ensure_heartbeat()
    return won


def release(model: Any, item_id: uuid.UUID, owner: str | None = None) -> None:
    with _lock:
        _owned.get(model, set()).discard(item_id)
    with get_sessionmaker()() as db:
        db.execute(
            update(model)
            .where(model.id == item_id, model.lease_owner == (owner or WORKER_ID))
            .values(lease_owner=None, lease_expires_at=None)
            .execution_options(synchronize_session=False)
        )
        db.commit()


def renew() -> int:
    """Extend every lease this process holds. Returns the number of rows renewed."""
    with _lock:
        owned = {m: set(ids) for m, ids in _owned.items() if ids}
    renewed = 0
    until = utcnow() + timedelta(seconds=lease_seconds())
    with get_sessionmaker()() as db:
        for model, ids in owned.items():
            result = db.execute(
                update(model)
                .where(model.id.in_(ids), model.lease_owner == WORKER_ID)
                .values(lease_expires_at=until)
                .execution_options(synchronize_session=False)
            )
            renewed += int(result.rowcount or 0)  # type: ignore[attr-defined]
        db.commit()
    return renewed


def _loop() -> None:
    while not _stop.wait(max(1.0, lease_seconds() / 3)):
        try:
            renew()
        except Exception as exc:  # noqa: BLE001 - keep beating; an expired lease is recovered elsewhere
            log.warning("leases.renew_failed", error_type=type(exc).__name__)


def _ensure_heartbeat() -> None:
    global _heartbeat
    with _lock:
        if _heartbeat is None or not _heartbeat.is_alive():
            _stop.clear()
            _heartbeat = threading.Thread(target=_loop, name="lease-heartbeat", daemon=True)
            _heartbeat.start()


def shutdown() -> None:
    """Stop renewing. Leases still held expire and are taken over by another replica (or this one after restart)."""
    global _heartbeat
    _stop.set()
    _heartbeat = None


def held() -> dict[str, int]:
    """Operational view (counts only)."""
    with _lock:
        return {getattr(m, "__tablename__", str(m)): len(ids) for m, ids in _owned.items()}


class Sweeper:
    """Periodically re-queues work whose lease expired - the takeover half of P7-23."""

    def __init__(self, interval_s: float, sweep: Any) -> None:
        self.interval_s, self.sweep = interval_s, sweep
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="lease-sweeper", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            try:
                self.sweep()
            except Exception as exc:  # noqa: BLE001
                log.warning("leases.sweep_failed", error_type=type(exc).__name__)

    def stop(self) -> None:
        self._stop.set()
