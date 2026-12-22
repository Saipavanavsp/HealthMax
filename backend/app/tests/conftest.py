"""Test configuration.

By default tests run against an in-memory SQLite database. Set
``TEST_DATABASE_URL`` (e.g. ``postgresql+psycopg://...``) to run the same suite
against PostgreSQL - CI does both.
"""

from __future__ import annotations

import os
import re

# Must be set before the app (and its cached settings) is imported.
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-0123456789-abcdefghijklmnop"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite://")
os.environ["REDIS_URL"] = ""
os.environ["COOKIE_SECURE"] = "false"
os.environ["RATE_LIMIT_AUTH_REQUESTS"] = "1000"
os.environ["RATE_LIMIT_EMAIL_REQUESTS"] = "1000"
os.environ["MAIL_BACKEND"] = "none"  # tests that check e-mail switch to the in-memory outbox explicitly
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"
os.environ["LOG_JSON"] = "false"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["CORS_ORIGINS"] = "http://localhost:3000"
# Document/RAG: deterministic offline embeddings, scripted LLM, synchronous processing, temp storage.
os.environ["EMBEDDING_PROVIDER"] = "hash"
os.environ["LLM_PROVIDER"] = "fake"
os.environ["RAG_PROCESS_INLINE"] = "true"
os.environ["RAG_MIN_SIMILARITY"] = "0.15"  # hashed bag-of-words similarities are lower than semantic ones
# Agents: run workflows inside the request (deterministic tests) and retry without waiting.
os.environ["AGENT_EXECUTION"] = "inline"
os.environ["AGENT_RETRY_BACKOFF_SECONDS"] = "0"
os.environ["AGENT_CIRCUIT_COOLDOWN_SECONDS"] = "30"
os.environ["OTEL_EXPORTER"] = "memory"
# SQLite tests share one connection (StaticPool), so agents run one at a time there; PostgreSQL runs them in parallel.
if not os.environ["DATABASE_URL"].startswith("postgresql"):
    os.environ["AGENT_MAX_PARALLEL_AGENTS"] = "1"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["STORAGE_LOCAL_DIR"] = os.path.join(__import__("tempfile").gettempdir(), "healthmax-test-storage")

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.models
from app.core.rate_limit import reset_limiter
from app.db.base import Base
from app.db.session import get_engine, get_sessionmaker
from app.main import app

DEFAULT_PASSWORD = "Correct-Horse-42-battery"  # gitleaks:allow - synthetic test-user password (Phase 7 Stage 9, F1)

_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_ISO_TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?")


def mask_ids_and_times(text: str) -> str:
    """For "this health value must not appear" checks: random UUIDs and timestamps contain arbitrary digit runs
    (a UUID contains "150" ~0.5% of the time), which made such checks fail intermittently (Phase 9 finding)."""
    return _ISO_TIME_RE.sub("<time>", _UUID_RE.sub("<id>", text))


@pytest.fixture(autouse=True)
def _fresh_db() -> Iterator[None]:
    engine = get_engine()
    if engine.dialect.name == "postgresql":
        from sqlalchemy import text

        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    reset_limiter()
    from app.agents.tools import circuit
    from app.core.mailer import clear_outbox

    circuit.reset()
    clear_outbox()
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def pinned_rate_limit_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rate-limit tests count requests inside one fixed window. On the real clock, a run that straddled a window
    boundary restarted the count mid-test (PR #1 CI run 45391858322: ``[401, 429]`` instead of ``[429, 429]``). Pin
    the limiter's clock to the middle of a window so the outcome does not depend on when the test runs."""
    from app.core import rate_limit

    monkeypatch.setattr(rate_limit, "_now", lambda: 1_800_000_030.0)


@pytest.fixture
def db() -> Iterator[Session]:
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


class Api:
    """Small helper around TestClient for creating and signing in users."""

    def __init__(self, client: TestClient):
        self.client = client

    def register(
        self, email: str, role: str = "patient", password: str = DEFAULT_PASSWORD, full_name: str = "Test User"
    ) -> dict[str, Any]:
        r = self.client.post(
            "/api/v1/auth/register", json={"email": email, "password": password, "full_name": full_name, "role": role}
        )
        assert r.status_code == 201, r.text
        return r.json()

    def login(self, email: str, password: str = DEFAULT_PASSWORD) -> dict[str, Any]:
        r = self.client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return r.json()

    def headers(self, email: str, role: str = "patient") -> dict[str, str]:
        self.register(email, role)
        return {"Authorization": f"Bearer {self.login(email)['access_token']}"}


@pytest.fixture
def api(client: TestClient) -> Api:
    return Api(client)


@pytest.fixture
def make_client() -> Iterator[Any]:
    """Independent clients (separate cookie jars) to simulate multiple browsers."""
    clients: list[TestClient] = []

    def factory() -> TestClient:
        c = TestClient(app)
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.close()
