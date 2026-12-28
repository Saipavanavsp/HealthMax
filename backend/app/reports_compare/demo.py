"""Phase 1 try-it-yourself demo: one fictional glucose lab report and matching SIMULATED readings.

    python -m app.cli demo-glucose --email you@example.com --out fictional-lab-report.pdf

Local databases only. The readings are stored with source = simulated, so they are only ever compared with a report
that is marked as a demo report, and they are labelled as simulated everywhere.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.reports_compare.demo_pdf import Row, make_lab_report_pdf

SAMPLE_LOCAL = datetime(2026, 12, 28, 8, 15)
REPORT_ROWS = [
    Row("Glucose (fasting, plasma)", "110", "mg/dL", "70 - 99"),
    Row("HbA1c (glycated haemoglobin)", "5.6", "%", "4.0 - 5.6"),  # never read as blood glucose
    Row("Urine glucose", "Negative", "", ""),  # never read as blood glucose
]
# (minutes after the sample, mg/dL): 132 is the closest (10 min) -> 20 %; 118 is outside the 30-minute window.
SIMULATED_READINGS = [(10, 132.0), (55, 118.0)]


def report_pdf() -> bytes:
    return make_lab_report_pdf(
        "Demo Patient (fictional)",
        SAMPLE_LOCAL.strftime("%d/%m/%Y %H:%M"),
        REPORT_ROWS,
        report_id="DEMO-GLUCOSE-01",
    )


def simulated_readings(tz_name: str) -> list[tuple[datetime, float]]:
    from zoneinfo import ZoneInfo

    sample = SAMPLE_LOCAL.replace(tzinfo=ZoneInfo(tz_name))
    return [(sample + timedelta(minutes=m), v) for m, v in SIMULATED_READINGS]
