"""Lab report vs device comparison, Phase 2: vitals, weight, lab-only tests, printed ranges. Fictional data only."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("pdfplumber", reason="pdfplumber unavailable in this environment")

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.reports_compare.catalog import TESTS
from app.reports_compare.demo_pdf import Row
from app.tests.conftest import Api
from app.tests.test_report_compare import D, _notes, _patient, _report, _x

VITALS = [
    Row("Pulse", "78", "bpm", "60 - 100"),
    Row("Blood pressure", "128/82", "mmHg", ""),
    Row("SpO2", "97", "%", "95 - 100"),
    Row("Temperature", "98.6", "°F", ""),
    Row("Respiratory rate", "16", "/min", "12 - 20"),
    Row("Weight", "70.0", "kg", ""),
]
LAB_ONLY = [
    Row("Haemoglobin", "13.8", "g/dL", "13.0 - 17.0"),
    Row("Total cholesterol", "182", "mg/dL", "< 200"),
    Row("Triglycerides", "140", "mg/dL", ""),
    Row("Creatinine", "0.9", "mg/dL", "0.7 - 1.3"),
    Row("HbA1c", "5.4", "%", "4.0 - 5.6"),
    Row("TSH", "2.1", "mIU/L", "0.4 - 4.0"),
]


def _device(client: TestClient, h: dict[str, str], metric: str, value: float, unit: str, at: str) -> None:
    r = client.post(
        "/api/v1/health/measurements/batch",
        headers=h,
        json={
            "device_id": "demo-device",
            "source": "device",
            "measurements": [{"metric_type": metric, "value": value, "unit": unit, "measured_at": at}],
        },
    )
    assert r.status_code == 201, r.text


def _confirm_all(client: TestClient, h: dict[str, str], doc: str, values: list[dict[str, Any]]) -> Any:
    r = client.put(
        f"{D}/{doc}/lab-review",
        headers=h,
        json={"collected_at": "2026-12-28T08:15:00+05:30", "is_demo": False, "values": values},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _as_read(review: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"test_key": v["test_key"], "value": v["extracted_value"], "unit": v["extracted_unit"]}
        for v in review["values"]
    ]


# ------------------------------------------------------------------ extraction


def test_extracts_vitals_lab_only_values_and_printed_ranges(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=VITALS + LAB_ONLY)
    got = {v["test_key"]: v for v in client.get(f"{D}/{doc}/lab-review", headers=h).json()["values"]}
    assert {k: (v["extracted_value"], v["extracted_unit"]) for k, v in got.items()} == {
        "heart_rate": (78, "bpm"),
        "systolic_bp": (128, "mmHg"),
        "diastolic_bp": (82, "mmHg"),
        "spo2": (97, "%"),
        "body_temperature": (98.6, "°F"),
        "respiratory_rate": (16, "breaths/min"),
        "weight": (70.0, "kg"),
        "haemoglobin": (13.8, "g/dL"),
        "total_cholesterol": (182, "mg/dL"),
        "triglycerides": (140, "mg/dL"),
        "creatinine": (0.9, "mg/dL"),
        "hba1c": (5.4, "%"),
        "tsh": (2.1, "mIU/L"),
    }
    assert got["heart_rate"]["reference_range"] == "60 - 100"
    assert got["total_cholesterol"]["reference_range"] == "< 200"
    assert got["triglycerides"]["reference_range"] is None  # not printed -> never filled in
    assert got["weight"]["reference_range"] is None
    assert {k for k, v in got.items() if v["kind"] == "lab_only"} == {
        "haemoglobin",
        "total_cholesterol",
        "triglycerides",
        "creatinine",
        "hba1c",
        "tsh",
    }
    # Descriptions only where a MedlinePlus page was opened, with link and date.
    assert got["haemoglobin"]["description_source"] == "https://medlineplus.gov/lab-tests/hemoglobin-test/"
    assert got["haemoglobin"]["description_checked_on"] == "2026-12-28"
    assert got["heart_rate"]["description"] is None


def test_hdl_ldl_and_haemoglobin_a1c_are_not_mixed_up() -> None:
    r = _x("HDL cholesterol 52 mg/dL LDL cholesterol 110 mg/dL Glycated haemoglobin (HbA1c) 5.4 % Hb 14.1 g/dL")
    got = {v.test_key: v.value for v in r.values}
    assert got == {"hba1c": 5.4, "haemoglobin": 14.1}


def test_steps_active_minutes_and_sleep_are_never_compared() -> None:
    from app.monitoring.catalog import MetricType
    from app.services.report_compare_service import rules

    metrics = {t.metric for t in TESTS.values()} | set(rules())
    assert not metrics & {MetricType.STEPS, MetricType.ACTIVE_MINUTES, MetricType.SLEEP_DURATION}


# ------------------------------------------------------------------ each metric and its display setting

CASES = [
    # test_key, report value, report unit, metric, device value, device unit, expect notification
    ("heart_rate", 78, "bpm", "heart_rate", 88, "bpm", True),
    ("heart_rate", 78, "bpm", "heart_rate", 87, "bpm", False),
    ("systolic_bp", 128, "mmHg", "systolic_bp", 118, "mmHg", True),
    ("systolic_bp", 128, "mmHg", "systolic_bp", 137, "mmHg", False),
    ("diastolic_bp", 82, "mmHg", "diastolic_bp", 92, "mmHg", True),
    ("diastolic_bp", 82, "mmHg", "diastolic_bp", 90, "mmHg", False),
    ("spo2", 97, "%", "spo2", 94, "%", True),
    ("spo2", 97, "%", "spo2", 95, "%", False),
    ("body_temperature", 37.0, "°C", "body_temperature", 37.5, "°C", True),
    ("body_temperature", 37.0, "°C", "body_temperature", 37.4, "°C", False),
    ("body_temperature", 98.6, "°F", "body_temperature", 37.5, "°C", True),  # °F report, shown in °C
    ("respiratory_rate", 16, "breaths/min", "respiratory_rate", 20, "breaths/min", True),
    ("respiratory_rate", 16, "breaths/min", "respiratory_rate", 19, "breaths/min", False),
    ("weight", 70.0, "kg", "weight", 71.4, "kg", True),  # 2.0 %
    ("weight", 70.0, "kg", "weight", 71.3, "kg", False),  # 1.86 %
]


@pytest.mark.parametrize(("key", "rv", "ru", "metric", "dv", "du", "notify"), CASES)
def test_each_metric_uses_its_display_setting(
    api: Api,
    client: TestClient,
    db: Session,
    key: str,
    rv: float,
    ru: str,
    metric: str,
    dv: float,
    du: str,
    notify: bool,
) -> None:
    h, me = _patient(api, "a@example.com")
    doc = _report(client, h, rows=[Row("Note", "-", "", "")])  # values entered by hand below
    _device(client, h, metric, dv, du, "2026-12-28T02:55:00Z")
    body = _confirm_all(client, h, doc, [{"test_key": key, "value": rv, "unit": ru}])
    (c,) = body["comparisons"]
    assert c["status"] == "matched" and c["at_or_above_setting"] is notify
    assert len(_notes(db, me["id"])) == (1 if notify else 0)
    if key == "body_temperature":
        assert c["unit"] == "°C" and "°F" not in (c["summary"] or "")
        if ru == "°F":
            assert c["report_value"] == pytest.approx(37.0, abs=1e-3)
    if key == "spo2":
        assert c["percent"] is None and "percentage point" in c["summary"]
    else:
        assert c["percent"] is not None


def test_weight_matches_the_same_local_day_not_30_minutes(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=[Row("Weight", "70.0", "kg", "")], collected="20/12/2026 08:15")
    _device(client, h, "weight", 72.0, "kg", "2026-12-20T12:30:00Z")  # 18:00 local, same day
    _device(client, h, "weight", 75.0, "kg", "2026-12-20T19:00:00Z")  # 00:30 next local day
    r = client.put(
        f"{D}/{doc}/lab-review",
        headers=h,
        json={"collected_at": "2026-12-20T08:15:00", "values": [{"test_key": "weight", "value": 70.0, "unit": "kg"}]},
    )
    c = r.json()["comparisons"][0]
    assert c["status"] == "matched" and c["device_value"] == 72.0
    assert c["percent"] == pytest.approx(2 / 70 * 100, abs=1e-3)


def test_vitals_use_the_time_the_value_was_measured(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=[Row("Pulse", "78", "bpm", "")])
    _device(client, h, "heart_rate", 95, "bpm", "2026-12-28T04:30:00Z")  # 10:00 local: far from the sample
    v = [{"test_key": "heart_rate", "value": 78, "unit": "bpm", "measured_at": "2026-12-28T10:05:00"}]  # local time
    c = _confirm_all(client, h, doc, v)["comparisons"][0]
    assert c["status"] == "matched" and c["device_value"] == 95 and c["measured_at"].startswith("2026-12-28T04:35")


def test_several_differences_in_one_notification(api: Api, client: TestClient, db: Session) -> None:
    h, me = _patient(api, "a@example.com")
    doc = _report(client, h, rows=VITALS + LAB_ONLY)
    _device(client, h, "heart_rate", 92, "bpm", "2026-12-28T02:50:00Z")
    _device(client, h, "systolic_bp", 142, "mmHg", "2026-12-28T02:50:00Z")
    _device(client, h, "diastolic_bp", 84, "mmHg", "2026-12-28T02:50:00Z")  # 2 mmHg: below the setting
    review = client.get(f"{D}/{doc}/lab-review", headers=h).json()
    body = _confirm_all(client, h, doc, _as_read(review))
    flagged = {c["test_key"] for c in body["comparisons"] if c["at_or_above_setting"]}
    assert flagged == {"heart_rate", "systolic_bp"}
    notes = _notes(db, me["id"])
    assert len(notes) == 1
    text = notes[0].body or ""
    assert "Heart rate. Lab report: 78 bpm. Device: 92 bpm. Difference: 14 bpm" in text
    assert "Systolic blood pressure. Lab report: 128 mmHg. Device: 142 mmHg. Difference: 14 mmHg" in text
    assert "Diastolic" not in text and text.endswith("Ask your doctor if you are unsure.")
    # Lab-only tests are confirmed too but never compared.
    confirmed = {v["test_key"]: v["value"] for v in body["values"]}
    assert confirmed["tsh"] == 2.1 and "tsh" not in {c["test_key"] for c in body["comparisons"]}
    # A new difference on the same report updates the same notification instead of adding a second one.
    _device(client, h, "respiratory_rate", 22, "breaths/min", "2026-12-28T02:47:00Z")
    notes = _notes(db, me["id"])
    assert len(notes) == 1 and "Respiratory rate" in (notes[0].body or "")


def test_lab_only_values_need_a_supported_unit(api: Api, client: TestClient) -> None:
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=LAB_ONLY)
    r = client.put(
        f"{D}/{doc}/lab-review",
        headers=h,
        json={"collected_at": None, "values": [{"test_key": "tsh", "value": 2.1, "unit": "furlongs"}]},
    )
    assert r.status_code == 400
    ok = client.put(
        f"{D}/{doc}/lab-review",
        headers=h,
        json={"collected_at": None, "values": [{"test_key": "tsh", "value": 2.1, "unit": "mIU/L"}]},
    )
    assert ok.status_code == 200 and ok.json()["comparisons"] == []  # lab-only needs no collection time


def test_settings_come_from_config(api: Api, client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "report_compare_heart_rate_bpm", 20.0)
    monkeypatch.setattr(s, "report_compare_window_minutes", 5)
    h, _ = _patient(api, "a@example.com")
    doc = _report(client, h, rows=[Row("Pulse", "78", "bpm", "")])
    _device(client, h, "heart_rate", 92, "bpm", "2026-12-28T02:48:00Z")  # 3 min, 14 bpm
    _device(client, h, "heart_rate", 130, "bpm", "2026-12-28T02:55:00Z")  # 10 min: outside a 5-minute window
    body = _confirm_all(client, h, doc, [{"test_key": "heart_rate", "value": 78, "unit": "bpm"}])
    c = body["comparisons"][0]
    assert c["device_value"] == 92 and not c["at_or_above_setting"] and _notes(db) == []
    assert body["settings"]["window_minutes"] == 5 and body["settings"]["rules"]["heart_rate"]["limit"] == 20.0
