"""Catalogue of supported health metrics.

Each metric has one canonical unit (everything is stored in it), accepted
input units with conversions, *plausibility* limits used to reject values that
are physically impossible or obvious entry errors, and *default display
thresholds*.

Default thresholds are commonly quoted adult reference ranges, used only to
highlight readings for a person to look at. They are not diagnostic criteria.
Patients and clinicians can change them per patient.
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from dataclasses import dataclass, field


class MetricType(enum.StrEnum):
    HEART_RATE = "heart_rate"
    SPO2 = "spo2"
    SYSTOLIC_BP = "systolic_bp"
    DIASTOLIC_BP = "diastolic_bp"
    RESPIRATORY_RATE = "respiratory_rate"
    BODY_TEMPERATURE = "body_temperature"
    BLOOD_GLUCOSE = "blood_glucose"
    WEIGHT = "weight"
    STEPS = "steps"
    ACTIVE_MINUTES = "active_minutes"
    SLEEP_DURATION = "sleep_duration"


class Aggregation(enum.StrEnum):
    MEAN = "mean"  # e.g. heart rate: daily value is the mean of readings
    SUM = "sum"  # e.g. steps: daily value is the total


class Category(enum.StrEnum):
    VITAL = "vital_sign"
    BODY = "body"
    ACTIVITY = "activity"
    SLEEP = "sleep"


@dataclass(frozen=True, slots=True)
class MetricDef:
    type: MetricType
    label: str
    unit: str
    category: Category
    aggregation: Aggregation
    plausible_min: float
    plausible_max: float
    default_low: float | None = None
    default_high: float | None = None
    decimals: int = 0
    # alternative unit -> converter into the canonical unit
    conversions: dict[str, Callable[[float], float]] = field(default_factory=dict)


def _f_to_c(v: float) -> float:
    return (v - 32.0) * 5.0 / 9.0


METRICS: dict[MetricType, MetricDef] = {
    m.type: m
    for m in [
        MetricDef(MetricType.HEART_RATE, "Heart rate", "bpm", Category.VITAL, Aggregation.MEAN, 20, 250, 50, 110),
        MetricDef(MetricType.SPO2, "Blood oxygen (SpO₂)", "%", Category.VITAL, Aggregation.MEAN, 50, 100, 92, None),
        MetricDef(
            MetricType.SYSTOLIC_BP,
            "Systolic blood pressure",
            "mmHg",
            Category.VITAL,
            Aggregation.MEAN,
            50,
            260,
            90,
            140,
        ),
        MetricDef(
            MetricType.DIASTOLIC_BP,
            "Diastolic blood pressure",
            "mmHg",
            Category.VITAL,
            Aggregation.MEAN,
            30,
            160,
            60,
            90,
        ),
        MetricDef(
            MetricType.RESPIRATORY_RATE,
            "Respiratory rate",
            "breaths/min",
            Category.VITAL,
            Aggregation.MEAN,
            4,
            60,
            10,
            24,
        ),
        MetricDef(
            MetricType.BODY_TEMPERATURE,
            "Body temperature",
            "°C",
            Category.VITAL,
            Aggregation.MEAN,
            30,
            45,
            35.5,
            38.0,
            decimals=1,
            conversions={"degC": lambda v: v, "C": lambda v: v, "°F": _f_to_c, "degF": _f_to_c, "F": _f_to_c},
        ),
        MetricDef(
            MetricType.BLOOD_GLUCOSE,
            "Blood glucose",
            "mg/dL",
            Category.VITAL,
            Aggregation.MEAN,
            20,
            600,
            70,
            180,
            conversions={"mmol/L": lambda v: v * 18.016},
        ),
        MetricDef(
            MetricType.WEIGHT,
            "Body weight",
            "kg",
            Category.BODY,
            Aggregation.MEAN,
            1,
            400,
            decimals=1,
            conversions={"lb": lambda v: v * 0.45359237, "lbs": lambda v: v * 0.45359237},
        ),
        MetricDef(MetricType.STEPS, "Steps", "steps", Category.ACTIVITY, Aggregation.SUM, 0, 100_000),
        MetricDef(MetricType.ACTIVE_MINUTES, "Active minutes", "min", Category.ACTIVITY, Aggregation.SUM, 0, 1440),
        MetricDef(
            MetricType.SLEEP_DURATION,
            "Sleep duration",
            "h",
            Category.SLEEP,
            Aggregation.SUM,
            0,
            24,
            decimals=1,
            conversions={"min": lambda v: v / 60.0, "hours": lambda v: v, "hr": lambda v: v},
        ),
    ]
}


class UnitError(ValueError):
    pass


class PlausibilityError(ValueError):
    pass


def get_metric(metric: MetricType | str) -> MetricDef:
    return METRICS[MetricType(metric)]


def to_canonical(metric: MetricType | str, value: float, unit: str | None) -> float:
    """Convert ``value`` given in ``unit`` into the metric's canonical unit."""
    m = get_metric(metric)
    if unit is None or unit.strip() == "" or unit.strip() == m.unit:
        return value
    conv = m.conversions.get(unit.strip())
    if conv is None:
        accepted = ", ".join([m.unit, *m.conversions])
        raise UnitError(f"Unit '{unit}' is not supported for {m.label}. Accepted: {accepted}")
    return conv(value)


def check_plausible(metric: MetricType | str, value: float) -> float:
    m = get_metric(metric)
    if value != value or value in (float("inf"), float("-inf")):  # NaN / inf
        raise PlausibilityError("Value must be a finite number")
    if not (m.plausible_min <= value <= m.plausible_max):
        raise PlausibilityError(
            f"{m.label} of {value:g} {m.unit} is outside the accepted range "
            f"{m.plausible_min:g} to {m.plausible_max:g} {m.unit}; check the value and unit"
        )
    return round(value, 4)


def normalize(metric: MetricType | str, value: float, unit: str | None) -> float:
    return check_plausible(metric, to_canonical(metric, value, unit))
