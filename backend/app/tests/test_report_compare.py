"""Lab report vs device comparison (Phase 1: blood glucose). All data is fictional."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("pdfplumber", reason="pdfplumber unavailable in this environment")

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Notification, NotificationKind, ReportLabValue, ReportReview
from app.reports_compare.demo_pdf import Row, make_lab_report_pdf
from app.reports_compare.extract import extract
from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api

D = "/api/v1/documents"
TZ = "Asia/Kolkata"  # 08:15 local on 28/12/2026 = 02:45 UTC
SAMPLE_UTC = datetime(2026, 12, 28, 2, 45, tzinfo=UTC)


# ------------------------------------------------------------------ helpers


def _patient(api: Api, email: str, name: str = "Demo Patient") -> tuple[dict[str, str], dict[str, Any]]:
    user = api.register(email, "patient", full_name=name)
    h = {"Authorization": f"Bearer {api.login(email)['access_token']}"}
    r = api.client.patch(
        "/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True, "timezone": TZ}}
    )
    assert r.status_code == 200, r.text
    return h, user


def _report(
    client: TestClient,
    h: dict[str, str],
    rows: list[Row] | None = None,
    collected: str | None = "28/12/2026 08:15",
    report_id: str = "DEMO-0001",
) -> str:
    pdf = make_lab_report_pdf(
        "Fictional patient",
        collected,
        rows if rows is not None else [Row("Glucose (fasting, plasma)", "110", "mg/dL", "70 - 99")],
        report_id=report_id,
    )
    r = client.post(
        f"{D}/upload",
        headers=h,
        files={"file": (f"{report_id}.pdf", pdf, "application/pdf")},
        data={"title": f"Lab report {report_id}", "category": "medical_report", "visibility": "private"},
    )
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    assert client.get(f"{D}/{doc_id}", headers=h).json()["status"] == "completed"
    return str(doc_id)


def _reading(
    client: TestClient,
    h: dict[str, str],
    value: float,
    at: str,
    source: str = "device",
    unit: str = "mg/dL",
    patient_id: str | None = None,
) -> None:
    if source == "manual":
        body: dict[str, Any] = {"metric_type": "blood_glucose", "value": value, "unit": unit, "measured_at": at}
        if patient_id:
            body["patient_id"] = patient_id
        r = client.post("/api/v1/health/measurements", headers=h, json={**body, "source": "manual"})
    else:
        r = client.post(
            "/api/v1/health/measurements/batch",
            headers=h,
            json={
                "device_id": "demo-meter",
                "source": "simulated_device" if source == "simulated" else "device",
                "measurements": [{"metric_type": "blood_glucose", "value": value, "unit": unit, "measured_at": at}],
            },
        )
    assert r.status_code == 201, r.text


def _confirm(
    client: TestClient,
    h: dict[str, str],
    doc: str,
    value: float | None = 110,
    unit: str = "mg/dL",
    collected: str | None = "2026-12-28T08:15:00+05:30",
    demo: bool = False,
) -> Any:
    return client.put(
        f"{D}/{doc}/lab-review",
        headers=h,
        json={
            "collected_at": collected,
            "is_demo": demo,
            "values": [{"test_key": "blood_glucose", "value": value, "unit": unit}],
        },
    )


def _notes(db: Session, user_id: str | None = None) -> list[Notification]:
    db.expire_all()
    stmt = select(Notification).where(Notification.kind == NotificationKind.REPORT_COMPARISON)
    rows = list(db.scalars(stmt))
    return [n for n in rows if user_id is None or str(n.user_id) == user_id]


# ------------------------------------------------------------------ extraction (no LLM)


def _x(text: str) -> Any:
    return extract([(1, text)], ZoneInfo(TZ))


def test_extract_uses_sample_collection_time_in_patient_time_zone() -> None:
    r = _x("Printed: 29/12/2026 10:00 Sample collected: 28/12/2026 08:15 Reported: 28/12/2026 14:30 Glucose 110 mg/dL")
    assert r.collected_at == SAMPLE_UTC
    assert r.values[0].value == 110 and r.values[0].unit == "mg/dL"


def test_extract_reads_dd_mm_yyyy_and_never_swaps_day_and_month() -> None:
    assert _x("Sample collected: 03/04/2026 09:00").collected_at == datetime(2026, 4, 3, 3, 30, tzinfo=UTC)
    bad = _x("Sample collected: 12/28/2026 09:00 Glucose 110 mg/dL")  # not valid as DD/MM/YYYY
    assert bad.collected_at is None and "DD/MM/YYYY" in (bad.note or "")


def test_extract_does_not_guess_a_missing_time() -> None:
    r = _x("Sample collected: 28/12/2026 Glucose 110 mg/dL")
    assert r.collected_at is None and "no time" in (r.note or "")
    only_print = _x("Printed: 28/12/2026 15:05 Uploaded 28/12/2026 16:00 Glucose 110 mg/dL")
    assert only_print.collected_at is None  # print / upload times are never used


def test_extract_ignores_hba1c_urine_glucose_and_estimated_average_glucose() -> None:
    text = (
        "HbA1c (glycated haemoglobin) 5.6 % 4.0 - 5.6 Urine glucose Negative Glucose (urine) 15 mg/dL "
        "Estimated average glucose 114 mg/dL"
    )
    assert all(v.test_key != "blood_glucose" for v in _x(text).values)
    r = _x(text + " Urine glucose Negative Fasting plasma glucose 104 mg/dL 70 - 99")
    glucose = [v for v in r.values if v.test_key == "blood_glucose"]
    assert [(v.value, v.unit, v.reference_range) for v in glucose] == [(104, "mg/dL", "70 - 99")]


def test_extract_ignores_test_names_inside_identifiers() -> None:
    r = _x("Report ID: LAB-GLUCOSE-01 Ref GLUCOSE/7 Fasting glucose - 98 mg/dL")
    assert [(v.test_key, v.value) for v in r.values] == [("blood_glucose", 98)]


def test_extract_reads_mmol_and_leaves_conflicts_and_missing_units_blank() -> None:
    assert (_x("Glucose 6.1 mmol/L").values[0].value, _x("Glucose 6.1 mmol/L").values[0].unit) == (6.1, "mmol/L")
    two = _x("Glucose 110 mg/dL ... Random glucose 140 mg/dL").values[0]
    assert two.value is None and "Several" in (two.note or "")
    no_unit = _x("Glucose 110").values[0]
    assert no_unit.value == 110 and no_unit.unit is None and no_unit.note


# ------------------------------------------------------------------ review and comparison (API)


def test_values_are_read_but_nothing_is_compared_before_confirmation(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    _reading(client, h, 132, "2026-12-28T02:55:00Z")
    doc = _report(client, h)
    r = client.get(f"{D}/{doc}/lab-review", headers=h).json()
    assert r["available"] and r["review"]["status"] == "needs_review"
    v = r["values"][0]
    assert (v["test_key"], v["extracted_value"], v["extracted_unit"], v["reference_range"]) == (
        "blood_glucose",
        110,
        "mg/dL",
        "70 - 99",
    )
    assert v["value"] is None  # not confirmed yet
    assert r["review"]["collected_at_extracted"].startswith("2026-12-28T02:45")
    assert r["comparisons"] == [] and _notes(db) == []
    assert r["settings"]["window_minutes"] == 30 and "not medical limits" in r["settings"]["note"]


def test_110_vs_132_gives_20_percent_and_exactly_one_notification(api: Api, client: TestClient, db: Session) -> None:
    h, me = _patient(api, "a@example.com")
    doc = _report(client, h)
    _reading(client, h, 132, "2026-12-28T02:55:00Z")  # 10 minutes after the sample
    r = _confirm(client, h, doc)
    assert r.status_code == 200, r.text
    c = r.json()["comparisons"][0]
    assert c["status"] == "matched" and c["report_value"] == 110 and c["device_value"] == 132
    assert c["difference"] == 22 and c["percent"] == pytest.approx(20.0) and c["at_or_above_setting"]
    assert c["summary"] == "Lab report: 110 mg/dL. Device: 132 mg/dL. Difference: 22 mg/dL (20%)."
    assert r.json()["primary_label"] == "Lab report (primary)"
    notes = _notes(db, me["id"])
    assert len(notes) == 1
    assert notes[0].body == (
        "Lab report: 110 mg/dL. Device: 132 mg/dL. Difference: 22 mg/dL (20%). "
        "The lab report is used as the primary value. Ask your doctor if you are unsure."
    )
    # Confirming again, reading the review again and a duplicate reading never add a second notification.
    assert _confirm(client, h, doc).status_code == 200
    client.get(f"{D}/{doc}/lab-review", headers=h)
    assert len(_notes(db, me["id"])) == 1
    # The device reading is untouched.
    readings = client.get("/api/v1/health/measurements", headers=h, params={"metric_type": "blood_glucose"}).json()
    assert [m["value"] for m in readings["items"]] == [132]


def test_below_15_percent_is_shown_but_not_notified(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h)
    _reading(client, h, 126, "2026-12-28T02:40:00Z")  # 16 / 110 = 14.5 %
    c = _confirm(client, h, doc).json()["comparisons"][0]
    assert c["status"] == "matched" and c["percent"] == pytest.approx(14.5454, abs=1e-3)
    assert not c["at_or_above_setting"] and _notes(db) == []


def test_exactly_15_percent_notifies(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=[Row("Glucose", "100", "mg/dL")])
    _reading(client, h, 85, "2026-12-28T02:45:00Z")
    c = _confirm(client, h, doc, value=100).json()["comparisons"][0]
    assert c["difference"] == -15 and c["percent"] == pytest.approx(15.0) and len(_notes(db)) == 1


def test_mmol_per_litre_converts_to_mg_dl(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=[Row("Glucose (fasting)", "6.1", "mmol/L", "3.9 - 5.5")])
    v = client.get(f"{D}/{doc}/lab-review", headers=h).json()["values"][0]
    assert (v["extracted_value"], v["extracted_unit"]) == (6.1, "mmol/L")
    _reading(client, h, 7.0, "2026-12-28T02:50:00Z", unit="mmol/L")
    c = _confirm(client, h, doc, value=6.1, unit="mmol/L").json()["comparisons"][0]
    assert c["unit"] == "mg/dL"
    assert c["report_value"] == pytest.approx(6.1 * 18.016, abs=1e-3)
    assert c["device_value"] == pytest.approx(7.0 * 18.016, abs=1e-3)
    assert c["percent"] == pytest.approx(0.9 / 6.1 * 100, abs=1e-2)


def test_ignores_readings_outside_30_minutes_manual_and_wrong_source(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h)
    _reading(client, h, 150, "2026-12-28T03:16:00Z")  # 31 minutes after
    _reading(client, h, 151, "2026-12-28T02:13:00Z")  # 32 minutes before
    _reading(client, h, 152, "2026-12-28T02:46:00Z", source="manual")
    _reading(client, h, 153, "2026-12-28T02:47:00Z", source="simulated")  # real report: never simulated
    c = _confirm(client, h, doc).json()["comparisons"][0]
    assert c["status"] == "no_match" and c["device_value"] is None
    assert c["message"] == "No device reading found near this time"


def test_closest_reading_inside_the_window_is_used(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h)
    _reading(client, h, 120, "2026-12-28T03:14:00Z")  # 29 minutes after
    _reading(client, h, 118, "2026-12-28T02:35:00Z")  # 10 minutes before -> closest
    assert _confirm(client, h, doc).json()["comparisons"][0]["device_value"] == 118


def test_demo_report_uses_only_simulated_readings(api: Api, client: TestClient, db: Session) -> None:
    h, me = _patient(api, "a@example.com")
    doc = _report(client, h)
    _reading(client, h, 111, "2026-12-28T02:46:00Z", source="device")
    _reading(client, h, 132, "2026-12-28T02:55:00Z", source="simulated")
    body = _confirm(client, h, doc, demo=True).json()
    c = body["comparisons"][0]
    assert body["review"]["is_demo"] and c["device_source"] == "simulated" and c["device_value"] == 132
    assert c["summary"].startswith("Lab report: 110 mg/dL. Device (simulated): 132 mg/dL.")
    assert _notes(db, me["id"])[0].body.startswith("Demo data. ")
    # Switching the same report back to "real" uses the device reading instead (never both).
    real = _confirm(client, h, doc, demo=False).json()["comparisons"][0]
    assert real["device_source"] == "device" and real["device_value"] == 111


def test_late_device_reading_is_compared_after_confirmation(api: Api, client: TestClient, db: Session) -> None:
    h, me = _patient(api, "a@example.com")
    doc = _report(client, h)
    first = _confirm(client, h, doc).json()["comparisons"][0]
    assert first["status"] == "no_match" and _notes(db) == []
    _reading(client, h, 132, "2026-12-28T03:05:00Z")  # arrives later, 20 minutes after the sample
    later = client.get(f"{D}/{doc}/lab-review", headers=h).json()["comparisons"][0]
    assert later["status"] == "matched" and later["device_value"] == 132
    assert len(_notes(db, me["id"])) == 1


def test_missing_collection_time_is_not_guessed(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, collected=None)
    r = client.get(f"{D}/{doc}/lab-review", headers=h).json()
    assert r["review"]["collected_at_extracted"] is None and r["review"]["extraction_note"]
    bad = _confirm(client, h, doc, collected=None)
    assert bad.status_code == 400 and "collection" in bad.json()["error"]["message"]


def test_another_patients_data_is_never_used_or_visible(api: Api, client: TestClient, db: Session) -> None:
    ha, _ = _patient(api, "a@example.com", name="Same Name")
    hb, b = _patient(api, "b@example.com", name="Same Name")  # same name, different patient
    doc = _report(client, ha)
    _reading(client, hb, 132, "2026-12-28T02:50:00Z")  # B's reading at the same time
    c = _confirm(client, ha, doc).json()["comparisons"][0]
    assert c["status"] == "no_match"  # matched by patient_id only, never by name
    assert client.get(f"{D}/{doc}/lab-review", headers=hb).status_code == 404
    assert _confirm(client, hb, doc).status_code == 404
    assert client.post(f"{D}/{doc}/lab-review/extract", headers=hb).status_code == 404
    assert _notes(db, b["id"]) == []


def test_caregiver_reads_but_cannot_confirm_and_admin_sees_nothing(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h)
    api.register("cg@example.com", "caregiver")
    ch = {"Authorization": f"Bearer {api.login('cg@example.com')['access_token']}"}
    r = client.post(
        "/api/v1/users/me/care-team", headers=h, json={"email": "cg@example.com", "relationship_type": "caregiver"}
    )
    assert r.status_code == 201
    view = client.get(f"{D}/{doc}/lab-review", headers=ch)
    assert view.status_code == 200 and view.json()["can_confirm"] is False
    assert _confirm(client, ch, doc).status_code in (403, 404)
    create_admin(db, email="admin@example.com", password=DEFAULT_PASSWORD, full_name="Admin")
    ah = {"Authorization": f"Bearer {api.login('admin@example.com')['access_token']}"}
    assert client.get(f"{D}/{doc}/lab-review", headers=ah).status_code == 404
    assert _confirm(client, ah, doc).status_code == 404


def test_caregiver_gets_the_notification_and_loses_it_with_access(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    cg = api.register("cg@example.com", "caregiver")
    ch = {"Authorization": f"Bearer {api.login('cg@example.com')['access_token']}"}
    rel = client.post(
        "/api/v1/users/me/care-team", headers=h, json={"email": "cg@example.com", "relationship_type": "caregiver"}
    ).json()
    doc = _report(client, h)
    _reading(client, h, 132, "2026-12-28T02:55:00Z")
    _confirm(client, h, doc)
    assert len(_notes(db, cg["id"])) == 1
    assert client.delete(f"/api/v1/users/me/care-team/{rel['id']}", headers=h).status_code == 200
    listed = client.get("/api/v1/notifications", headers=ch).json()
    assert all(n["kind"] != "report_comparison" for n in listed["items"])
    assert client.get(f"{D}/{doc}/lab-review", headers=ch).status_code == 404


def test_values_never_reach_audit_details(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=[Row("Glucose", "187", "mg/dL")])
    _reading(client, h, 243, "2026-12-28T02:55:00Z")
    _confirm(client, h, doc, value=187)
    details = [str(a.details) for a in db.scalars(select(AuditLog).where(AuditLog.action.like("lab_review%")))]
    assert details and not any("187" in d or "243" in d for d in details)


def test_unit_and_plausibility_are_checked_on_confirm(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h)
    assert _confirm(client, h, doc, unit="g/L").status_code == 400
    assert _confirm(client, h, doc, value=5000).status_code == 400


def test_delete_reindex_and_export(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h)
    _confirm(client, h, doc, value=112)  # a correction
    # Reindexing keeps what the person confirmed.
    assert client.post(f"{D}/{doc}/reindex", headers=h).status_code == 202
    after = client.get(f"{D}/{doc}/lab-review", headers=h).json()
    assert after["review"]["status"] == "confirmed" and after["values"][0]["value"] == 112
    export = client.get("/api/v1/users/me/export", headers=h).json()
    assert export["lab_report_values"][0]["values"][0]["value"] == 112
    assert client.delete(f"{D}/{doc}", headers=h).status_code == 200
    db.expire_all()
    assert db.scalar(select(ReportReview)) is None and db.scalar(select(ReportLabValue)) is None


def test_account_deletion_removes_lab_values(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h)
    _confirm(client, h, doc)
    r = client.request(
        "DELETE", "/api/v1/users/me", headers=h, json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"}
    )
    assert r.status_code in (200, 204), r.text
    db.expire_all()
    assert db.scalar(select(ReportReview)) is None and db.scalar(select(ReportLabValue)) is None


def test_demo_command_refuses_non_local_databases() -> None:
    from app.core.local_only import NotLocalDatabaseError, assert_local_database

    assert_local_database("sqlite://", "development")
    assert_local_database("postgresql+psycopg://u:p@localhost:5432/healthmax", "development")
    for url, env in [
        ("postgresql+psycopg://u:p@dpg-example.oregon-postgres.render.com/db", "development"),
        ("postgresql+psycopg://u:p@db.example.com/db", "development"),
        ("postgresql+psycopg://u:p@localhost/db", "production"),
    ]:
        with pytest.raises(NotLocalDatabaseError):
            assert_local_database(url, env)


def test_demo_report_and_simulated_readings_give_the_documented_result(
    api: Api, client: TestClient, db: Session
) -> None:
    from app.reports_compare import demo

    h, me = _patient(api, "demo@example.com")
    r = client.post(
        f"{D}/upload",
        headers=h,
        files={"file": ("demo.pdf", demo.report_pdf(), "application/pdf")},
        data={"title": "Fictional lab report", "category": "medical_report", "visibility": "private"},
    )
    doc = r.json()["id"]
    for at, v in demo.simulated_readings(TZ):
        _reading(client, h, v, at.isoformat(), source="simulated")
    review = client.get(f"{D}/{doc}/lab-review", headers=h).json()
    glucose = [x for x in review["values"] if x["test_key"] == "blood_glucose"]
    assert [x["extracted_value"] for x in glucose] == [110]  # HbA1c / urine glucose never read as glucose
    c = _confirm(client, h, doc, demo=True).json()["comparisons"][0]
    assert (c["device_value"], c["difference"], round(c["percent"])) == (132, 22, 20)
    assert len(_notes(db, me["id"])) == 1


def test_non_report_documents_have_no_lab_review(api: Api, client: TestClient) -> None:
    from app.tests.pdf_fixtures import make_pdf

    h, _ = _patient(api, "a@example.com")
    r = client.post(
        f"{D}/upload",
        headers=h,
        files={"file": ("g.pdf", make_pdf(), "application/pdf")},
        data={"title": "Guide", "category": "guideline", "visibility": "private"},
    )
    assert client.get(f"{D}/{r.json()['id']}/lab-review", headers=h).status_code == 404
