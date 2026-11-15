"""Synthetic demonstration data.

Everything produced here is stored with ``source = simulated`` and labelled as
such in every API response and in the UI. It is generated from simple formulas
(circadian rhythm + noise + activity bouts); it is **not** derived from any real
person and must never be presented as a measurement.

To give the later anomaly-detection module something to find, the generator
injects one clearly documented episode: an elevated heart rate for three days
near the end of the period. The episode dates are returned to the caller.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.monitoring.catalog import METRICS, MetricType


@dataclass(slots=True)
class SimulatedPoint:
    metric_type: MetricType
    value: float
    measured_at: datetime


@dataclass(slots=True)
class SimulationResult:
    points: list[SimulatedPoint] = field(default_factory=list)
    start: date | None = None
    end: date | None = None
    injected_episode: tuple[date, date] | None = None


def _clip(metric: MetricType, v: float) -> float:
    m = METRICS[metric]
    return round(min(max(v, m.plausible_min), m.plausible_max), m.decimals if m.decimals else 0)


def generate(tz: ZoneInfo, days: int, seed: int, now: datetime | None = None) -> SimulationResult:
    if not 1 <= days <= 180:
        raise ValueError("days must be between 1 and 180")
    rng = random.Random(seed)  # noqa: S311 - reproducible synthetic data, not security-related
    now = (now or datetime.now(UTC)).astimezone(tz)
    end = now.date()
    start = end - timedelta(days=days - 1)
    res = SimulationResult(start=start, end=end)
    episode_start = end - timedelta(days=min(9, days - 1))
    episode_end = episode_start + timedelta(days=2)
    res.injected_episode = (episode_start, min(episode_end, end)) if days >= 14 else None

    weight = 72.0 + rng.uniform(-4, 4)
    resting = 62 + rng.uniform(-4, 4)

    def at(day: date, hour: float) -> datetime:
        h = int(hour)
        m = round((hour - h) * 60)
        return datetime(day.year, day.month, day.day, h, m % 60, tzinfo=tz)

    def add(metric: MetricType, value: float, ts: datetime) -> None:
        if ts <= now:
            res.points.append(SimulatedPoint(metric, _clip(metric, value), ts.astimezone(UTC)))

    day = start
    while day <= end:
        in_episode = res.injected_episode is not None and episode_start <= day <= episode_end
        bump = 14.0 if in_episode else 0.0
        # one or two exercise bouts on most days
        bouts = [rng.uniform(7, 19) for _ in range(rng.choice([0, 1, 1, 2]))]

        # Heart rate every 30 minutes: lower overnight, higher in the day, spikes during bouts.
        for i in range(48):
            hour = i / 2
            circadian = -7 * math.cos((hour - 3) / 24 * 2 * math.pi)  # lowest ~03:00, highest ~15:00
            hr = resting + 6 + circadian + bump + rng.gauss(0, 3)
            if any(b <= hour < b + 0.75 for b in bouts):
                hr += rng.uniform(35, 55)
            add(MetricType.HEART_RATE, hr, at(day, hour))

        for hour in range(0, 24, 2):
            spo2 = 97.2 + rng.gauss(0, 0.8) - (0.8 if hour < 6 else 0)
            add(MetricType.SPO2, min(spo2, 100), at(day, hour))

        total_steps = 0.0
        for hour in range(7, 23):
            base = 350 if 9 <= hour <= 18 else 150
            s = max(0.0, rng.gauss(base, base * 0.5))
            if any(b <= hour < b + 1 for b in bouts):
                s += rng.uniform(2000, 3500)
            total_steps += s
            add(MetricType.STEPS, round(s), at(day, hour + 0.99))
        add(MetricType.ACTIVE_MINUTES, 15 + 40 * len(bouts) + rng.gauss(0, 8), at(day, 22.5))

        add(MetricType.SLEEP_DURATION, rng.gauss(7.1, 0.6) - (0.8 if in_episode else 0), at(day, 7))
        for hour in (8, 20):
            add(MetricType.SYSTOLIC_BP, rng.gauss(118, 6) + bump * 0.4, at(day, hour))
            add(MetricType.DIASTOLIC_BP, rng.gauss(76, 4) + bump * 0.2, at(day, hour))
        add(MetricType.BODY_TEMPERATURE, rng.gauss(36.6, 0.15) + (0.4 if in_episode else 0), at(day, 8.1))
        add(MetricType.RESPIRATORY_RATE, rng.gauss(14, 1.2) + (2 if in_episode else 0), at(day, 8.2))
        add(MetricType.BLOOD_GLUCOSE, rng.gauss(92, 7), at(day, 7.5))
        weight += rng.gauss(0, 0.15)
        add(MetricType.WEIGHT, weight, at(day, 7.4))
        day += timedelta(days=1)
    return res
