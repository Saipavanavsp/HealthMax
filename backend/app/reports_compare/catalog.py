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
    exclude: re.Pattern[str] | None = None  # a line matching this is never this test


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
)

TESTS: dict[str, ReportTest] = {t.key: t for t in [GLUCOSE]}


def get_test(key: str) -> ReportTest:
    return TESTS[key]
