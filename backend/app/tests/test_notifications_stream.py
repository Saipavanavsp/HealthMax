"""Phase 6: notifications (triggers, access, preferences, de-duplication), the live event stream, the caregiver
centre, document-scoped assistant answers, and erasure."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Notification
from app.realtime import broker
from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api, mask_ids_and_times

N = "/api/v1/notifications"


def _auth(api: Api, email: str, role: str = "patient") -> tuple[dict[str, str], dict[str, Any]]:
    u = api.register(email, role)
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}, u


def _share(client: TestClient, patient_h: dict[str, str], email: str, role: str) -> str:
    r = client.post("/api/v1/users/me/care-team", headers=patient_h, json={"email": email, "relationship_type": role})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _reading(
    client: TestClient,
    h: dict[str, str],
    value: float,
    ago: timedelta = timedelta(minutes=5),
    metric: str = "heart_rate",
    **params: str,
) -> None:
    at = (datetime.now(UTC) - ago).isoformat()
    r = client.post(
        "/api/v1/health/measurements",
        headers=h,
        params=params,
        json={"metric_type": metric, "value": value, "measured_at": at},
    )
    assert r.status_code == 201, r.text


def _consent(client: TestClient, h: dict[str, str]) -> None:
    r = client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True}})
    assert r.status_code == 200, r.text


def _items(client: TestClient, h: dict[str, str], **params: Any) -> list[dict[str, Any]]:
    r = client.get(N, headers=h, params=params)
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def test_threshold_notifications_reach_patient_and_care_team_once_per_day(
    api: Api, client: TestClient, db: Session
) -> None:
    ph, patient = _auth(api, "p@example.org")
    cg_h, _ = _auth(api, "cg@example.org", "caregiver")
    rel = _share(client, ph, "cg@example.org", "caregiver")
    create_admin(db, email="admin@example.org", password=DEFAULT_PASSWORD, full_name="Admin")
    ah = {"Authorization": f"Bearer {api.login('admin@example.org')['access_token']}"}

    _reading(client, ph, 80, ago=timedelta(minutes=20))  # within thresholds: nothing
    _reading(client, ph, 140, ago=timedelta(days=3))  # historical: no alert
    assert _items(client, ph) == []
    _reading(client, ph, 140)
    _reading(client, ph, 150, ago=timedelta(minutes=3))
    mine = _items(client, ph)
    assert len(mine) == 1 and mine[0]["kind"] == "threshold" and mine[0]["severity"] == "attention"
    assert mine[0]["title"] == "Heart rate above threshold" and mine[0]["data"]["count"] == 2
    assert "2 heart rate readings" in mine[0]["body"] and "not a diagnosis" in mine[0]["body"]
    assert mine[0]["link"] == "/monitoring"
    theirs = _items(client, cg_h)
    assert len(theirs) == 1 and theirs[0]["title"].endswith("for Test User")
    assert theirs[0]["link"] == f"/monitoring?patient={patient['id']}"
    assert _items(client, ah) == []  # administrators get no patient notifications

    # Read state, unread count, re-notify when more readings arrive.
    nid = mine[0]["id"]
    assert client.post(f"{N}/{nid}/read", headers=ph).json()["read_at"] is not None
    assert client.get(f"{N}/unread-count", headers=ph).json() == {"unread": 0}
    _reading(client, ph, 160, ago=timedelta(minutes=1))
    again = _items(client, ph)
    assert len(again) == 1 and again[0]["read_at"] is None and again[0]["data"]["count"] == 3
    assert client.post(f"{N}/read-all", headers=ph).json() == {"unread": 0}
    assert client.post(f"{N}/{nid}/read", headers=cg_h).status_code == 404  # not yours

    # Revoking access hides the caregiver's notifications about this patient.
    assert client.delete(f"/api/v1/users/me/care-team/{rel}", headers=ph).status_code == 200
    assert _items(client, cg_h) == []
    assert client.get(f"{N}/unread-count", headers=cg_h).json() == {"unread": 0}


def test_preferences_turn_a_kind_off(api: Api, client: TestClient) -> None:
    ph, _ = _auth(api, "p@example.org")
    prefs = client.get(f"{N}/preferences", headers=ph).json()
    assert prefs["disabled_kinds"] == [] and prefs["channels"] == ["in_app"] and "threshold" in prefs["available_kinds"]
    r = client.put(f"{N}/preferences", headers=ph, json={"disabled_kinds": ["threshold"], "live_updates": True})
    assert r.status_code == 200 and r.json()["disabled_kinds"] == ["threshold"]
    _reading(client, ph, 150)
    assert _items(client, ph) == []
    assert client.put(f"{N}/preferences", headers=ph, json={"disabled_kinds": ["nope"]}).status_code == 422


def test_simulated_data_alerts_are_labelled_and_not_double_counted(api: Api, client: TestClient) -> None:
    ph, _ = _auth(api, "p@example.org")
    for _ in range(2):  # regenerating replaces the series: counts are replaced too
        assert client.post("/api/v1/health/simulate", headers=ph, json={"days": 7, "seed": 3}).status_code == 201
    items = _items(client, ph)
    for n in items:
        assert n["kind"] == "threshold" and n["data"]["simulated"] is True and "simulated demonstration" in n["body"]
    first = {n["id"]: n["data"]["count"] for n in items}
    assert client.post("/api/v1/health/simulate", headers=ph, json={"days": 7, "seed": 3}).status_code == 201
    assert {n["id"]: n["data"]["count"] for n in _items(client, ph)} == first


def test_document_processing_notifies_the_uploader(api: Api, client: TestClient) -> None:
    from app.tests.pdf_fixtures import make_pdf

    ph, _ = _auth(api, "p@example.org")
    _consent(client, ph)
    r = client.post(
        "/api/v1/documents/upload",
        headers=ph,
        files={"file": ("a.pdf", make_pdf(), "application/pdf")},
        data={"title": "My letter", "category": "medical_report"},
    )
    assert r.status_code == 201, r.text
    items = _items(client, ph)
    assert [n["kind"] for n in items] == ["document_processed"] and items[0]["title"] == "“My letter” is ready"
    assert items[0]["link"] == f"/documents/{r.json()['id']}/view"


# ------------------------------------------------------------------ live stream


def _collect(client: TestClient, h: dict[str, str], seconds: float, action: Any) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    timer = threading.Timer(0.6, action)
    with client.stream("GET", "/api/v1/stream", headers=h, params={"max_seconds": seconds}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        timer.start()
        kind = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: ") and kind:
                events.append((kind, json.loads(line[6:])))
                if kind == "bye":
                    break
    timer.join()
    return events


def test_stream_delivers_only_authorised_events(api: Api, client: TestClient, make_client: Any) -> None:
    ph, patient = _auth(api, "p@example.org")
    cg_h, cg = _auth(api, "cg@example.org", "caregiver")
    _share(client, ph, "cg@example.org", "caregiver")
    _, other = _auth(api, "other@example.org")
    writer = make_client()

    def act() -> None:
        broker.publish({"type": "measurements", "patient_id": other["id"], "count": 1})  # not theirs
        broker.publish({"type": "notification", "users": [other["id"]], "id": "x"})  # not theirs
        at = datetime.now(UTC).isoformat()
        writer.post(
            "/api/v1/health/measurements",
            headers=ph,
            json={"metric_type": "heart_rate", "value": 150, "measured_at": at},
        )

    events = _collect(client, cg_h, 3.0, act)
    kinds = [k for k, _ in events]
    assert kinds[0] == "ready" and kinds[-1] == "bye"
    meas = [d for k, d in events if k == "measurements"]
    assert meas and all(d["patient_id"] == patient["id"] for d in meas) and meas[0]["metrics"] == ["heart_rate"]
    notes = [d for k, d in events if k == "notification"]
    assert len(notes) == 1 and notes[0]["kind"] == "threshold" and notes[0]["id"] != "x"
    dump = json.dumps(events)
    assert other["id"] not in dump and cg["id"] not in dump  # no audience lists
    # No health values. Identifiers and timestamps are masked first: a random UUID contains "150" about 0.5% of the
    # time, which made this check fail intermittently (Phase 9 finding).
    assert "150" not in mask_ids_and_times(dump)
    assert client.get("/api/v1/stream").status_code == 401


def _collect_until(
    client: TestClient, h: dict[str, str], deadline_s: float, action: Any, done: Any
) -> list[tuple[str, dict[str, Any]]]:
    """Like _collect, but stops once ``done(events)`` is true; the stream's own ``max_seconds`` is the deadline."""
    events: list[tuple[str, dict[str, Any]]] = []
    timer = threading.Timer(0.6, action)
    with client.stream("GET", "/api/v1/stream", headers=h, params={"max_seconds": deadline_s}) as r:
        assert r.status_code == 200
        timer.start()
        kind = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: ") and kind:
                events.append((kind, json.loads(line[6:])))
                if kind == "bye" or done(events):
                    break
    timer.join()
    return events


