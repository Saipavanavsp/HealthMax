"""Tests that can be read from a lab report.

``metric`` links a test to the HealthMax metric catalogue (app.monitoring.catalog) when a device can measure the
same thing; those tests are compared with device readings. Tests without a metric are shown as "Lab report only".

``units`` are the units accepted as printed on a report (normalised spelling -> canonical spelling). Comparable
tests convert with the metric catalogue, never with their own factors.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.monitoring.catalog import MetricType


@dataclass(frozen=True, slots=True)
class ReportTest:
    key: str
    label: str
    metric: MetricType | None
    label_pattern: re.Pattern[str]
    units: dict[str, str]  # lower-case printed spelling -> display spelling
    exclude: re.Pattern[str] | None = None  # a mention matching this is never this test
    note_if_unreadable: bool = False  # say "mentioned but not readable" (only where a mention is clearly a result)


def _p(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# HbA1c / glycated haemoglobin and urine (or CSF) glucose are NOT blood glucose.
_GLUCOSE_EXCLUDE = _p(r"hb\s*a1c|\ba1c\b|glycated|glycosylated|haemoglobin|hemoglobin|urine|urinary|\bcsf\b")

GLUCOSE = ReportTest(
    key="blood_glucose",
    label="Blood glucose",
    metric=MetricType.BLOOD_GLUCOSE,
    label_pattern=_p(
        r"\b(?:(?:fasting|random|post[\s-]?prandial|blood|plasma|serum|capillary|venous)\s+)*glucose\b"
        r"(?:\s*[,-]?\s*(?:fasting|random|plasma|serum|blood|fbs|rbs))*(?:\s*\([^)]{0,40}\))?"
    ),
    units={"mg/dl": "mg/dL", "mmol/l": "mmol/L"},
    exclude=_GLUCOSE_EXCLUDE,
    note_if_unreadable=True,
)

# Blood pressure is usually printed as one "128/82 mmHg" value; the extractor reads both numbers from such a
# mention (see extract._read_blood_pressure). These two entries also read "Systolic 128 mmHg" style rows.
SYSTOLIC = ReportTest(
    "systolic_bp",
    "Systolic blood pressure",
    MetricType.SYSTOLIC_BP,
    _p(r"\bsystolic(?:\s+(?:blood\s+)?pressure)?\b"),
    {"mmhg": "mmHg"},
)
DIASTOLIC = ReportTest(
    "diastolic_bp",
    "Diastolic blood pressure",
    MetricType.DIASTOLIC_BP,
    _p(r"\bdiastolic(?:\s+(?:blood\s+)?pressure)?\b"),
    {"mmhg": "mmHg"},
)

VITALS = [
    ReportTest(
        "heart_rate",
        "Heart rate",
        MetricType.HEART_RATE,
        _p(r"\b(?:heart\s+rate|pulse(?:\s+rate)?)\b"),
        {"bpm": "bpm", "beats/min": "bpm", "/min": "bpm"},
    ),
    SYSTOLIC,
    DIASTOLIC,
    ReportTest(
        "spo2",
        "Blood oxygen (SpO₂)",
        MetricType.SPO2,
        _p(r"\b(?:sp\s*o\s*2|sp\s*o₂|oxygen\s+saturation|o2\s+sat(?:uration)?)\b"),
        {"%": "%"},
    ),
    ReportTest(
        "body_temperature",
        "Body temperature",
        MetricType.BODY_TEMPERATURE,
        _p(r"\b(?:body\s+)?temperature\b|\btemp\b\.?"),
        {"°c": "°C", "degc": "°C", "c": "°C", "°f": "°F", "degf": "°F", "f": "°F"},
        exclude=_p(r"\broom\b|\bstorage\b|\bstored\b|\btransport"),
    ),
    ReportTest(
        "respiratory_rate",
        "Respiratory rate",
        MetricType.RESPIRATORY_RATE,
        _p(r"\b(?:respiratory\s+rate|respiration(?:\s+rate)?|resp\.?\s+rate)\b"),
        {"breaths/min": "breaths/min", "/min": "breaths/min"},
    ),
    ReportTest(
        "weight",
        "Body weight",
        MetricType.WEIGHT,
        _p(r"\b(?:body\s+)?weight\b"),
        {"kg": "kg", "lbs": "lb", "lb": "lb"},
        exclude=_p(r"molecular|birth"),
    ),
]

_NOT_HB = _p(r"a1c|glycated|glycosylated|mean\s+cell|mch|corpuscular|urine")
LAB_ONLY = [
    ReportTest(
        "haemoglobin",
        "Haemoglobin",
        None,
        _p(r"\b(?:ha?emoglobin|hgb)\b(?:\s*\((?:hb|hgb)\))?|\bhb\b"),
        {"g/dl": "g/dL", "g/l": "g/L", "mmol/l": "mmol/L"},
        exclude=_NOT_HB,
    ),
    ReportTest(
        "total_cholesterol",
        "Total cholesterol",
        None,
        _p(r"\b(?:total\s+)?cholesterol\b(?:\s*[,-]?\s*total)?(?:\s*\([^)]{0,30}\))?"),
        {"mg/dl": "mg/dL", "mmol/l": "mmol/L"},
        exclude=_p(r"\bhdl\b|\bldl\b|\bvldl\b|non[\s-]?hdl|ratio"),
    ),
    ReportTest(
        "triglycerides",
        "Triglycerides",
        None,
        _p(r"\btriglycerides?\b(?:\s*\([^)]{0,30}\))?"),
        {"mg/dl": "mg/dL", "mmol/l": "mmol/L"},
    ),
    ReportTest(
        "creatinine",
        "Creatinine",
        None,
        _p(r"\b(?:serum\s+|plasma\s+)?creatinine\b(?:\s*\([^)]{0,30}\))?"),
        {"mg/dl": "mg/dL", "µmol/l": "µmol/L", "umol/l": "µmol/L", "μmol/l": "µmol/L"},
        exclude=_p(r"clearance|urine|urinary|ratio|egfr"),
    ),
    ReportTest(
        "hba1c",
        "HbA1c",
        None,
        _p(r"\b(?:hb\s*a1c|a1c|glyc(?:ated|osylated)\s+ha?emoglobin)\b(?:\s*\([^)]{0,40}\))?"),
        {"%": "%", "mmol/mol": "mmol/mol"},
        exclude=_p(r"estimated\s+average|\beag\b"),
    ),
    ReportTest(
        "tsh",
        "TSH (thyroid-stimulating hormone)",
        None,
        _p(r"\b(?:tsh|thyroid[\s-]stimulating\s+hormone)\b(?:\s*\([^)]{0,40}\))?"),
        {"miu/l": "mIU/L", "µiu/ml": "µIU/mL", "uiu/ml": "µIU/mL", "μiu/ml": "µIU/mL", "mu/l": "mU/L"},
    ),
]

TESTS: dict[str, ReportTest] = {t.key: t for t in [GLUCOSE, *VITALS, *LAB_ONLY]}
# Steps, active minutes and sleep are deliberately absent: they are never compared with a lab report.


def get_test(key: str) -> ReportTest:
    return TESTS[key]
