from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.tests.conftest import DEFAULT_PASSWORD


def test_liveness_and_readiness(client: TestClient) -> None:
    assert client.get("/healthz").json()["status"] == "ok"
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["checks"]["database"] == "ok"


def test_security_headers_and_request_id(client: TestClient) -> None:
    r = client.get("/healthz", headers={"X-Request-ID": "abc123"})
    assert r.headers["x-request-id"] == "abc123"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    r = client.get("/api/v1/users/me")
    assert r.headers["cache-control"] == "no-store"
    assert r.json()["error"]["request_id"]


def test_unknown_route_uses_error_envelope(client: TestClient) -> None:
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_cors_allows_configured_origin_only(client: TestClient) -> None:
    ok = client.options(
        "/api/v1/auth/login", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"}
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options(
        "/api/v1/auth/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert "access-control-allow-origin" not in bad.headers


def test_openapi_documents_v1_routes(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for p in (
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/auth/logout",
        "/api/v1/users/me",
        "/api/v1/dashboard/summary",
        "/api/v1/admin/users",
    ):
        assert p in paths


def test_login_rate_limited(client: TestClient, monkeypatch, pinned_rate_limit_clock) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "rate_limit_auth_requests", 3)
    body = {"email": "rl@example.org", "password": DEFAULT_PASSWORD}
    codes = [client.post("/api/v1/auth/login", json=body).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401]
    assert codes[3:] == [429, 429]
    r = client.post("/api/v1/auth/login", json=body)
    assert r.headers["retry-after"]


def test_sliding_window_has_no_boundary_burst(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """PR1-05: the old fixed window admitted 2x the limit across a boundary (3 at :59 + 3 at :60). The sliding window
    admits at most ``limit`` in ANY ``window``-second interval, and Retry-After says when the next slot opens."""
    from app.core import rate_limit

    store = rate_limit._MemoryStore()
    now = {"t": 1_800_000_059.0}
    monkeypatch.setattr(rate_limit, "_now", lambda: now["t"])
    assert [store.check("k", 3, 60).allowed for _ in range(3)] == [True, True, True]
    now["t"] = 1_800_000_060.0  # where the fixed window used to reset
    refused = store.check("k", 3, 60)
    assert not refused.allowed and refused.retry_after == 59
    assert store.check("other", 3, 60).allowed  # keys are independent
    now["t"] = 1_800_000_119.0  # exactly one window after the first hits: they leave the window
    assert [store.check("k", 3, 60).allowed for _ in range(4)] == [True, True, True, False]


def test_sliding_window_counts_only_admitted_requests(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.core import rate_limit

    store = rate_limit._MemoryStore()
    now = {"t": 1_000.0}
    monkeypatch.setattr(rate_limit, "_now", lambda: now["t"])
    assert store.check("k", 2, 10).allowed and store.check("k", 2, 10).allowed
    for step in range(1, 10):  # a client retrying every second while limited is not pushed further back
        now["t"] = 1_000.0 + step
        assert store.check("k", 2, 10).retry_after == 10 - step
    now["t"] = 1_010.0
    assert store.check("k", 2, 10).allowed


def test_sliding_window_is_thread_safe() -> None:
    import threading

    from app.core import rate_limit

    store = rate_limit._MemoryStore()
    admitted: list[bool] = []
    lock = threading.Lock()

    def worker() -> None:
        for _ in range(50):
            ok = store.check("shared", 25, 60).allowed
            with lock:
                admitted.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(admitted) == 25 and len(admitted) == 400
