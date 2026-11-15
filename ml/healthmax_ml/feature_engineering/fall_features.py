"""Features describing a candidate fall-like event in a window of motion data.

A fall typically shows three phases in the acceleration magnitude (SVM, in g):
a free-fall dip below 1 g, a sharp impact peak, and a period of low movement
afterwards, usually with the body (and device) in a different orientation.
These quantities feed both the rule-based detector and the ML classifier, and
they are what the API reports as the explanation of a detection.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from healthmax_ml.constants import FALL_SAMPLE_RATE_HZ
from healthmax_ml.preprocessing.signals import low_pass, magnitude


@dataclass(slots=True)
class FallPhases:
    peak_index: int
    peak_time_s: float
    peak_svm_g: float  # impact magnitude
    min_pre_impact_svm_g: float  # lowest magnitude in the 1 s before impact
    free_fall_duration_s: float  # longest run below the free-fall threshold before impact
    post_impact_std_g: float  # movement in the 1.5 s after impact settles (lower = stiller)
    orientation_change_deg: float  # angle between gravity direction before and after
    pre_activity_std_g: float  # movement level in the 2 s before the event
    peak_gyro_rad_s: float | None

    def as_dict(self) -> dict[str, float | int | None]:
        return asdict(self)


FEATURE_NAMES = (
    "peak_svm_g",
    "min_pre_impact_svm_g",
    "free_fall_duration_s",
    "post_impact_std_g",
    "orientation_change_deg",
    "pre_activity_std_g",
    "svm_mean_g",
    "svm_std_g",
    "svm_range_g",
    "peak_gyro_rad_s",
)


def _unit(v: np.ndarray) -> np.ndarray:
    return v / (np.linalg.norm(v) + 1e-12)


def analyse(window: np.ndarray, fs: float = FALL_SAMPLE_RATE_HZ, free_fall_g: float = 0.6) -> FallPhases:
    """window: (t, 3) acc in g or (t, 6) acc + gyro."""
    acc = window[:, :3]
    svm = magnitude(acc)
    n = len(svm)
    peak = int(np.argmax(svm))
    pre_lo = max(0, peak - int(fs))
    pre = svm[pre_lo:peak] if peak > pre_lo else svm[: max(peak, 1)]
    below = pre < free_fall_g
    longest = run = 0
    for b in below:
        run = run + 1 if b else 0
        longest = max(longest, run)
    settle = min(n, peak + int(0.5 * fs))
    post = svm[settle : min(n, settle + int(1.5 * fs))]
    # Orientation from the gravity component (Butterworth low-pass) so impact transients don't skew it.
    grav = low_pass(acc, fs, cutoff_hz=0.5) if n > 30 else acc
    before = grav[max(0, pre_lo - int(fs)) : pre_lo] if pre_lo > 0 else grav[: max(1, int(0.5 * fs))]
    after = grav[settle:] if settle < n - 5 else grav[-5:]
    cosang = float(np.clip(np.dot(_unit(before.mean(axis=0)), _unit(after.mean(axis=0))), -1.0, 1.0))
    pre_act = svm[max(0, pre_lo - int(2 * fs)) : pre_lo]
    gyro_peak = float(magnitude(window[:, 3:6]).max()) if window.shape[1] >= 6 else None
    return FallPhases(
        peak_index=peak,
        peak_time_s=round(peak / fs, 3),
        peak_svm_g=float(svm[peak]),
        min_pre_impact_svm_g=float(pre.min()) if len(pre) else float(svm[peak]),
        free_fall_duration_s=round(longest / fs, 3),
        post_impact_std_g=float(post.std()) if len(post) > 2 else 0.0,
        orientation_change_deg=float(np.degrees(np.arccos(cosang))),
        pre_activity_std_g=float(pre_act.std()) if len(pre_act) > 2 else 0.0,
        peak_gyro_rad_s=gyro_peak,
    )


def feature_vector(window: np.ndarray, fs: float = FALL_SAMPLE_RATE_HZ) -> np.ndarray:
    ph = analyse(window, fs)
    svm = magnitude(window[:, :3])
    return np.array(
        [
            ph.peak_svm_g,
            ph.min_pre_impact_svm_g,
            ph.free_fall_duration_s,
            ph.post_impact_std_g,
            ph.orientation_change_deg,
            ph.pre_activity_std_g,
            float(svm.mean()),
            float(svm.std()),
            float(svm.max() - svm.min()),
            ph.peak_gyro_rad_s if ph.peak_gyro_rad_s is not None else 0.0,
        ],
        dtype=np.float32,
    )


def feature_matrix(windows: np.ndarray, fs: float = FALL_SAMPLE_RATE_HZ) -> np.ndarray:
    return np.stack([feature_vector(w, fs) for w in windows])
