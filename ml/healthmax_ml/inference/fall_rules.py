"""Transparent threshold-based detector for fall-like movement patterns.

The approach - free fall, then impact, then stillness and a changed posture - follows
the general threshold-based design described in the fall-detection literature
(e.g. Bourke et al., 2007, Gait & Posture). The thresholds below are configurable
defaults chosen for this project; they are NOT taken from, or validated by, that work.

Output is a *fall-like pattern*, never a confirmed fall: every event is reviewed by a person.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from healthmax_ml.feature_engineering.fall_features import FallPhases, analyse


@dataclass(frozen=True, slots=True)
class RuleThresholds:
    impact_g: float = 2.5  # peak acceleration magnitude
    free_fall_g: float = 0.6  # magnitude counted as free fall
    min_free_fall_s: float = 0.06
    stillness_std_g: float = 0.25  # movement after impact below this = still
    orientation_change_deg: float = 45.0


@dataclass(slots=True)
class RuleResult:
    fall_like: bool
    score: float  # 0..1: weighted share of criteria met, with margin
    criteria: list[dict[str, Any]] = field(default_factory=list)
    phases: FallPhases | None = None


def _criterion(name: str, label: str, value: float, threshold: float, above: bool, weight: float) -> dict[str, Any]:
    met = value >= threshold if above else value <= threshold
    # margin in [0, 1]: how far past the threshold, relative to the threshold
    margin = (value - threshold) / threshold if above else (threshold - value) / max(threshold, 1e-6)
    return {
        "name": name,
        "description": label,
        "value": round(float(value), 3),
        "threshold": threshold,
        "met": bool(met),
        "weight": weight,
        "strength": round(float(np.clip(0.5 + margin, 0.0, 1.0)) if met else 0.0, 3),
    }


def evaluate(window: np.ndarray, fs: float, t: RuleThresholds | None = None) -> RuleResult:
    t = t or RuleThresholds()
    ph = analyse(window, fs, free_fall_g=t.free_fall_g)
    crit = [
        _criterion("impact", "Sharp impact (peak acceleration, g)", ph.peak_svm_g, t.impact_g, True, 0.4),
        _criterion(
            "free_fall", "Free-fall phase before impact (s)", ph.free_fall_duration_s, t.min_free_fall_s, True, 0.2
        ),
        _criterion(
            "stillness",
            "Little movement after impact (variation, g)",
            ph.post_impact_std_g,
            t.stillness_std_g,
            False,
            0.2,
        ),
        _criterion(
            "posture", "Posture changed (degrees)", ph.orientation_change_deg, t.orientation_change_deg, True, 0.2
        ),
    ]
    score = sum(float(c["weight"]) * float(c["strength"]) for c in crit)
    impact_met = bool(crit[0]["met"])
    support = sum(bool(c["met"]) for c in crit[1:])
    return RuleResult(fall_like=impact_met and support >= 2, score=round(min(score, 1.0), 3), criteria=crit, phases=ph)
