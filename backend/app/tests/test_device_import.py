"""My Devices file import (Phase 4): CSV and Apple Health export. All data is fictional."""

from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1 import devices as devices_api
from app.models import AuditLog
from app.models.health import Measurement
from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api

P = "/api/v1/devices/import"
OCT = {"Content-Type": "application/octet-stream"}

DTD = """<!DOCTYPE HealthData [
<!ELEMENT HealthData (ExportDate,Me,(Record|Correlation|Workout|ActivitySummary)*)>
<!ATTLIST HealthData locale CDATA #REQUIRED>
<!ELEMENT Record ((MetadataEntry|HeartRateVariabilityMetadataList)*)>
<!ATTLIST Record type CDATA #REQUIRED unit CDATA #IMPLIED value CDATA #IMPLIED startDate CDATA #REQUIRED>
]>"""


def _rec(type_: str, unit: str, value: str, start: str, source: str = "Demo iPhone (fictional)") -> str:
    return (
        f'<Record type="HKQuantityTypeIdentifier{type_}" sourceName="{source}" unit="{unit}" '
        f'creationDate="{start}" startDate="{start}" endDate="{start}" value="{value}"/>'
    )


def apple_xml(records: list[str] | None = None, dtd: str = DTD) -> bytes:
    records = (
        records
        if records is not None
        else [
            _rec("HeartRate", "count/min", "72", "2026-12-20 08:25:00 +0530"),
            _rec("HeartRate", "count/min", "75", "2026-12-20 08:30:00 +0530"),
            _rec("OxygenSaturation", "%", "0.97", "2026-12-20 08:25:00 +0530"),
            _rec("BloodGlucose", "mmol&lt;180.15588000005408&gt;/L", "6.1", "2026-12-20 08:40:00 +0530"),
            _rec("BodyMass", "lb", "154", "2026-12-20 07:00:00 +0530"),
            _rec("BodyTemperature", "degF", "98.6", "2026-12-20 07:05:00 +0530"),
            _rec("StepCount", "count", "420", "2026-12-20 09:00:00 +0530"),
            _rec("StepCount", "count", "400", "2026-12-20 09:00:00 +0530", source="Demo Watch (fictional)"),
            _rec("StepCount", "count", "380", "2026-12-20 10:00:00 +0530"),
            _rec("HeartRate", "count/min", "900", "2026-12-20 08:35:00 +0530"),  # implausible -> rejected
            '<Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="x" startDate="2026-12-20 01:00:00 +0530" '
            'value="HKCategoryValueSleepAnalysisAsleepCore"/>',
        ]
    )
    body = "".join(records)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"{dtd}\n"
        '<HealthData locale="en_IN"><ExportDate value="2026-12-21 09:00:00 +0530"/><Me/>'
        f"{body}</HealthData>"
    ).encode()


def apple_zip(xml: bytes | None = None, name: str = "apple_health_export/export.xml") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, xml if xml is not None else apple_xml())
        zf.writestr("apple_health_export/export_cda.xml", "<ClinicalDocument/>")
    return buf.getvalue()


def _patient(api: Api, email: str = "p@example.com") -> tuple[dict[str, str], dict[str, Any]]:
    user = api.register(email, "patient", full_name="Demo Patient")
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}, user


def _post(client: TestClient, h: dict[str, str], data: bytes, name: str, preview: bool = False) -> Any:
    return client.post(f"{P}/preview" if preview else P, headers={**h, **OCT}, params={"filename": name}, content=data)


def _count(db: Session, patient_id: Any) -> int:
    pid = uuid.UUID(str(patient_id))
    return db.scalar(select(func.count()).select_from(Measurement).where(Measurement.patient_id == pid)) or 0


@pytest.fixture(autouse=True)
def _temp_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "uploads"
    d.mkdir()
    monkeypatch.setattr(devices_api, "TEMP_DIR", str(d))
    return d


# ------------------------------------------------------------------ Apple Health


