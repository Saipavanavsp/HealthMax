"""A counting semaphore shared by every API replica (P7-19): the concurrent-LLM-call limit protects one model server
(one GPU), so it must hold across replicas, not per process.

Redis sorted set ``sem:<name>``: each holder is a random member scored with its expiry time (Redis server clock).
Acquire = one atomic Lua script (drop expired holders; admit if fewer than ``limit``). Release = ``ZREM``. A holder
that crashed is dropped automatically when its expiry passes (``hold_seconds``, longer than any LLM call).

Without Redis, or if Redis fails mid-way, it falls back to an in-process ``BoundedSemaphore`` (the limit then holds
per replica only) and logs ``semaphore.redis_unavailable``.
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Protocol

from app.core.logging import get_logger

log = get_logger(__name__)

_ACQUIRE_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if redis.call('ZCARD', KEYS[1]) < tonumber(ARGV[1]) then
  redis.call('ZADD', KEYS[1], now + tonumber(ARGV[2]), ARGV[3])
  redis.call('PEXPIRE', KEYS[1], tonumber(ARGV[2]) * 2)
  return 1
end
return 0
"""


class SemaphoreLike(Protocol):
    def acquire(self, blocking: bool = True, timeout: float | None = None) -> bool: ...

    def release(self) -> None: ...


class SharedSemaphore:
    def __init__(self, client: Any, name: str, limit: int, hold_seconds: float, poll_seconds: float = 0.1) -> None:
        self._client, self._key, self._limit = client, f"sem:{name}", max(1, limit)
        self._hold_ms = int(hold_seconds * 1000)
        self._poll = poll_seconds
        self._script = client.register_script(_ACQUIRE_LUA)
        self._local = threading.BoundedSemaphore(self._limit)  # fallback when Redis is unavailable
        self._held = threading.local()

    def _stack(self) -> list[str | None]:
        stack: list[str | None] | None = getattr(self._held, "stack", None)
        if stack is None:
            stack = []
            self._held.stack = stack
        return stack

    def acquire(self, blocking: bool = True, timeout: float | None = None) -> bool:
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        token = uuid.uuid4().hex
        while True:
            try:
                if int(self._script(keys=[self._key], args=[self._limit, self._hold_ms, token])) == 1:
                    self._stack().append(token)
                    return True
            except Exception as exc:  # noqa: BLE001 - degrade to the per-process limit
                log.warning("semaphore.redis_unavailable", error_type=type(exc).__name__)
                remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
                ok = self._local.acquire(blocking, remaining) if blocking else self._local.acquire(False)
                if ok:
                    self._stack().append(None)
                return ok
            if not blocking or (deadline is not None and time.monotonic() >= deadline):
                return False
            time.sleep(self._poll)

    def release(self) -> None:
        stack = self._stack()
        if not stack:
            raise ValueError("release() without acquire() in this thread")
        token = stack.pop()
        if token is None:
            self._local.release()
            return
        try:
            self._client.zrem(self._key, token)
        except Exception as exc:  # noqa: BLE001 - the slot expires by itself after hold_seconds
            log.warning("semaphore.release_failed", error_type=type(exc).__name__)

    def holders(self) -> int:
        """Current holders across all replicas (tests and diagnostics)."""
        now_ms = int(time.time() * 1000)
        return int(self._client.zcount(self._key, now_ms, "+inf"))
