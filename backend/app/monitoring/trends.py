"""Trend aggregation over measurements (pure functions, unit-tested)."""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.monitoring.catalog import Aggregation


@dataclass(slots=True)
class DailyPoint:
    date: date
    count: int
    value: float | None  # daily mean (MEAN metrics) or total (SUM metrics)
    min: float | None
    max: float | None


@dataclass(slots=True)
class Summary:
    count: int
    days_with_data: int
    mean: float | None  # mean of readings (MEAN) / mean daily total (SUM)
    min: float | None
    max: float | None
    stdev: float | None


def local_day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """UTC-aware start (inclusive) / end (exclusive) of a local calendar day."""
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    nxt = day + timedelta(days=1)
    return start, datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz)


def daily_series(
    readings: Iterable[tuple[datetime, float]],
    tz: ZoneInfo,
    start: date,
    end: date,
    aggregation: Aggregation,
) -> list[DailyPoint]:
    """One point per local day in [start, end]; days without data have ``count=0``."""
    buckets: dict[date, list[float]] = defaultdict(list)
    for ts, v in readings:
        d = ts.astimezone(tz).date()
        if start <= d <= end:
            buckets[d].append(v)
    out: list[DailyPoint] = []
    day = start
    while day <= end:
        vals = buckets.get(day)
        if vals:
            agg = sum(vals) if aggregation is Aggregation.SUM else statistics.fmean(vals)
            out.append(DailyPoint(day, len(vals), round(agg, 3), min(vals), max(vals)))
        else:
            out.append(DailyPoint(day, 0, None, None, None))
        day += timedelta(days=1)
    return out


def summarize(values: list[float], daily: list[DailyPoint], aggregation: Aggregation) -> Summary:
    days = [p for p in daily if p.count]
    basis = [p.value for p in days if p.value is not None] if aggregation is Aggregation.SUM else values
    if not basis:
        return Summary(len(values), 0, None, None, None, None)
    return Summary(
        count=len(values),
        days_with_data=len(days),
        mean=round(statistics.fmean(basis), 3),
        min=round(min(basis), 3),
        max=round(max(basis), 3),
        stdev=round(statistics.stdev(basis), 3) if len(basis) > 1 else None,
    )


def percent_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / abs(previous) * 100, 1)


def count_out_of_range(values: Iterable[float], low: float | None, high: float | None) -> tuple[int, int]:
    below = above = 0
    for v in values:
        if low is not None and v < low:
            below += 1
        elif high is not None and v > high:
            above += 1
    return below, above
