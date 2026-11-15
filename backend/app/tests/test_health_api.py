"""API tests for health monitoring: writes, access control, CSV import, trends, thresholds, simulation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Measurement
from app.tests.conftest import DEFAULT_PASSWORD, Api

H = "/api/v1/health"


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _auth(api: Api, email: str, role: str = "patient") -> tuple[dict[str, str], dict[str, Any]]:
    user = api.register(email, role)
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}, user


def _grant(client: TestClient, patient_h: dict[str, str], email: str, rel: str) -> None:
    r = client.post("/api/v1/users/me/care-team", headers=patient_h, json={"email": email, "relationship_type": rel})
    assert r.status_code == 201, r.text


# ------------------------------------------------------------------ create / list


def test_patient_records_and_lists_measurements(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    t = _now() - timedelta(hours=1)
    r = client.post(
        f"{H}/measurements",
        headers=h,
        json={"metric_type": "body_temperature", "value": 99.5, "unit": "°F", "measured_at": _iso(t)},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["unit"] == "°C" and abs(body["value"] - 37.5) < 0.01
    assert body["source"] == "manual" and body["source_label"] == "Entered by a person"

    page = client.get(f"{H}/measurements", headers=h, params={"metric_type": "body_temperature"}).json()
    assert page["total"] == 1 and page["items"][0]["id"] == body["id"]


def test_validation_errors(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    t = _iso(_now())
    cases = [
        ({"metric_type": "heart_rate", "value": 900, "measured_at": t}, 400),  # implausible
        ({"metric_type": "heart_rate", "value": 70, "unit": "kg", "measured_at": t}, 400),  # bad unit
        ({"metric_type": "heart_rate", "value": 70, "measured_at": "2026-01-01T08:00:00"}, 422),  # no offset
        ({"metric_type": "heart_rate", "value": 70, "measured_at": _iso(_now() + timedelta(days=1))}, 422),
        ({"metric_type": "mood", "value": 3, "measured_at": t}, 422),
        ({"metric_type": "heart_rate", "value": 70, "measured_at": t, "source": "simulated"}, 422),
        ({"metric_type": "heart_rate", "value": 70, "measured_at": t, "source": "model_estimate"}, 422),
    ]
    for body, code in cases:
        assert client.post(f"{H}/measurements", headers=h, json=body).status_code == code, body


def test_duplicate_reading_conflicts(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    body = {"metric_type": "heart_rate", "value": 70, "measured_at": _iso(_now())}
    assert client.post(f"{H}/measurements", headers=h, json=body).status_code == 201
    assert client.post(f"{H}/measurements", headers=h, json=body).status_code == 409


def test_non_patient_must_name_patient(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "c@example.org", "caregiver")
    r = client.get(f"{H}/measurements", headers=h)
    assert r.status_code == 400 and "patient_id" in r.json()["error"]["message"]


# ------------------------------------------------------------------ access control


def test_care_team_access_rules(api: Api, client: TestClient, db: Session) -> None:
    ph, patient = _auth(api, "pat@example.org")
    ch, _ = _auth(api, "cg@example.org", "caregiver")
    dh, _ = _auth(api, "doc@example.org", "healthcare_professional")
    oh, _ = _auth(api, "other@example.org", "caregiver")
    qh, other_patient = _auth(api, "pat2@example.org")
    pid = {"patient_id": patient["id"]}
    reading = {"metric_type": "heart_rate", "value": 66, "measured_at": _iso(_now())}

    # No relationship yet: members cannot see the patient.
    assert client.get(f"{H}/measurements", headers=ch, params=pid).status_code == 404
    _grant(client, ph, "cg@example.org", "caregiver")
    _grant(client, ph, "doc@example.org", "healthcare_professional")

    # Caregiver: read yes, write no.
    assert client.get(f"{H}/measurements", headers=ch, params=pid).status_code == 200
    assert client.get(f"{H}/trends", headers=ch, params={**pid, "metric_type": "heart_rate"}).status_code == 200
    assert client.post(f"{H}/measurements", headers=ch, params=pid, json=reading).status_code == 404
    # Professional: read and write.
    r = client.post(f"{H}/measurements", headers=dh, params=pid, json=reading)
    assert r.status_code == 201 and r.json()["recorded_by_id"] != patient["id"]
    # Unrelated caregiver and another patient: blocked.
    assert client.get(f"{H}/measurements", headers=oh, params=pid).status_code == 404
    assert client.get(f"{H}/measurements", headers=qh, params=pid).status_code == 403
    # A patient cannot write into someone else's record via patient_id.
    assert (
        client.post(
            f"{H}/measurements", headers=ph, params={"patient_id": other_patient["id"]}, json=reading
        ).status_code
        == 403
    )

    # Reads by others are audited; the patient's own reads are not.
    views = db.scalars(select(AuditLog).where(AuditLog.action == "measurement.view")).all()
    assert views and all(v.actor_id is not None and str(v.actor_id) != patient["id"] for v in views)
    assert all("66" not in str(v.details) for v in db.scalars(select(AuditLog)))


def test_delete_rules(api: Api, client: TestClient) -> None:
    ph, patient = _auth(api, "pat@example.org")
    dh, _ = _auth(api, "doc@example.org", "healthcare_professional")
    _grant(client, ph, "doc@example.org", "healthcare_professional")
    pid = {"patient_id": patient["id"]}
    own = client.post(
        f"{H}/measurements", headers=ph, json={"metric_type": "weight", "value": 70, "measured_at": _iso(_now())}
    ).json()
    by_doc = client.post(
        f"{H}/measurements",
        headers=dh,
        params=pid,
        json={"metric_type": "weight", "value": 71, "measured_at": _iso(_now() - timedelta(hours=2))},
    ).json()
    assert client.delete(f"{H}/measurements/{own['id']}", headers=dh).status_code == 403
    assert client.delete(f"{H}/measurements/{by_doc['id']}", headers=dh).status_code == 200
    assert client.delete(f"{H}/measurements/{own['id']}", headers=ph).status_code == 200
    assert client.get(f"{H}/measurements", headers=ph).json()["total"] == 0


# ------------------------------------------------------------------ batch / CSV


def test_device_batch_ingestion(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    t0 = _now() - timedelta(hours=3)
    items = [
        {"metric_type": "heart_rate", "value": 60 + i, "measured_at": _iso(t0 + timedelta(minutes=i))} for i in range(5)
    ]
    items.append({"metric_type": "heart_rate", "value": 999, "measured_at": _iso(t0)})
    r = client.post(f"{H}/measurements/batch", headers=h, json={"device_id": "watch-1", "measurements": items})
    assert r.status_code == 201, r.text
    assert r.json() == {"created": 5, "duplicates": 0, "rejected": 1, "errors": [r.json()["errors"][0]]}
    assert r.json()["errors"][0]["index"] == 5
    # Re-sending is idempotent.
    r2 = client.post(f"{H}/measurements/batch", headers=h, json={"device_id": "watch-1", "measurements": items[:5]})
    assert r2.json()["created"] == 0 and r2.json()["duplicates"] == 5
    listed = client.get(f"{H}/measurements", headers=h).json()["items"]
    assert {m["source"] for m in listed} == {"device"} and listed[0]["device_id"] == "watch-1"


def test_simulated_device_feed_is_labelled_simulated(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    r = client.post(
        f"{H}/measurements/batch",
        headers=h,
        json={
            "device_id": "sim-iot",
            "source": "simulated_device",
            "measurements": [{"metric_type": "spo2", "value": 97, "measured_at": _iso(_now())}],
        },
    )
    assert r.status_code == 201
    item = client.get(f"{H}/measurements", headers=h).json()["items"][0]
    assert item["source"] == "simulated" and item["source_label"] == "Simulated demonstration data"


def _upload(client: TestClient, h: dict[str, str], content: str, name: str = "data.csv", **params: Any):  # type: ignore[no-untyped-def]
    return client.post(
        f"{H}/measurements/import",
        headers=h,
        params=params,
        files={"file": (name, content.encode(), "text/csv")},
        data={"source": "device"},
    )


def test_csv_import_end_to_end(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    day = (_now() - timedelta(days=1)).strftime("%Y-%m-%d")
    csv = (
        "measured_at,metric_type,value,unit\n"
        f"{day}T08:00:00Z,heart_rate,71,bpm\n"
        f"{day}T08:00:00Z,weight,160,lb\n"
        f"{day}T09:00:00Z,heart_rate,oops,bpm\n"
        f"{day}T08:00:00Z,heart_rate,71,bpm\n"  # duplicate within the file
    )
    r = _upload(client, h, csv)
    assert r.status_code == 201, r.text
    rep = r.json()
    assert (rep["rows_total"], rep["rows_imported"], rep["rows_duplicate"], rep["rows_rejected"]) == (4, 2, 1, 1)
    assert rep["errors"] == [{"row": 4, "error": "value is not a number"}]
    # Same file again: everything is a duplicate.
    rep2 = _upload(client, h, csv).json()
    assert rep2["rows_imported"] == 0 and rep2["rows_duplicate"] == 3
    imports = client.get(f"{H}/imports", headers=h).json()
    assert len(imports) == 2
    weights = client.get(f"{H}/measurements", headers=h, params={"metric_type": "weight"}).json()["items"]
    assert abs(weights[0]["value"] - 72.57) < 0.01 and weights[0]["import_id"] == rep["id"]


def test_csv_import_rejections(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    assert _upload(client, h, "a,b\n1,2\n").status_code == 400
    assert _upload(client, h, "measured_at,metric_type,value\n", name="x.txt").status_code == 400
    big = "measured_at,metric_type,value\n" + "x" * (5 * 1024 * 1024)
    r = _upload(client, h, big)
    assert r.status_code == 400 and "5 MB" in r.json()["error"]["message"]


def test_import_template_downloads(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    r = client.get(f"{H}/measurements/import/template", headers=h)
    assert r.status_code == 200 and r.text.startswith("measured_at,metric_type,value")
    # The template itself must import cleanly.
    rep = _upload(client, h, r.text).json()
    assert rep["rows_rejected"] == 0 and rep["rows_imported"] == 5


# ------------------------------------------------------------------ trends / overview / thresholds


def test_trends_aggregate_and_compare(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")  # timezone UTC by default
    today = _now().replace(hour=0, minute=0, second=0)
    readings = []
    # Past days only (d >= 1) so the test does not depend on the current time of day.
    # Days 1-6 fall in the current 7-day window, days 7-13 in the previous one.
    for d in range(1, 14):
        day = today - timedelta(days=d)
        base = 80 if d < 7 else 70
        readings += [
            {"metric_type": "heart_rate", "value": base - 5, "measured_at": _iso(day + timedelta(hours=1))},
            {"metric_type": "heart_rate", "value": base + 5, "measured_at": _iso(day + timedelta(hours=2))},
        ]
    yesterday = today - timedelta(days=1)
    readings.append({"metric_type": "heart_rate", "value": 130, "measured_at": _iso(yesterday + timedelta(hours=3))})
    client.post(f"{H}/measurements/batch", headers=h, json={"device_id": "w", "measurements": readings})

    t = client.get(f"{H}/trends", headers=h, params={"metric_type": "heart_rate", "days": 7}).json()
    assert len(t["daily"]) == 7 and t["timezone"] == "UTC"
    assert t["metric"]["unit"] == "bpm" and t["metric"]["aggregation"] == "mean"
    assert t["previous_period_mean"] == 70.0
    assert t["summary"]["mean"] > 80 and t["change_percent"] > 14
    assert t["readings_above_high"] >= 1 and t["thresholds"]["is_default"] is True
    assert t["source_counts"] == {"device": t["summary"]["count"]}
    assert t["includes_simulated"] is False and "not a diagnosis" in t["notice"]
    assert t["latest"]["source_label"] == "Measured by device"


def test_thresholds_custom_and_reset(api: Api, client: TestClient) -> None:
    ph, patient = _auth(api, "pat@example.org")
    ch, _ = _auth(api, "cg@example.org", "caregiver")
    _grant(client, ph, "cg@example.org", "caregiver")
    r = client.put(f"{H}/thresholds", headers=ph, json={"metric_type": "heart_rate", "low": 45, "high": 95})
    assert r.status_code == 200 and r.json()["is_default"] is False
    assert (
        client.put(
            f"{H}/thresholds", headers=ph, json={"metric_type": "heart_rate", "low": 100, "high": 90}
        ).status_code
        == 422
    )
    assert (
        client.put(f"{H}/thresholds", headers=ph, json={"metric_type": "heart_rate", "low": 5, "high": 90}).status_code
        == 400
    )
    # caregiver can read but not change
    pid = {"patient_id": patient["id"]}
    hr = next(
        t for t in client.get(f"{H}/thresholds", headers=ch, params=pid).json() if t["metric_type"] == "heart_rate"
    )
    assert (hr["low"], hr["high"]) == (45, 95)
    assert (
        client.put(f"{H}/thresholds", headers=ch, params=pid, json={"metric_type": "heart_rate", "low": 1}).status_code
        == 404
    )
    reset = client.delete(f"{H}/thresholds/heart_rate", headers=ph).json()
    assert reset["is_default"] is True and reset["high"] == 110


def test_overview_lists_every_metric(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    client.post(f"{H}/measurements", headers=h, json={"metric_type": "spo2", "value": 89, "measured_at": _iso(_now())})
    o = client.get(f"{H}/overview", headers=h).json()
    assert len(o["items"]) == 11
    spo2 = next(i for i in o["items"] if i["metric"]["type"] == "spo2")
    assert spo2["latest"]["value"] == 89 and spo2["out_of_range_latest"] is True
    assert len(spo2["sparkline"]) == 7 and spo2["sparkline"][-1] == 89


# ------------------------------------------------------------------ simulation / privacy


def test_simulation_is_labelled_and_replaceable(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _auth(api, "p@example.org")
    client.post(
        f"{H}/measurements",
        headers=h,
        json={"metric_type": "weight", "value": 70, "measured_at": _iso(_now() - timedelta(days=40))},
    )
    r = client.post(f"{H}/simulate", headers=h, json={"days": 14, "seed": 3})
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["created"] > 500 and res["replaced"] == 0 and "simulated" in res["notice"].lower()
    assert res["injected_episode_start"] is not None

    t = client.get(f"{H}/trends", headers=h, params={"metric_type": "heart_rate", "days": 14}).json()
    assert t["includes_simulated"] is True and "simulated" in t["notice"].lower()
    assert set(t["source_counts"]) == {"simulated"}

    again = client.post(f"{H}/simulate", headers=h, json={"days": 14, "seed": 3}).json()
    assert again["replaced"] == res["created"] and again["created"] == res["created"]

    assert client.delete(f"{H}/simulate", headers=h).status_code == 200
    remaining = db.scalars(select(Measurement)).all()
    assert len(remaining) == 1 and remaining[0].source.value == "manual"  # real data untouched


def test_only_patients_can_simulate(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "c@example.org", "caregiver")
    assert client.post(f"{H}/simulate", headers=h, json={"days": 7}).status_code == 403


def test_export_and_erasure_include_measurements(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _auth(api, "p@example.org")
    client.post(
        f"{H}/measurements", headers=h, json={"metric_type": "heart_rate", "value": 70, "measured_at": _iso(_now())}
    )
    export = client.get("/api/v1/users/me/export", headers=h).json()
    assert export["measurements"][0]["value"] == 70
    client.request("DELETE", "/api/v1/users/me", headers=h, json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"})
    assert db.scalars(select(Measurement)).all() == []


def test_accessible_patients_list(api: Api, client: TestClient) -> None:
    ph, patient = _auth(api, "pat@example.org")
    ch, _ = _auth(api, "cg@example.org", "caregiver")
    assert client.get("/api/v1/patients", headers=ch).json() == []
    _grant(client, ph, "cg@example.org", "caregiver")
    assert [p["id"] for p in client.get("/api/v1/patients", headers=ch).json()] == [patient["id"]]
    assert [p["id"] for p in client.get("/api/v1/patients", headers=ph).json()] == [patient["id"]]
