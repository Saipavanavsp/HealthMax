"""Sliding-window rate limiter (PR1-05).

Every key allows at most ``limit`` requests in ANY interval of ``window`` seconds. The earlier fixed-window counter
(``int(now) // window``) let a burst that straddled a window boundary reach twice the limit; a sliding log does not.

* **Redis** (``REDIS_URL`` set; required in staging and production, so all API replicas share one limit): one Lua
  script per request - drop timestamps older than the window, count, admit and record if below the limit, otherwise
  return the time until the oldest admitted request leaves the window. The script runs atomically and uses the Redis
  server's clock (``TIME``), so replicas with skewed clocks still agree.
* **In-process** store otherwise (single-process development and tests), with the same algorithm.
* If Redis is unreachable the limiter falls back to the in-process store - each replica then enforces the limit on
  its own (weaker, never absent) - and logs ``rate_limiter.redis_unavailable``.

Only admitted requests are recorded, so a client that keeps retrying while limited is admitted again as soon as its
oldest admitted request leaves the window (``Retry-After`` says when). Memory per key is bounded by ``limit``.
"""

from __future__ import annotations

import math
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import RateLimitedError
from app.core.logging import get_logger

log = get_logger(__name__)

_MAX_MEMORY_KEYS = 50_000  # expired keys are swept beyond this many


def _now() -> float:
    """The in-process store's clock (a seam so tests can pin or move time without freezing the whole process)."""
    return time.time()


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    retry_after: int = 0  # whole seconds, >= 1 when not allowed


class _MemoryStore:
    def __init__(self) -> None:
        self._data: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: int) -> Decision:
        now = _now()
        horizon = now - window
        with self._lock:
            hits = self._data.setdefault(key, deque())
            while hits and hits[0] <= horizon:
                hits.popleft()
            if len(hits) < limit:
                hits.append(now)
                if len(self._data) > _MAX_MEMORY_KEYS:
                    self._sweep(horizon)
                return Decision(True)
            return Decision(False, max(1, math.ceil(hits[0] + window - now)))

    def _sweep(self, horizon: float) -> None:
        for k in [k for k, v in self._data.items() if not v or v[-1] <= horizon]:
            del self._data[k]

    def reset(self) -> None:
        with self._lock:
            self._data.clear()


# KEYS[1] = bucket; ARGV = limit, window (ms), unique member. Returns {allowed (0/1), retry_after_ms}.
_SLIDING_WINDOW_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local limit = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) < limit then
  redis.call('ZADD', KEYS[1], now, ARGV[3])
  redis.call('PEXPIRE', KEYS[1], window)
  return {1, 0}
end
local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
return {0, tonumber(oldest[2]) + window - now}
"""


class RateLimiter:
    def __init__(self, redis_url: str | None = None) -> None:
        self.memory = _MemoryStore()
        self._redis = None
        self._script = None
        url = redis_url if redis_url is not None else get_settings().redis_url
        if url:
            import redis

            self._redis = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
            self._script = self._redis.register_script(_SLIDING_WINDOW_LUA)

    @property
    def shared(self) -> bool:
        return self._redis is not None

    def check(self, key: str, limit: int, window: int) -> Decision:
        if self._script is not None:
            try:
                allowed, retry_ms = self._script(keys=[f"rl2:{key}"], args=[limit, window * 1000, uuid.uuid4().hex])
                if int(allowed) == 1:
                    return Decision(True)
                return Decision(False, max(1, math.ceil(int(retry_ms) / 1000)))
            except Exception as exc:  # noqa: BLE001 - degrade to a per-process limit, visibly
                log.warning("rate_limiter.redis_unavailable", error=type(exc).__name__)
        return self.memory.check(key, limit, window)


_limiter: RateLimiter | None = None
_limiter_lock = threading.Lock()


def get_limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        with _limiter_lock:
            if _limiter is None:
                _limiter = RateLimiter()
    return _limiter


def reset_limiter() -> None:
    global _limiter
    _limiter = None


def client_ip(request: Request) -> str:
    """The client address for rate limits and audit records.

    Without ``TRUST_PROXY_HEADERS`` this is the TCP peer. With it, the entry ``TRUSTED_PROXY_HOPS`` positions from
    the right of ``X-Forwarded-For`` - the address appended by your own proxy - never the left-most entry, which the
    client can set to anything (Phase 7 finding: rotating that header bypassed the login rate limit and forged
    audit-log addresses)."""
    peer = request.client.host if request.client else "unknown"
    s = get_settings()
    if s.trust_proxy_headers:
        hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
        if len(hops) >= s.trusted_proxy_hops:
            return hops[-s.trusted_proxy_hops]
    return peer


def rate_limit(scope: str, limit: int | None = None, window: int | None = None) -> Callable[[Request], None]:
    """FastAPI dependency factory: ``Depends(rate_limit("auth:login"))``."""

    def dependency(request: Request) -> None:
        settings = get_settings()
        if not settings.rate_limit_enabled:
            return
        max_requests = limit or settings.rate_limit_auth_requests
        window_s = window or settings.rate_limit_auth_window_seconds
        decision = get_limiter().check(f"{scope}:{client_ip(request)}", max_requests, window_s)
        if not decision.allowed:
            raise RateLimitedError(
                "Too many requests. Please wait and try again.",
                headers={"Retry-After": str(decision.retry_after)},
            )

    return dependency


def allow_quietly(key: str, limit: int, window: int) -> bool:
    """For limits whose outcome must not be observable (per-address e-mail throttling): True if admitted."""
    if not get_settings().rate_limit_enabled:
        return True
    return get_limiter().check(key, limit, window).allowed
