"""Phase 7 finding P7-18: open live streams must not hold database connections.

Each stream once kept the request's database session (and its pooled connection) for its whole lifetime, so about
15 open tabs exhausted the default pool (5 + 10 overflow) and every other request stalled. PostgreSQL only (the
SQLite test database is a single shared connection).
"""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.session import get_engine
from app.main import app
from app.tests.conftest import Api


@pytest.mark.skipif(get_engine().dialect.name != "postgresql", reason="needs a real connection pool")
def test_many_open_streams_hold_no_database_connections(api: Api) -> None:
    n = 20  # more than the default pool (5 + 10 overflow)
    tokens = []
    for i in range(n):
        api.register(f"s{i}@example.org")
        tokens.append(api.login(f"s{i}@example.org")["access_token"])
    opened = threading.Barrier(n + 1, timeout=60)
    clients: list[Any] = []

    def hold(tok: str) -> None:
        c = TestClient(app)
        clients.append(c)
        with c.stream(
            "GET", "/api/v1/stream", headers={"Authorization": f"Bearer {tok}"}, params={"max_seconds": 6}
        ) as r:
            assert r.status_code == 200
            for line in r.iter_lines():
                if line.startswith("event: ready"):
                    opened.wait()
                if line.startswith("event: bye"):
                    break

    threads = [threading.Thread(target=hold, args=(t,), daemon=True) for t in tokens]
    for t in threads:
        t.start()
    opened.wait()  # every stream is open
    checked_out = get_engine().pool.checkedout()  # type: ignore[attr-defined]
    t0 = time.perf_counter()
    r = TestClient(app).get("/api/v1/users/me", headers={"Authorization": f"Bearer {tokens[0]}"})
    elapsed = time.perf_counter() - t0
    for t in threads:
        t.join(timeout=30)
    for c in clients:
        c.close()
    assert r.status_code == 200 and elapsed < 5, (r.status_code, elapsed)
    assert checked_out <= 2, f"{checked_out} connections held while {n} streams were open"
