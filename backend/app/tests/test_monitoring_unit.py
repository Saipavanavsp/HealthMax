"""Pure-function tests for app.monitoring (catalog, CSV parsing, trends, simulator)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.monitoring import simulator, trends
from app.monitoring.catalog import (
    METRICS,
    Aggregation,
    MetricType,
    PlausibilityError,
    UnitError,
    normalize,
)
from app.monitoring.csv_import import CSVFormatError, parse_csv

UTC_TZ = ZoneInfo("UTC")
NOW = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)


# ------------------------------------------------------------------ catalog


@pytest.mark.parametrize(
    ("metric", "value", "unit", "expected"),
    [
        (MetricType.BODY_TEMPERATURE, 98.6, "°F", 37.0),
        (MetricType.WEIGHT, 165.0, "lb", 74.8427),
        (MetricType.BLOOD_GLUCOSE, 5.5, "mmol/L", 99.088),
        (MetricType.SLEEP_DURATION, 450, "min", 7.5),
        (MetricType.HEART_RATE, 72, "bpm", 72),
        (MetricType.HEART_RATE, 72, None, 72),
    ],
)
def test_unit_conversion(metric: MetricType, value: float, unit: str | None, expected: float) -> None:
    assert normalize(metric, value, unit) == pytest.approx(expected, abs=1e-3)


def test_unknown_unit_rejected() -> None:
    with pytest.raises(UnitError, match="Accepted"):
        normalize(MetricType.HEART_RATE, 72, "kg")


@pytest.mark.parametrize("value", [0, 400, float("nan"), float("inf")])
def test_implausible_heart_rate_rejected(value: float) -> None:
    with pytest.raises(PlausibilityError):
        normalize(MetricType.HEART_RATE, value, None)


def test_every_metric_has_consistent_definition() -> None:
    for m in METRICS.values():
        assert m.plausible_min < m.plausible_max
        for t in (m.default_low, m.default_high):
            assert t is None or m.plausible_min <= t <= m.plausible_max


# ------------------------------------------------------------------ CSV


def test_csv_valid_rows_and_conversions() -> None:
    csv = (
        "measured_at,metric_type,value,unit,notes\n"
        "2026-11-01T08:00:00Z,heart_rate,72,bpm,\n"
        "2026-11-01 09:00,body_temperature,98.6,°F,after walk\n"
    ).encode()
    res = parse_csv(csv, ZoneInfo("Asia/Kolkata"), now=NOW)
    assert res.total == 2 and res.rejected == 0
    hr, temp = res.rows
    assert hr.measured_at == datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
    # naive timestamp interpreted in the patient's zone (IST = UTC+5:30)
    assert temp.measured_at == datetime(2026, 11, 1, 3, 30, tzinfo=UTC)
    assert temp.value == pytest.approx(37.0) and temp.unit == "°C" and temp.notes == "after walk"


def test_csv_reports_bad_rows_with_row_numbers() -> None:
    csv = (
        b"measured_at,metric_type,value\n"
        b"2026-11-01T08:00:00Z,heart_rate,72\n"
        b"2026-11-01T08:00:00Z,heart_rate,abc\n"
        b"not-a-date,heart_rate,70\n"
        b"2026-11-01T08:00:00Z,blood_type,1\n"
        b"2026-11-01T08:00:00Z,heart_rate,900\n"
        b"2099-01-01T00:00:00Z,heart_rate,70\n"
        b"\n"
    )
    res = parse_csv(csv, UTC_TZ, now=NOW)
    assert res.total == 6 and len(res.rows) == 1 and res.rejected == 5
    assert [e["row"] for e in res.errors] == [3, 4, 5, 6, 7]
    assert "not a number" in str(res.errors[0]["error"])
    assert "future" in str(res.errors[4]["error"])


def test_csv_header_case_and_bom_tolerated() -> None:
    csv = "\ufeffMeasured_At, Metric_Type ,VALUE\n2026-11-01T08:00:00Z,SPO2,97\n".encode()
    res = parse_csv(csv, UTC_TZ, now=NOW)
    assert res.rows[0].metric_type is MetricType.SPO2


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"metric_type,value\nheart_rate,70\n", "measured_at"),
        (b"measured_at,metric_type,value\n", "no data rows"),
        ("measured_at,metric_type,value\n".encode("utf-16"), "UTF-8"),
    ],
)
def test_csv_file_level_errors(content: bytes, message: str) -> None:
    with pytest.raises(CSVFormatError, match=message):
        parse_csv(content, UTC_TZ, now=NOW)


# ------------------------------------------------------------------ trends


def _ts(d: int, h: int, tz: ZoneInfo = UTC_TZ) -> datetime:
    return datetime(2026, 11, d, h, tzinfo=tz).astimezone(UTC)


def test_daily_series_mean_and_gaps() -> None:
    readings = [(_ts(1, 8), 60.0), (_ts(1, 20), 80.0), (_ts(3, 9), 70.0)]
    s = trends.daily_series(readings, UTC_TZ, date(2026, 11, 1), date(2026, 11, 3), Aggregation.MEAN)
    assert [(p.count, p.value, p.min, p.max) for p in s] == [
        (2, 70.0, 60.0, 80.0),
        (0, None, None, None),
        (1, 70.0, 70.0, 70.0),
    ]


def test_daily_series_sum_and_timezone_bucketing() -> None:
    tz = ZoneInfo("America/New_York")
    # 23:30 local on Nov 1 is Nov 2 in UTC - must count towards local Nov 1.
    readings = [(_ts(1, 10, tz), 1000.0), (_ts(1, 23, tz) + timedelta(minutes=30), 500.0), (_ts(2, 9, tz), 200.0)]
    s = trends.daily_series(readings, tz, date(2026, 11, 1), date(2026, 11, 2), Aggregation.SUM)
    assert [p.value for p in s] == [1500.0, 200.0]


def test_summarize_sum_metric_uses_daily_totals() -> None:
    daily = trends.daily_series(
        [(_ts(1, 8), 4000.0), (_ts(1, 9), 2000.0), (_ts(2, 8), 8000.0)],
        UTC_TZ,
        date(2026, 11, 1),
        date(2026, 11, 3),
        Aggregation.SUM,
    )
    s = trends.summarize([4000.0, 2000.0, 8000.0], daily, Aggregation.SUM)
    assert s.mean == 7000.0 and s.days_with_data == 2 and s.count == 3


def test_percent_change_and_out_of_range() -> None:
    assert trends.percent_change(110, 100) == 10.0
    assert trends.percent_change(None, 100) is None
    assert trends.percent_change(5, 0) is None
    assert trends.count_out_of_range([40, 60, 120, 100], 50, 110) == (1, 1)


# ------------------------------------------------------------------ simulator


def test_simulator_is_deterministic_and_plausible() -> None:
    a = simulator.generate(UTC_TZ, 21, seed=7, now=NOW)
    b = simulator.generate(UTC_TZ, 21, seed=7, now=NOW)
    assert [(p.metric_type, p.value, p.measured_at) for p in a.points] == [
        (p.metric_type, p.value, p.measured_at) for p in b.points
    ]
    assert all(p.measured_at <= NOW for p in a.points)
    for p in a.points:
        m = METRICS[p.metric_type]
        assert m.plausible_min <= p.value <= m.plausible_max
    assert {p.metric_type for p in a.points} == set(MetricType)


def test_simulator_injects_documented_episode() -> None:
    res = simulator.generate(UTC_TZ, 30, seed=1, now=NOW)
    assert res.injected_episode is not None
    ep_start, ep_end = res.injected_episode

    def mean_hr(pred) -> float:  # type: ignore[no-untyped-def]
        vals = [p.value for p in res.points if p.metric_type is MetricType.HEART_RATE and pred(p.measured_at.date())]
        return sum(vals) / len(vals)

    inside = mean_hr(lambda d: ep_start <= d <= ep_end)
    outside = mean_hr(lambda d: d < ep_start - timedelta(days=1))
    assert inside - outside > 8  # clearly elevated, so later anomaly detection can be evaluated against it


def test_simulator_rejects_bad_days() -> None:
    with pytest.raises(ValueError):
        simulator.generate(UTC_TZ, 0, seed=1)