def test_stream_follows_access_changes_immediately(api: Api, client: TestClient, make_client: Any) -> None:
    """A reading saved right after access is granted reaches the caregiver's already-open stream, after the
    care_team event. PR #1 CI (2026-11-24): on a slow runner the reading's event was filtered against the old patient
    set and dropped; fixed in the broker (see test_broker_applies_access_changes_before_later_events)."""
    ph, patient = _auth(api, "p@example.org")
    cg_h, _ = _auth(api, "cg@example.org", "caregiver")
    writer = make_client()
    results: dict[str, Any] = {}

    def act() -> None:  # the caregiver's stream is already open when access is granted
        r = writer.post(
            "/api/v1/users/me/care-team", headers=ph, json={"email": "cg@example.org", "relationship_type": "caregiver"}
        )
        results["grant"] = r.status_code
        m = writer.post(
            "/api/v1/health/measurements",
            headers=ph,
            json={"metric_type": "heart_rate", "value": 70, "measured_at": datetime.now(UTC).isoformat()},
        )
        results["measurement"] = (m.status_code, m.json().get("id") if m.status_code == 201 else m.text[:200])

    events = _collect_until(client, cg_h, 15.0, act, lambda ev: any(k == "measurements" for k, _ in ev))
    kinds = [k for k, _ in events]
    # The actions themselves succeeded and the reading was stored (otherwise no event is expected).
    assert results.get("grant") == 201, results
    assert results.get("measurement", (None,))[0] == 201, results
    stored = writer.get("/api/v1/health/measurements", headers=ph, params={"metric_type": "heart_rate"}).json()
    assert any(i["id"] == results["measurement"][1] for i in stored["items"]), stored
    diag = f"events={kinds} results={results}"
    assert "care_team" in kinds and "measurements" in kinds, diag
    assert kinds.index("care_team") < kinds.index("measurements"), diag
    assert next(d for k, d in events if k == "measurements")["patient_id"] == patient["id"], diag
    # Broker routing data never reaches the browser.
    assert all("access" not in d for k, d in events if k == "care_team"), diag