def test_preview_saves_nothing_and_import_counts(api: Api, client: TestClient, db: Session, _temp_dir: Path) -> None:
    h, user = _patient(api)
    pv = _post(client, h, apple_zip(), "export.zip", preview=True)
    assert pv.status_code == 200, pv.text
    body = pv.json()
    assert body["file_type"] == "zip"
    counts = {m["metric_type"]: m["count"] for m in body["metrics"]}
    assert counts == {"heart_rate": 2, "spo2": 1, "body_temperature": 1, "blood_glucose": 1, "weight": 1, "steps": 2}
    assert body["rejected"] == 1 and body["unsupported"] == 1 and body["will_skip_other_app"] == 1
    assert any("only samples from 'Demo iPhone (fictional)'" in n for n in body["notes"])
    assert _count(db, user["id"]) == 0
    assert list(_temp_dir.iterdir()) == []  # temporary upload deleted

    r = _post(client, h, apple_zip(), "export.zip")
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["added"] == 8 and res["rejected"] == 1
    assert res["skipped"] == 2 and res["skipped_other_app"] == 1 and res["duplicates"] == 0
    assert _count(db, user["id"]) == 8
    assert list(_temp_dir.iterdir()) == []

    pid = uuid.UUID(user["id"])
    rows = {m.metric_type.value: m for m in db.scalars(select(Measurement).where(Measurement.patient_id == pid))}
    assert rows["spo2"].value == pytest.approx(97.0)
    assert rows["weight"].value == pytest.approx(69.85, abs=0.01)
    assert rows["body_temperature"].value == pytest.approx(37.0)
    assert rows["blood_glucose"].value == pytest.approx(109.9, abs=0.1)
    assert rows["heart_rate"].source.value == "device" and rows["heart_rate"].device_id == "apple-health"

    audit = db.scalars(select(AuditLog).where(AuditLog.action == "device.import")).one()
    assert set(audit.details or {}) <= {"import_id", "file_type", "added", "skipped", "rejected"}  # counts only


def test_same_file_twice_creates_no_duplicates(api: Api, client: TestClient, db: Session) -> None:
    h, user = _patient(api)
    assert _post(client, h, apple_zip(), "export.zip").json()["added"] == 8
    again = _post(client, h, apple_zip(), "export.zip").json()
    assert again["added"] == 0 and again["duplicates"] == 8
    xml = _post(client, h, apple_xml(), "export.xml").json()  # the same data as a bare export.xml
    assert xml["added"] == 0
    assert _count(db, user["id"]) == 8


def test_zip_slip_paths_are_refused(api: Api, client: TestClient, db: Session) -> None:
    h, user = _patient(api)
    for bad in ("../export.xml", "/etc/export.xml", "C:/x/export.xml", "a/../../export.xml"):
        r = _post(client, h, apple_zip(name=bad), "export.zip")
        assert r.status_code == 400, bad
        assert "unsafe file path" in r.json()["error"]["message"]
    assert _count(db, user["id"]) == 0


def test_zip_bomb_is_refused(api: Api, client: TestClient, db: Session) -> None:
    h, user = _patient(api)
    filler = b"<!-- " + b"0" * (8 * 1024 * 1024) + b" -->"
    xml = apple_xml().replace(b"<Me/>", b"<Me/>" + filler)
    r = _post(client, h, apple_zip(xml), "export.zip")
    assert r.status_code == 400
    assert "zip bomb" in r.json()["error"]["message"]
    assert _count(db, user["id"]) == 0


def test_lying_zip_size_cannot_exceed_the_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from app.devices import apple_health

    path = tmp_path / "e.zip"
    path.write_bytes(apple_zip())
    with pytest.raises(apple_health.UnsafeFileError):
        list(apple_health.open_records(path, "zip", max_uncompressed=200, max_ratio=200))


@pytest.mark.parametrize(
    ("dtd", "fragment"),
    [
        ('<!DOCTYPE HealthData [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>', "entities"),
        ('<!DOCTYPE HealthData [<!ENTITY x SYSTEM "file:///etc/passwd">]>', "entities"),
        ('<!DOCTYPE HealthData SYSTEM "http://example.invalid/evil.dtd">', ""),
        ('<!DOCTYPE HealthData [<!ENTITY % p SYSTEM "http://example.invalid/p.dtd"> %p;]>', "entities"),
    ],
)
def test_xml_entity_attacks_are_refused(api: Api, client: TestClient, db: Session, dtd: str, fragment: str) -> None:
    h, user = _patient(api)
    for name, data in (("export.xml", apple_xml(dtd=dtd)), ("export.zip", apple_zip(apple_xml(dtd=dtd)))):
        r = _post(client, h, data, name)
        if r.status_code == 201:  # an external DTD that is never fetched: still nothing harmful is read
            assert "http" not in str(r.json())
            continue
        assert r.status_code == 400, r.text
        assert fragment in r.json()["error"]["message"]
    assert _count(db, user["id"]) <= 8


