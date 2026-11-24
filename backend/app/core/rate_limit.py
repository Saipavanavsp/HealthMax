"""Fixed-window rate limiter.

Uses Redis when ``REDIS_URL`` is configured (shared across API replicas) and an
in-process store otherwise (single-process development / tests). If Redis is
unreachable the limiter fails open and logs a warning rather than taking the
API down.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import RateLimitedError
from app.core.logging import get_logger

log = get_logger(__name__)


def _now() -> float:
    """The limiter's clock (a seam so tests can pin it to one window without freezing time for the whole process).

    Windows are fixed (``int(now) // window``): a burst that straddles a boundary can reach up to twice the limit,
    and a counter restarts at each boundary (see the PR1-05 entry in docs/residual-risk-register.md)."""
    return time.time()


class _MemoryStore:
    def __init__(self) -> None:
        self._data: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, window: int) -> int:
        bucket = int(_now()) // window
        with self._lock:
            stored_bucket, count = self._data.get(key, (bucket, 0))
            if stored_bucket != bucket:
                count = 0
            count += 1
            self._data[key] = (bucket, count)
            return count

    def reset(self) -> None:
        with self._lock:
            self._data.clear()


class RateLimiter:
    def __init__(self) -> None:
        self.memory = _MemoryStore()
        self._redis = None
        url = get_settings().redis_url
        if url:
            import redis

            self._redis = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)

    def hit(self, key: str, window: int) -> int:
        if self._redis is not None:
            try:
                bucket_key = f"rl:{key}:{int(_now()) // window}"
                pipe = self._redis.pipeline()
                pipe.incr(bucket_key)
                pipe.expire(bucket_key, window + 1)
                count, _ = pipe.execute()
                return int(count)
            except Exception as exc:  # noqa: BLE001 - fail open, but visibly
                log.warning("rate_limiter.redis_unavailable", error=type(exc).__name__)
                return 0
        return self.memory.hit(key, window)


_limiter: RateLimiter | None = None


def get_limiter() -> RateLimiter:
    global _limiter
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
        count = get_limiter().hit(f"{scope}:{client_ip(request)}", window_s)
        if count > max_requests:
            raise RateLimitedError(
                "Too many requests. Please wait and try again.",
                headers={"Retry-After": str(window_s)},
            )

    return dependency
