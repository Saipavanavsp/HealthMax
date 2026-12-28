"""Linked devices (Phase 5): per-device keys that can only add readings for their owner. Fictional data only."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, LinkedDevice
from app.models.health import Measurement
from app.services.auth_service import create_admin
from app.services.device_link_service import hash_key
from app.tests.conftest import DEFAULT_PASSWORD, Api

L = "/api/v1/devices/linked"
INGEST = "/api/v1/devices/ingest"


def _patient(api: Api, email: str) -> tuple[dict[str, str], dict[str, Any]]:
    user = api.register(email, "patient", full_name="Demo Patient")
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}, user


def _link(client: TestClient, h: dict[str, str], name: str = "Demo watch") -> dict[str, Any]:
    r = client.post(L, headers=h, json={"name": name})
    assert r.status_code == 201, r.text
    return dict(r.json())


def _send(client: TestClient, key: str, value: float = 72, at: str = "2026-12-20T03:00:00Z", **extra: Any) -> Any:
    body = {
        "source": "simulated_device",
        "measurements": [{"metric_type": "heart_rate", "value": value, "measured_at": at}],
    }
    return client.post(INGEST, headers={"X-Device-Key": key}, json={**body, **extra})


def _count(db: Session, patient_id: Any) -> int:
    pid = uuid.UUID(str(patient_id))
    return db.scalar(select(func.count()).select_from(Measurement).where(Measurement.patient_id == pid)) or 0


def test_key_is_shown_once_and_only_its_hash_is_stored(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    created = _link(client, h)
    key = created["key"]
    assert key.startswith("hmd_") and len(key) >= 40
    row = db.get(LinkedDevice, uuid.UUID(created["device"]["id"]))
    assert row is not None and row.key_hash == hash_key(key) and key not in row.key_hash
    listed = client.get(L, headers=h).json()
    assert len(listed) == 1 and "key" not in listed[0] and "key_hash" not in listed[0]
    assert listed[0]["name"] == "Demo watch" and listed[0]["last_sync_at"] is None
    for a in db.scalars(select(AuditLog).where(AuditLog.action.like("device.%"))):
        assert key not in str(a.details)


def test_key_adds_readings_for_its_owner_and_records_last_sync(api: Api, client: TestClient, db: Session) -> None:
    h, a = _patient(api, "a@example.com")
    key = _link(client, h)["key"]
    r = _send(client, key)
    assert r.status_code == 201, r.text
    assert r.json()["created"] == 1
    assert _send(client, key).json() == {"created": 0, "duplicates": 1, "rejected": 0, "errors": []}  # safe retry
    m = db.scalars(select(Measurement).where(Measurement.patient_id == uuid.UUID(a["id"]))).one()
    assert m.source.value == "simulated" and m.device_id and m.device_id.startswith("linked:")
    dev = client.get(L, headers=h).json()[0]
    assert dev["last_sync_at"] is not None and dev["readings"] == 1


def test_key_cannot_read_edit_or_delete(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    key = _link(client, h)["key"]
    assert _send(client, key).status_code == 201
    mid = client.get("/api/v1/health/measurements", headers=h).json()["items"][0]["id"]
    for kh in ({"Authorization": f"Bearer {key}"}, {"X-Device-Key": key}):
        assert client.get("/api/v1/health/measurements", headers=kh).status_code == 401
        assert client.get("/api/v1/health/overview", headers=kh).status_code == 401
        assert client.get("/api/v1/users/me", headers=kh).status_code == 401
        assert client.delete(f"/api/v1/health/measurements/{mid}", headers=kh).status_code == 401
        assert client.get(L, headers=kh).status_code == 401
        assert client.post(L, headers=kh, json={"name": "x"}).status_code == 401
    assert client.get(INGEST, headers={"X-Device-Key": key}).status_code == 405  # only POST exists


def test_key_cannot_write_to_another_patient(api: Api, client: TestClient, db: Session) -> None:
    ha, a = _patient(api, "a@example.com")
    _hb, b = _patient(api, "b@example.com")
    key = _link(client, ha)["key"]
    r = client.post(
        INGEST,
        headers={"X-Device-Key": key},
        params={"patient_id": b["id"]},
        json={
            "patient_id": b["id"],
            "device_id": "spoofed",
            "measurements": [{"metric_type": "heart_rate", "value": 70, "measured_at": "2026-12-20T03:00:00Z"}],
        },
    )
    assert r.status_code == 201
    assert _count(db, a["id"]) == 1 and _count(db, b["id"]) == 0
    m = db.scalars(select(Measurement).where(Measurement.patient_id == uuid.UUID(a["id"]))).one()
    assert m.device_id != "spoofed"


def test_unlinked_key_stops_working_at_once_and_readings_are_deleted_only_when_asked(
    api: Api, client: TestClient, db: Session
) -> None:
    h, a = _patient(api, "a@example.com")
    created = _link(client, h)
    key, dev_id = created["key"], created["device"]["id"]
    assert _send(client, key).status_code == 201
    # deleting readings is refused while the device is still linked
    assert client.delete(f"{L}/{dev_id}/readings", headers=h).status_code == 409
    r = client.post(f"{L}/{dev_id}/unlink", headers=h)
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["readings"] == 1
    bad = _send(client, key, at="2026-12-20T04:00:00Z")
    assert bad.status_code == 401
    assert "unlinked" in bad.json()["error"]["message"]
    assert _count(db, a["id"]) == 1  # unlinking keeps the readings
    d = client.delete(f"{L}/{dev_id}/readings", headers=h)
    assert d.status_code == 200 and d.json() == {"deleted": 1}
    assert _count(db, a["id"]) == 0


def test_patient_b_cannot_see_use_or_unlink_a_device_of_a(api: Api, client: TestClient, db: Session) -> None:
    ha, _ = _patient(api, "a@example.com")
    hb, _ = _patient(api, "b@example.com")
    created = _link(client, ha)
    dev_id = created["device"]["id"]
    assert _send(client, created["key"]).status_code == 201
    assert client.get(L, headers=hb).json() == []
    assert client.post(f"{L}/{dev_id}/unlink", headers=hb).status_code == 404
    assert client.delete(f"{L}/{dev_id}/readings", headers=hb).status_code == 404
    assert client.get(L, headers=ha).json()[0]["active"] is True


def test_caregiver_and_admin_cannot_link_or_list(api: Api, client: TestClient, db: Session) -> None:
    ha, _ = _patient(api, "a@example.com")
    dev_id = _link(client, ha)["device"]["id"]
    api.register("cg@example.com", "caregiver")
    assert (
        client.post(
            "/api/v1/users/me/care-team", headers=ha, json={"email": "cg@example.com", "relationship_type": "caregiver"}
        ).status_code
        == 201
    )
    create_admin(db, email="admin@example.com", password=DEFAULT_PASSWORD, full_name="Admin")
    for email in ("cg@example.com", "admin@example.com"):
        oh = {"Authorization": f"Bearer {api.login(email)['access_token']}"}
        assert client.get(L, headers=oh).status_code == 403
        assert client.post(L, headers=oh, json={"name": "x"}).status_code == 403
        assert client.post(f"{L}/{dev_id}/unlink", headers=oh).status_code == 403


def test_bad_keys_and_invalid_batches(api: Api, client: TestClient, db: Session) -> None:
    h, a = _patient(api, "a@example.com")
    key = _link(client, h)["key"]
    for k in ("", "hmd_wrong", key + "x", "x" * 200, key[4:]):
        assert _send(client, k).status_code == 401
    assert client.post(INGEST, json={"measurements": []}).status_code in (401, 422)
    future = _send(client, key, at="2099-01-01T00:00:00Z")
    assert future.status_code == 422
    implausible = _send(client, key, value=900)
    assert implausible.status_code == 201 and implausible.json()["rejected"] == 1
    assert _count(db, a["id"]) == 0


def test_per_device_rate_limit(api: Api, client: TestClient, db: Session, monkeypatch: Any) -> None:
    from app.core.config import get_settings
    from app.services import device_link_service

    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(device_link_service, "INGEST_PER_MINUTE", 2)
    h, _ = _patient(api, "a@example.com")
    key = _link(client, h)["key"]
    assert _send(client, key, at="2026-12-20T03:00:00Z").status_code == 201
    assert _send(client, key, at="2026-12-20T03:01:00Z").status_code == 201
    r = _send(client, key, at="2026-12-20T03:02:00Z")
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_account_deletion_removes_devices_and_export_lists_them_without_keys(
    api: Api, client: TestClient, db: Session
) -> None:
    h, _ = _patient(api, "a@example.com")
    key = _link(client, h)["key"]
    export = client.get("/api/v1/users/me/export", headers=h)
    assert export.status_code == 200
    text = export.text
    assert "Demo watch" in text and key not in text and hash_key(key) not in text
    r = client.request(
        "DELETE", "/api/v1/users/me", headers=h, json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"}
    )
    assert r.status_code in (200, 204), r.text
    assert _send(client, key).status_code == 401
    assert db.scalar(select(func.count()).select_from(LinkedDevice)) == 0


def test_too_many_devices(api: Api, client: TestClient, db: Session, monkeypatch: Any) -> None:
    from app.services import device_link_service

    monkeypatch.setattr(device_link_service, "MAX_ACTIVE", 3)  # the link endpoint is also rate limited (10/min)
    h, _ = _patient(api, "a@example.com")
    first = _link(client, h, "Device 0")
    for i in (1, 2):
        _link(client, h, f"Device {i}")
    assert client.post(L, headers=h, json={"name": "one more"}).status_code == 409
    assert client.post(f"{L}/{first['device']['id']}/unlink", headers=h).status_code == 200
    _link(client, h, "Device 3")  # an unlinked device frees a place


def test_device_test_script_sends_simulated_readings(api: Api, client: TestClient, db: Session) -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "scripts" / "device" / "send_simulated_readings.py"
    if not path.exists():  # e.g. inside the backend-only container image
        import pytest

        pytest.skip("scripts/ is not part of this checkout")
    spec = importlib.util.spec_from_file_location("send_simulated_readings", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    h, a = _patient(api, "a@example.com")
    key = _link(client, h)["key"]
    batch = mod.readings(5, 1)
    r = client.post(INGEST, headers={"X-Device-Key": key}, json={"source": "simulated_device", "measurements": batch})
    assert r.status_code == 201, r.text
    assert r.json()["created"] == 15
    rows = db.scalars(select(Measurement).where(Measurement.patient_id == uuid.UUID(a["id"]))).all()
    assert {m.source.value for m in rows} == {"simulated"}
