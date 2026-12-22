"""P7-19 / P7-23: several API replicas sharing one PostgreSQL and one Redis.

A *replica* is simulated by its worker identity (``lease_owner``) and, for Redis, by separate client objects: the
state they coordinate through lives only in the shared database and Redis, which is exactly what is under test. The
PostgreSQL run of this suite (CI: ``TEST_DATABASE_URL``) exercises real row-level concurrency; the Redis tests need
``TEST_REDIS_URL`` (skipped locally without it, mandatory in CI).

Covered: exactly-one claim (also under concurrency), takeover after a replica dies, no takeover while the owner is
alive, a lost approval wake-up recovered without approving anything, concurrent registrations, a rate limit and an
LLM-call limit shared across replicas, and degradation when Redis is unavailable.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import leases
from app.core.security import utcnow
from app.models.agents import AgentRun, AgentRunStatus
from app.models.documents import Document
from app.tests.conftest import DEFAULT_PASSWORD, Api
from app.tests.test_agents_api import _scripted_llm_and_fresh_graph  # noqa: F401 - autouse: scripted LLM, fresh graph
from app.tests.test_ml_api import ml_store  # noqa: F401 - fixture: small real model artifacts

REDIS_URL = os.environ.get("TEST_REDIS_URL", "")
if not REDIS_URL and os.environ.get("CI"):
    pytest.fail("TEST_REDIS_URL must be set in CI (multi-replica Redis tests)", pytrace=False)
needs_redis = pytest.mark.skipif(not REDIS_URL, reason="needs TEST_REDIS_URL (a disposable Redis)")
postgres_only = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="row-level concurrency needs PostgreSQL (SQLite tests share one connection); runs in CI's PostgreSQL step",
)


def _agent_run(db: Session, owner_id: uuid.UUID, status: AgentRunStatus = AgentRunStatus.RUNNING) -> uuid.UUID:
    from app.models.agents import AgentTask

    run = AgentRun(requested_by_id=owner_id, task=AgentTask.MONITORING, status=status, options={})
    db.add(run)
    db.commit()
    return run.id


@pytest.fixture
def user_id(api: Api) -> uuid.UUID:
    return uuid.UUID(api.register("replica-user@example.org")["id"])


# ------------------------------------------------------------------------------------------------ leases


def test_only_one_replica_claims_an_item(user_id: uuid.UUID, db: Session) -> None:
    rid = _agent_run(db, user_id)
    assert leases.claim(AgentRun, rid, owner="replica-a") is True
    assert leases.claim(AgentRun, rid, owner="replica-b") is False  # live lease: replica B must skip
    leases.release(AgentRun, rid, owner="replica-b")  # not the owner: no effect
    assert leases.claim(AgentRun, rid, owner="replica-b") is False
    leases.release(AgentRun, rid, owner="replica-a")
    assert leases.claim(AgentRun, rid, owner="replica-b") is True


def test_an_expired_lease_is_taken_over(user_id: uuid.UUID, db: Session) -> None:
    rid = _agent_run(db, user_id)
    assert leases.claim(AgentRun, rid, owner="replica-a")
    db.execute(update(AgentRun).values(lease_expires_at=utcnow() - timedelta(seconds=1)))  # replica A died
    db.commit()
    assert leases.claim(AgentRun, rid, owner="replica-b") is True
    db.expire_all()
    assert db.get(AgentRun, rid).lease_owner == "replica-b"  # type: ignore[union-attr]


@postgres_only
def test_concurrent_claims_have_exactly_one_winner(user_id: uuid.UUID, db: Session) -> None:
    rid = _agent_run(db, user_id)
    barrier = threading.Barrier(8)
    wins: list[bool] = []
    lock = threading.Lock()

    def contend(i: int) -> None:
        barrier.wait()
        won = leases.claim(AgentRun, rid, owner=f"replica-{i}")
        with lock:
            wins.append(won)

    threads = [threading.Thread(target=contend, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(wins) == [False] * 7 + [True]


def test_heartbeat_renews_only_this_process_leases(user_id: uuid.UUID, db: Session) -> None:
    mine, theirs = _agent_run(db, user_id), _agent_run(db, user_id)
    assert leases.claim(AgentRun, mine)  # this process (heartbeat registered)
    assert leases.claim(AgentRun, theirs, owner="replica-b")
    soon = utcnow() + timedelta(seconds=5)
    db.execute(update(AgentRun).values(lease_expires_at=soon))
    db.commit()
    assert leases.renew() == 1
    db.expire_all()
    assert db.get(AgentRun, mine).lease_expires_at > soon  # type: ignore[union-attr,operator]
    assert db.get(AgentRun, theirs).lease_expires_at == soon  # type: ignore[union-attr]
    leases.release(AgentRun, mine)
    assert leases.held().get("agent_runs", 0) == 0


# ------------------------------------------------------------------------------------------------ takeover


def test_recovery_skips_work_owned_by_a_live_replica_and_takes_over_a_dead_one(
    user_id: uuid.UUID, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import runner

    rid = _agent_run(db, user_id)
    submitted: list[uuid.UUID] = []
    monkeypatch.setattr(runner, "submit", lambda run_id, resume=None: submitted.append(run_id))
    assert leases.claim(AgentRun, rid, owner="replica-a")
    assert runner.recover_interrupted() == 0 and submitted == []  # replica A is alive and working on it
    db.execute(update(AgentRun).values(lease_expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert runner.recover_interrupted() == 1 and submitted == [rid]  # replica A stopped renewing: take over


def test_execute_does_nothing_while_another_replica_holds_the_run(user_id: uuid.UUID, db: Session) -> None:
    from app.agents import runner

    rid = _agent_run(db, user_id, AgentRunStatus.QUEUED)
    assert leases.claim(AgentRun, rid, owner="replica-a")
    runner.execute(rid)
    db.expire_all()
    run = db.get(AgentRun, rid)
    assert run is not None and run.status is AgentRunStatus.QUEUED and run.attempts == 0


def test_document_recovery_respects_live_leases(api: Api, client: TestClient, db: Session) -> None:
    from app.rag import jobs
    from app.tests.pdf_fixtures import make_pdf

    h = {"Authorization": f"Bearer {api.login(api.register('docs@example.org')['email'])['access_token']}"}
    client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True}})
    r = client.post(
        "/api/v1/documents/upload",
        headers=h,
        files={"file": ("a.pdf", make_pdf(), "application/pdf")},
        data={"title": "A", "category": "medical_report"},
    )
    assert r.status_code == 201, r.text
    did = uuid.UUID(r.json()["id"])
    db.execute(update(Document).values(status="processing"))  # mid-processing on replica A...
    db.commit()
    assert leases.claim(Document, did, owner="replica-a")
    assert jobs.recover() == 0  # ...which is alive
    db.execute(update(Document).values(lease_expires_at=utcnow() - timedelta(seconds=1)))  # ...and now dead
    db.commit()
    assert jobs.recover() == 1
    assert client.get(f"/api/v1/documents/{did}/status", headers=h).json()["job"] == "completed"
    db.expire_all()
    assert db.get(Document, did).lease_owner is None  # type: ignore[union-attr]  # released after the job


def test_lost_approval_wakeup_is_recovered_without_approving_anything(
    api: Api,
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    """The approver decided on replica A, which died before delivering the wake-up. Replica B's sweep re-sends a
    wake-up; the decision itself is read from the approval row, so recovery cannot approve or reject anything."""
    from app.agents import runner
    from app.tests.test_agents_api import A, _approve, _patient, _run

    h, _ = _patient(api, client)
    run = _run(client, h, task="report")
    assert run["status"] == "awaiting_approval"
    original = runner.submit
    monkeypatch.setattr(runner, "submit", lambda run_id, resume=None: None)  # replica A dies here
    assert _approve(client, h, run).json()["status"] == "queued"
    monkeypatch.setattr(runner, "submit", original)
    assert runner.recover_interrupted() == 1  # replica B (inline in tests)
    done = client.get(f"{A}/runs/{run['id']}", headers=h).json()
    assert done["status"] == "completed", done
    assert done["approval"]["status"] == "approved" and done["approval"]["decided_by_id"] is not None


def test_recovery_does_not_decide_a_pending_approval(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    from app.agents import runner
    from app.tests.test_agents_api import A, _patient, _run

    h, _ = _patient(api, client)
    run = _run(client, h, task="report")
    db.execute(update(AgentRun).values(status=AgentRunStatus.QUEUED))  # as if re-queued with no decision
    db.commit()
    runner.recover_interrupted()
    after = client.get(f"{A}/runs/{run['id']}", headers=h).json()
    assert after["status"] == "awaiting_approval" and after["approval"]["status"] == "pending"


# ------------------------------------------------------------------------------------------------ data integrity


@postgres_only
def test_concurrent_registrations_of_one_address_create_one_account(make_client: Any, db: Session) -> None:
    from app.models.user import User

    clients = [make_client() for _ in range(6)]
    barrier = threading.Barrier(len(clients))
    codes: list[int] = []
    lock = threading.Lock()

    def register(c: TestClient) -> None:
        barrier.wait()
        code = c.post(
            "/api/v1/auth/register",
            json={"email": "twin@example.org", "password": DEFAULT_PASSWORD, "full_name": "Twin"},
        ).status_code
        with lock:
            codes.append(code)

    threads = [threading.Thread(target=register, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert sorted(codes) == [201] + [409] * 5, codes
    assert db.scalar(select(func.count()).select_from(User).where(User.email == "twin@example.org")) == 1


# ------------------------------------------------------------------------------------------------ Redis-shared limits


@pytest.fixture
def redis_client() -> Any:
    import redis

    client = redis.Redis.from_url(REDIS_URL)
    client.flushdb()
    yield client
    client.flushdb()
    client.close()


@needs_redis
def test_rate_limit_is_shared_by_replicas(redis_client: Any) -> None:
    from app.core.rate_limit import RateLimiter

    a, b = RateLimiter(REDIS_URL), RateLimiter(REDIS_URL)  # two replicas
    assert a.shared and b.shared
    results = [(a if i % 2 else b).check("auth:login:198.51.100.7", 5, 60).allowed for i in range(8)]
    assert results == [True] * 5 + [False] * 3  # one limit across both, not 5 each
    refused = a.check("auth:login:198.51.100.7", 5, 60)
    assert not refused.allowed and 1 <= refused.retry_after <= 60


@needs_redis
def test_redis_sliding_window_has_no_boundary_burst(redis_client: Any) -> None:
    from app.core.rate_limit import RateLimiter

    limiter = RateLimiter(REDIS_URL)
    assert [limiter.check("k", 3, 2).allowed for _ in range(4)] == [True, True, True, False]
    time.sleep(1.1)  # past where a 1-2 s fixed window would have reset
    assert limiter.check("k", 3, 2).allowed is False
    time.sleep(1.0)  # now the first hits are more than 2 s old
    assert limiter.check("k", 3, 2).allowed is True


@needs_redis
def test_concurrent_requests_across_replicas_never_exceed_the_limit(redis_client: Any) -> None:
    from app.core.rate_limit import RateLimiter

    replicas = [RateLimiter(REDIS_URL) for _ in range(4)]
    admitted: list[bool] = []
    lock = threading.Lock()

    def worker(limiter: RateLimiter) -> None:
        for _ in range(25):
            ok = limiter.check("burst", 20, 60).allowed
            with lock:
                admitted.append(ok)

    threads = [threading.Thread(target=worker, args=(r,)) for r in replicas]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(admitted) == 20 and len(admitted) == 100


def test_rate_limiter_degrades_to_per_process_when_redis_is_down() -> None:
    from app.core.rate_limit import RateLimiter

    limiter = RateLimiter("redis://127.0.0.1:1/0")  # nothing listens there
    assert [limiter.check("k", 2, 60).allowed for _ in range(3)] == [True, True, False]  # still limited


@needs_redis
def test_llm_semaphore_is_shared_by_replicas(redis_client: Any) -> None:
    import redis

    from app.core.semaphore import SharedSemaphore

    a = SharedSemaphore(redis.Redis.from_url(REDIS_URL), "llm-test", 2, hold_seconds=30)
    b = SharedSemaphore(redis.Redis.from_url(REDIS_URL), "llm-test", 2, hold_seconds=30)
    assert a.acquire(timeout=0) and b.acquire(timeout=0)
    assert not a.acquire(timeout=0.3) and not b.acquire(timeout=0)  # 2 in total, not 2 per replica
    assert a.holders() == 2
    a.release()
    assert b.acquire(timeout=1)
    b.release()
    b.release()
    assert a.holders() == 0


@needs_redis
def test_llm_slot_of_a_crashed_replica_expires(redis_client: Any) -> None:
    import redis

    from app.core.semaphore import SharedSemaphore

    dead = SharedSemaphore(redis.Redis.from_url(REDIS_URL), "llm-crash", 1, hold_seconds=1)
    assert dead.acquire(timeout=0)  # never released: the replica crashed
    live = SharedSemaphore(redis.Redis.from_url(REDIS_URL), "llm-crash", 1, hold_seconds=30)
    assert not live.acquire(timeout=0)
    assert live.acquire(timeout=3)  # the dead holder's slot expired
    live.release()


def test_llm_semaphore_falls_back_per_process_when_redis_is_down() -> None:
    import redis

    from app.core.semaphore import SharedSemaphore

    sem = SharedSemaphore(redis.Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2), "x", 1, 30)
    assert sem.acquire(timeout=0.1)
    assert not sem.acquire(timeout=0.1)  # the per-process limit still applies
    sem.release()