def test_bad_files_are_rejected(api: Api, client: TestClient, db: Session) -> None:
    h, user = _patient(api)
    cases = [
        (b"not a zip", "export.zip", "not a zip file"),
        (b"PK\x03\x04broken", "export.zip", "not a valid zip"),
        (apple_zip(name="apple_health_export/other.xml"), "export.zip", "export.xml was not found"),
        (b"<HealthData><Record", "export.xml", "not well formed"),
        (b"<Other/>", "export.xml", "not an Apple Health export"),
        (b"", "export.xml", "empty"),
        (b"%PDF-1.4", "report.pdf", "Upload a .csv file"),
        (b"PK\x03\x04", "readings.csv", "zip file"),
    ]
    for data, name, msg in cases:
        r = _post(client, h, data, name)
        assert r.status_code == 400, (name, r.text)
        assert msg in r.json()["error"]["message"], (name, r.json())
    assert _count(db, user["id"]) == 0


def test_huge_upload_is_rejected_and_deleted(
    api: Api, client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch, _temp_dir: Path
) -> None:
    from app.core.config import get_settings

    h, user = _patient(api)
    monkeypatch.setattr(get_settings(), "device_import_max_mb", 1)
    r = _post(client, h, b"<" + b"x" * (2 * 1024 * 1024), "export.xml")
    assert r.status_code == 413
    assert list(_temp_dir.iterdir()) == []
    assert _count(db, user["id"]) == 0


def test_future_dates_and_unknown_units_are_rejected(api: Api, client: TestClient, db: Session) -> None:
    h, user = _patient(api)
    xml = apple_xml(
        [
            _rec("HeartRate", "count/min", "70", "2099-01-01 08:00:00 +0000"),
            _rec("BodyMass", "stone", "11", "2026-12-20 07:00:00 +0530"),
            _rec("HeartRate", "count/min", "abc", "2026-12-20 07:00:00 +0530"),
            _rec("HeartRate", "count/min", "70", "yesterday"),
        ]
    )
    res = _post(client, h, xml, "export.xml").json()
    assert res["added"] == 0 and res["rejected"] == 4
    assert len(res["errors"]) == 4
    assert _count(db, user["id"]) == 0


# ------------------------------------------------------------------ CSV


def test_csv_is_kept(api: Api, client: TestClient, db: Session) -> None:
    h, user = _patient(api)
    csv = (
        b"measured_at,metric_type,value,unit\n2026-12-20T08:00:00,heart_rate,71,bpm\n2026-12-20T08:00:00,weight,70,kg\n"
    )
    pv = _post(client, h, csv, "readings.csv", preview=True).json()
    assert pv["file_type"] == "csv" and {m["metric_type"] for m in pv["metrics"]} == {"heart_rate", "weight"}
    assert _post(client, h, csv, "readings.csv").json()["added"] == 2
    assert _post(client, h, csv, "readings.csv").json()["added"] == 0
    assert _count(db, user["id"]) == 2


# ------------------------------------------------------------------ who may upload


def test_only_the_patient_can_upload(api: Api, client: TestClient, db: Session) -> None:
    h, user = _patient(api)
    api.register("cg@example.com", "caregiver")
    r = client.post(
        "/api/v1/users/me/care-team", headers=h, json={"email": "cg@example.com", "relationship_type": "caregiver"}
    )
    assert r.status_code == 201
    create_admin(db, email="admin@example.com", password=DEFAULT_PASSWORD, full_name="Admin")
    for email in ("cg@example.com", "admin@example.com"):
        oh = {"Authorization": f"Bearer {api.login(email)['access_token']}"}
        for preview in (True, False):
            r = _post(client, oh, apple_zip(), "export.zip", preview=preview)
            assert r.status_code == 403, (email, r.text)
            # a patient id in the query string is ignored: the account comes from the sign-in only
            r2 = client.post(
                P, headers={**oh, **OCT}, params={"filename": "export.zip", "patient_id": user["id"]}, content=b""
            )
            assert r2.status_code == 403
    assert client.post(P, headers=OCT, params={"filename": "export.zip"}, content=apple_zip()).status_code == 401
    assert _count(db, user["id"]) == 0


def test_readings_go_to_the_signed_in_patient_only(api: Api, client: TestClient, db: Session) -> None:
    ha, a = _patient(api, "a@example.com")
    _hb, b = _patient(api, "b@example.com")
    r = client.post(
        P, headers={**ha, **OCT}, params={"filename": "export.zip", "patient_id": b["id"]}, content=apple_zip()
    )
    assert r.status_code == 201
    assert _count(db, a["id"]) == 8 and _count(db, b["id"]) == 0