def test_broker_applies_access_changes_before_later_events() -> None:
    """Deterministic regression (no timing): a grant is applied to the member's subscription during fan-out, so an
    event published immediately afterwards is delivered; a revocation is applied the same way, so it is not."""
    import asyncio

    member, patient = uuid.uuid4(), uuid.uuid4()
    grant = {"type": "care_team", "users": [str(patient), str(member)], "status": "active",
             "access": {"member": str(member), "patient": str(patient), "granted": True}}  # fmt: skip
    revoke = {**grant, "status": "revoked", "access": {**grant["access"], "granted": False}}
    reading = {"type": "measurements", "patient_id": str(patient), "count": 1}

    async def run() -> tuple[list[str], list[str]]:
        async with broker.subscribe(member) as sub:
            assert sub.patient_ids == set()
            broker._fan_out(grant)
            broker._fan_out(reading)  # published before the stream could re-read access
            await asyncio.sleep(0.05)
            first = [sub.queue.get_nowait()["type"] for _ in range(sub.queue.qsize())]
            broker._fan_out(revoke)
            broker._fan_out(reading)
            await asyncio.sleep(0.05)
            second = [sub.queue.get_nowait()["type"] for _ in range(sub.queue.qsize())]
            return first, second

    first, second = asyncio.run(run())
    assert first == ["care_team", "measurements"]
    assert second == ["care_team"]  # after revocation the reading is no longer delivered


