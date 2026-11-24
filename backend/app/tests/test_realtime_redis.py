"""Live-event broker over a real Redis server (pub/sub), not an in-memory stand-in.

Needs ``TEST_REDIS_URL`` (a disposable Redis; CI provides one as a service). Without it the module is skipped
locally, but it fails in CI so that it cannot silently stop running there.

Covers: a grant followed at once by a reading, revocation, no replay, several subscribers, Redis reconnects, ordering,
the content of access-control messages, and cleanup of subscriptions and connections.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.realtime import broker
from app.tests.conftest import Api, mask_ids_and_times

REDIS_URL = os.environ.get("TEST_REDIS_URL", "")
if not REDIS_URL and os.environ.get("CI"):
    pytest.fail("TEST_REDIS_URL must be set in CI (Redis broker integration tests)", pytrace=False)
pytestmark = pytest.mark.skipif(not REDIS_URL, reason="needs TEST_REDIS_URL (a disposable Redis)")


@pytest.fixture
def redis_broker(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """The broker publishing and listening through the test Redis; leaves no listener, subscription or socket."""
    import redis

    r = redis.Redis.from_url(REDIS_URL)
    r.ping()
    monkeypatch.setattr(broker, "get_settings", lambda: SimpleNamespace(redis_url=REDIS_URL))
    broker._redis_task = None
    yield r
    task, broker._redis_task = broker._redis_task, None
    if task is not None and not task.done():
        loop = task.get_loop()
        if not loop.is_closed():
            loop.call_soon_threadsafe(task.cancel)
    with broker._lock:
        assert not broker._subscribers, "subscriptions left open"
    r.close()


def _numsub(r: Any) -> int:
    return int(r.pubsub_numsub(broker.CHANNEL)[0][1])


async def _until(cond: Any, timeout: float = 10.0) -> None:
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise AssertionError("timed out waiting for condition")
        await asyncio.sleep(0.02)


async def _drain(sub: broker.Subscriber, seconds: float = 0.5) -> list[dict[str, Any]]:
    """Everything delivered to ``sub`` within ``seconds`` (waits the full time: absence is being asserted too)."""
    out: list[dict[str, Any]] = []
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        try:
            out.append(await asyncio.wait_for(sub.queue.get(), timeout=left))
        except TimeoutError:
            break
    return out


async def _publish(ev: dict[str, Any]) -> None:
    """As in the application: published from a worker thread after the database commit."""
    await asyncio.to_thread(broker.publish, ev)


def _access(member: uuid.UUID, patient: uuid.UUID, granted: bool) -> dict[str, Any]:
    return {
        "type": "care_team",
        "users": [str(patient), str(member)],
        "status": "active" if granted else "revoked",
        "access": {"member": str(member), "patient": str(patient), "granted": granted},
    }


def _reading(patient: uuid.UUID, n: int = 1) -> dict[str, Any]:
    return {"type": "measurements", "patient_id": str(patient), "count": 1, "seq": n}


def _types(events: list[dict[str, Any]]) -> list[str]:
    return [str(e["type"]) for e in events]


# ------------------------------------------------------------------ broker over Redis


def test_grant_then_immediate_reading_then_revocation(redis_broker: Any) -> None:
    caregiver, patient = uuid.uuid4(), uuid.uuid4()

    async def run() -> tuple[list[str], list[str], list[str], int]:
        async with broker.subscribe(caregiver) as sub:
            await _until(lambda: _numsub(redis_broker) >= 1)
            await _publish(_reading(patient, 0))  # before any grant: not theirs
            await _publish(_access(caregiver, patient, True))
            await _publish(_reading(patient, 1))  # immediately after the grant, before any database re-read
            granted = _types(await _drain(sub))
            await _publish(_access(caregiver, patient, False))
            for n in range(2, 5):
                await _publish(_reading(patient, n))
            revoked = _types(await _drain(sub))
            later = _types(await _drain(sub, 0.5))  # nothing is replayed afterwards
            return granted, revoked, later, sub.dropped

    granted, revoked, later, dropped = asyncio.run(run())
    assert granted == ["care_team", "measurements"]
    assert revoked == ["care_team"]
    assert later == [] and dropped == 0


def test_no_replay_for_new_or_revoked_subscribers(redis_broker: Any) -> None:
    caregiver, patient = uuid.uuid4(), uuid.uuid4()

    async def run() -> tuple[list[str], list[str]]:
        async with broker.subscribe(caregiver) as first:
            await _until(lambda: _numsub(redis_broker) >= 1)
            await _publish(_access(caregiver, patient, True))
            await _publish(_reading(patient, 1))
            await _publish(_access(caregiver, patient, False))
            await _drain(first)
        # A new subscription (e.g. a reconnecting tab) receives nothing that was published before it opened.
        async with broker.subscribe(caregiver) as second:
            await asyncio.sleep(0.3)
            fresh = _types(await _drain(second))
            await _publish(_reading(patient, 2))  # not authorised: the new subscription starts with no patients
            after = _types(await _drain(second))
        return fresh, after

    fresh, after = asyncio.run(run())
    assert fresh == [] and after == []


def test_several_subscribers_receive_only_their_events(redis_broker: Any) -> None:
    p1, p2, cg1, cg2, admin = (uuid.uuid4() for _ in range(5))

    async def run() -> dict[str, list[dict[str, Any]]]:
        async with (
            broker.subscribe(p1) as s_p1,
            broker.subscribe(p2) as s_p2,
            broker.subscribe(cg1) as s_cg1,
            broker.subscribe(cg2) as s_cg2,
            broker.subscribe(admin) as s_admin,
        ):
            s_p1.patient_ids, s_p2.patient_ids = {str(p1)}, {str(p2)}  # as the stream sets them from the database
            await _until(lambda: _numsub(redis_broker) >= 1)
            await _publish(_access(cg1, p1, True))
            await _publish(_access(cg2, p2, True))
            await _publish(_reading(p1, 1))
            await _publish(_reading(p2, 2))
            await _publish({"type": "notification", "users": [str(cg1)], "id": "n1"})
            await _publish({"type": "notification", "users": [str(p2)], "id": "n2"})
            subs = {"p1": s_p1, "p2": s_p2, "cg1": s_cg1, "cg2": s_cg2, "admin": s_admin}
            return {k: await _drain(s, 0.6) for k, s in subs.items()}

    got = asyncio.run(run())
    summary = {k: [(e["type"], e.get("patient_id") or e.get("id") or e["access"]["patient"]) for e in v]
               for k, v in got.items()}  # fmt: skip
    assert summary["p1"] == [("care_team", str(p1)), ("measurements", str(p1))]
    assert summary["p2"] == [("care_team", str(p2)), ("measurements", str(p2)), ("notification", "n2")]
    assert summary["cg1"] == [("care_team", str(p1)), ("measurements", str(p1)), ("notification", "n1")]
    assert summary["cg2"] == [("care_team", str(p2)), ("measurements", str(p2))]
    assert summary["admin"] == []


def test_event_order_is_preserved(redis_broker: Any) -> None:
    caregiver, patient = uuid.uuid4(), uuid.uuid4()

    async def run() -> list[int]:
        async with broker.subscribe(caregiver) as sub:
            await _until(lambda: _numsub(redis_broker) >= 1)
            await _publish(_access(caregiver, patient, True))
            for n in range(1, 101):
                await _publish(_reading(patient, n))
            got = await _drain(sub, 2.0)
        return [int(e["seq"]) for e in got if e["type"] == "measurements"]

    assert asyncio.run(run()) == list(range(1, 101))


def test_reconnect_does_not_deliver_after_a_missed_revocation(redis_broker: Any) -> None:
    """Redis pub/sub does not buffer for a disconnected listener. A revocation published while this process's listener
    was reconnecting is missed, so after a reconnect every open subscription must stop delivering patient events until
    the stream has re-read its access from the database (fail closed)."""
    caregiver, patient = uuid.uuid4(), uuid.uuid4()

    async def run() -> tuple[list[str], int, list[dict[str, Any]], list[str]]:
        async with broker.subscribe(caregiver) as sub:
            await _until(lambda: _numsub(redis_broker) >= 1)
            await _publish(_access(caregiver, patient, True))
            await _publish(_reading(patient, 1))
            before = _types(await _drain(sub))
            redis_broker.client_kill_filter(_type="pubsub")  # drop this process's listener connection
            await _until(lambda: _numsub(redis_broker) == 0)
            # The revocation happens while the listener is away: nobody receives it.
            missed = redis_broker.publish(broker.CHANNEL, json.dumps(_access(caregiver, patient, False)))
            await _until(lambda: _numsub(redis_broker) >= 1)  # the listener reconnects
            await asyncio.sleep(0.1)
            resync = await _drain(sub, 0.3)
            await _publish(_reading(patient, 2))
            after = _types(await _drain(sub))
        return before, int(missed), resync, after

    before, missed, resync, after = asyncio.run(run())
    assert before == ["care_team", "measurements"]
    assert missed == 0  # really missed
    # The stream is told to re-read access (it treats care_team that way); no routing data is in the signal.
    assert [(e["type"], e.get("resync")) for e in resync] == [("care_team", True)] and "access" not in resync[0]
    assert after == []  # the reading of the (now revoked) patient is not delivered


def test_cleanup_closes_subscriptions_and_connections(redis_broker: Any) -> None:
    caregiver, patient = uuid.uuid4(), uuid.uuid4()

    def clients() -> int:
        return len(redis_broker.client_list())

    baseline = clients()

    async def run() -> tuple[int, int]:
        async with broker.subscribe(caregiver):
            await _until(lambda: _numsub(redis_broker) >= 1)
            for n in range(50):
                await _publish(_reading(patient, n))
            during = clients()
        assert broker.subscriber_count(caregiver) == 0
        task = broker._redis_task
        assert task is not None
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        broker._redis_task = None
        await _until(lambda: _numsub(redis_broker) == 0, 5.0)
        await _until(lambda: clients() <= baseline, 5.0)
        return during, clients()

    during, after = asyncio.run(run())
    assert during <= baseline + 2  # publishing does not accumulate connections (listener + at most one publisher)
    assert after <= baseline


# ------------------------------------------------------------------ the HTTP stream with Redis


def test_http_stream_over_redis_grant_reading_revoke(api: Api, client: TestClient, make_client: Any,
                                                     redis_broker: Any) -> None:  # fmt: skip
    """The full path: API commits -> Redis -> this process's listener -> the caregiver's open stream. Every raw
    message on the channel is captured to check that access-control messages carry no health values."""
    from app.tests.test_notifications_stream import _auth, _collect_until

    ph, patient = _auth(api, "p@example.org")
    cg_h, caregiver = _auth(api, "cg@example.org", "caregiver")
    writer = make_client()
    raw: list[dict[str, Any]] = []
    tap = redis_broker.pubsub()
    tap.subscribe(broker.CHANNEL)
    stop = threading.Event()

    def capture() -> None:
        while not stop.is_set():
            m = tap.get_message(timeout=0.1)
            if m and m["type"] == "message":
                raw.append(json.loads(m["data"]))

    t = threading.Thread(target=capture)
    t.start()
    results: dict[str, Any] = {}

    def reading(value: int) -> int:
        at = datetime.now(UTC).isoformat()
        m = writer.post("/api/v1/health/measurements", headers=ph,
                        json={"metric_type": "heart_rate", "value": value, "measured_at": at})  # fmt: skip
        return m.status_code

    def act() -> None:  # all while the caregiver's stream is open
        r = writer.post("/api/v1/users/me/care-team", headers=ph,
                        json={"email": "cg@example.org", "relationship_type": "caregiver"})  # fmt: skip
        results["grant"], rel = r.status_code, r.json().get("id")
        results["m1"] = reading(187)  # immediately after the grant
        time.sleep(1.0)
        results["revoke"] = writer.delete(f"/api/v1/users/me/care-team/{rel}", headers=ph).status_code
        results["m2"] = reading(188)  # immediately after the revocation

    try:
        events = _collect_until(client, cg_h, 6.0, act, lambda ev: False)  # the whole window
        time.sleep(0.3)
    finally:
        stop.set()
        t.join()
        tap.close()

    kinds = [k for k, _ in events]
    diag = f"events={kinds} results={results}"
    assert results == {"grant": 201, "m1": 201, "revoke": 200, "m2": 201}, diag
    signals = [k for k in kinds if k in ("care_team", "measurements")]
    # Granted -> the reading is signalled; revoked -> the next reading is not.
    assert signals == ["care_team", "measurements", "care_team"], diag
    assert next(d for k, d in events if k == "measurements")["patient_id"] == patient["id"], diag

    # Exactly what went over Redis.
    control = [m for m in raw if m["type"] == "care_team"]
    assert len(control) == 2, raw
    for m in control:
        assert set(m) == {"type", "users", "status", "access"}
        assert set(m["access"]) == {"member", "patient", "granted"}
        assert m["access"]["member"] == caregiver["id"] and m["access"]["patient"] == patient["id"]
    assert [m["access"]["granted"] for m in control] == [True, False]
    dump = mask_ids_and_times(json.dumps(raw))
    assert "187" not in dump and "188" not in dump  # no health values anywhere on the channel
    assert all("access" not in d for _, d in events)  # routing data never reaches the browser
