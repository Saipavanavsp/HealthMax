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


def test_fixed_window_restarts_at_the_boundary(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Documents the limiter's fixed-window behaviour (PR #1 CI flake, risk PR1-05): requests in one window share a
    counter, and the counter restarts in the next window, so a burst across a boundary can reach twice the limit."""
    from app.core import rate_limit

    store = rate_limit._MemoryStore()
    now = {"t": 1_800_000_059.0}
    monkeypatch.setattr(rate_limit, "_now", lambda: now["t"])
    assert [store.hit("k", 60) for _ in range(3)] == [1, 2, 3]  # one window
    now["t"] = 1_800_000_060.0  # next window
    assert store.hit("k", 60) == 1
    assert store.hit("other", 60) == 1  # keys are independent