def test_a_stale_access_read_cannot_undo_a_revocation() -> None:
    """The stream re-reads access from the database in a worker thread. If a revocation is applied by the broker while
    that read is in flight, the (older) result must not be stored, or the revoked patient would be re-added."""
    import asyncio

    member, patient = uuid.uuid4(), uuid.uuid4()
    grant = {"type": "care_team", "users": [str(patient), str(member)], "status": "active",
             "access": {"member": str(member), "patient": str(patient), "granted": True}}  # fmt: skip
    revoke = {**grant, "status": "revoked", "access": {**grant["access"], "granted": False}}

    async def run() -> tuple[bool, set[str], bool, set[str]]:
        async with broker.subscribe(member) as sub:
            broker._fan_out(grant)
            version = sub.access_version  # a database read starts here, seeing the grant ...
            broker._fan_out(revoke)  # ... and the revocation is applied before the read is stored
            stale_stored = broker.set_patients(sub, {str(patient)}, version)
            after_stale = set(sub.patient_ids)
            fresh_stored = broker.set_patients(sub, set(), sub.access_version)  # the re-read
            return stale_stored, after_stale, fresh_stored, set(sub.patient_ids)

    stale_stored, after_stale, fresh_stored, final = asyncio.run(run())
    assert stale_stored is False and after_stale == set()
    assert fresh_stored is True and final == set()


def test_stream_ends_when_the_session_ends(api: Api, client: TestClient) -> None:
    ph, user = _auth(api, "p@example.org")
    from app.api.v1 import stream as stream_mod
    from app.db.session import get_sessionmaker
    from app.services.auth_service import revoke_all_user_sessions

    def sign_out_everywhere() -> None:
        with get_sessionmaker()() as s:
            revoke_all_user_sessions(s, uuid.UUID(user["id"]), "test")
            s.commit()

    old = stream_mod.RECHECK_S
    stream_mod.RECHECK_S = 0.5
    try:
        events = _collect(client, ph, 5.0, sign_out_everywhere)
    finally:
        stream_mod.RECHECK_S = old
    assert events[-1] == ("bye", {"reason": "session_ended"})


# ------------------------------------------------------------------ care centre


def test_care_overview_lists_only_shared_patients_and_is_audited(api: Api, client: TestClient, db: Session) -> None:
    ph, patient = _auth(api, "p@example.org")
    p2h, _ = _auth(api, "p2@example.org")
    doc_h, _ = _auth(api, "doc@example.org", "healthcare_professional")
    _share(client, ph, "doc@example.org", "healthcare_professional")
    _reading(client, ph, 150)
    _reading(client, p2h, 150)
    ov = client.get("/api/v1/care/overview", headers=doc_h).json()
    assert [p["patient_id"] for p in ov["patients"]] == [patient["id"]]
    row = ov["patients"][0]
    assert row["relationship"] == "healthcare_professional" and row["can_write"] is True
    assert row["out_of_range_24h"] == {"Heart rate": 1} and row["priority"] == 2 and row["unread_notifications"] == 1
    assert any("outside thresholds" in a for a in row["attention"])
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "care.overview.view")) == 1
    own = client.get("/api/v1/care/overview", headers=ph).json()["patients"]
    assert len(own) == 1 and own[0]["relationship"] is None
    stranger_h, _ = _auth(api, "s@example.org", "caregiver")
    assert client.get("/api/v1/care/overview", headers=stranger_h).json()["patients"] == []


# ------------------------------------------------------------------ assistant: document scoping


def test_assistant_answers_only_from_documents_the_user_may_open(api: Api, client: TestClient) -> None:
    from app.rag import llm as llm_mod
    from app.tests.pdf_fixtures import make_pdf

    llm_mod.set_fake_responder(
        lambda p: (
            "SOURCE FACTS:\n- A resting heart rate between 55 and 85 beats per minute "
            "was considered typical in the programme [S1]\nEXPLANATION:\nTypical band."
        )
    )
    try:
        ph, _ = _auth(api, "p@example.org")
        assert (
            client.patch(
                "/api/v1/users/me", headers=ph, json={"patient_profile": {"consent_ai_processing": True}}
            ).status_code
            == 200
        )
        oh, _ = _auth(api, "o@example.org")
        _consent(client, oh)
        mine = client.post(
            "/api/v1/documents/upload",
            headers=ph,
            files={"file": ("a.pdf", make_pdf(), "application/pdf")},
            data={"title": "Mine", "category": "medical_report"},
        ).json()
        theirs = client.post(
            "/api/v1/documents/upload",
            headers=oh,
            files={"file": ("b.pdf", make_pdf(), "application/pdf")},
            data={"title": "Theirs", "category": "medical_report"},
        ).json()
        q = "What resting heart rate was considered typical?"
        ok = client.post(
            "/api/v1/agents/run", headers=ph, json={"request": q, "options": {"document_ids": [mine["id"]]}}
        ).json()
        assert ok["intent"] == "document_question" and ok["route"] == ["document"]
        ans = next(s for s in ok["result"]["sections"] if s["id"] == "document")["answer"]
        assert ans["mode"] == "generated" and {s["document_id"] for s in ans["sources"]} == {mine["id"]}
        no = client.post(
            "/api/v1/agents/run", headers=ph, json={"request": q, "options": {"document_ids": [theirs["id"]]}}
        ).json()
        sec = next(s for s in no["result"]["sections"] if s["id"] == "document")
        assert sec["status"] == "insufficient_evidence" and sec["answer"]["sources"] == []
    finally:
        llm_mod.set_fake_responder(lambda prompt: "INSUFFICIENT_EVIDENCE")


def test_account_deletion_erases_notifications(api: Api, client: TestClient, db: Session) -> None:
    ph, _ = _auth(api, "p@example.org")
    _reading(client, ph, 150)
    assert db.scalar(select(func.count()).select_from(Notification)) == 1
    r = client.request(
        "DELETE", "/api/v1/users/me", headers=ph, json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"}
    )
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Notification)) == 0


def test_broker_fan_out_filters_by_audience() -> None:
    import asyncio

    async def run() -> list[dict[str, Any]]:
        uid = uuid.uuid4()
        async with broker.subscribe(uid) as sub:
            sub.patient_ids = {"p1"}
            for ev in (
                {"type": "a", "users": [str(uid)]},
                {"type": "b", "patient_id": "p1"},
                {"type": "c", "patient_id": "p2"},
                {"type": "d", "users": ["someone"], "patient_id": "p1"},
            ):
                broker._fan_out(ev)
            await asyncio.sleep(0.05)
            out = []
            while not sub.queue.empty():
                out.append(sub.queue.get_nowait())
            return out

    got = asyncio.run(run())
    assert [e["type"] for e in got] == ["a", "b"]
