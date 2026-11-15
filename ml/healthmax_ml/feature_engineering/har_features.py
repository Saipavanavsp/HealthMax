"""Hand-crafted features for activity windows (time and frequency domain).

Input: windows shaped (n, 128, 6) = [acc_x, acc_y, acc_z (g, incl. gravity), gyro_x, gyro_y, gyro_z (rad/s)]
at 50 Hz. The same function is used for training and for API inference.

``acc_only=True`` drops gyroscope features (for accelerometer-only datasets such as WISDM).
"""

from __future__ import annotations

import numpy as np

from healthmax_ml.constants import HAR_SAMPLE_RATE_HZ

_AXES = ("x", "y", "z")
_STATS = ("mean", "std", "min", "max", "p10", "p25", "p50", "p75", "p90", "iqr", "mad", "energy", "zcr")


def _stats(x: np.ndarray) -> np.ndarray:
    """x: (n, t) -> (n, len(_STATS))."""
    p10, p25, p50, p75, p90 = np.percentile(x, [10, 25, 50, 75, 90], axis=1)
    mean = x.mean(axis=1)
    centered = x - mean[:, None]
    zcr = (np.diff(np.signbit(centered), axis=1) != 0).mean(axis=1)
    return np.column_stack(
        [
            mean,
            x.std(axis=1),
            x.min(axis=1),
            x.max(axis=1),
            p10,
            p25,
            p50,
            p75,
            p90,
            p75 - p25,
            np.median(np.abs(x - p50[:, None]), axis=1),
            (x**2).mean(axis=1),
            zcr,
        ]
    )


def _spectral(x: np.ndarray, fs: float) -> np.ndarray:
    """Dominant frequency, spectral energy in bands, spectral entropy. x: (n, t)."""
    x = x - x.mean(axis=1, keepdims=True)
    spec = np.abs(np.fft.rfft(x, axis=1)) ** 2
    freqs = np.fft.rfftfreq(x.shape[1], d=1.0 / fs)
    total = spec.sum(axis=1) + 1e-12
    dom = freqs[np.argmax(spec[:, 1:], axis=1) + 1]
    bands = [(0.0, 1.0), (1.0, 3.0), (3.0, 6.0), (6.0, 12.0), (12.0, fs / 2 + 1e-9)]
    band_e = [spec[:, (freqs >= lo) & (freqs < hi)].sum(axis=1) / total for lo, hi in bands]
    p = spec / total[:, None]
    entropy = -(p * np.log(p + 1e-12)).sum(axis=1) / np.log(p.shape[1])
    return np.column_stack([dom, *band_e, entropy])


_SPEC_NAMES = ("dom_freq", "band_0_1", "band_1_3", "band_3_6", "band_6_12", "band_12_up", "spec_entropy")


def feature_names(acc_only: bool = False) -> list[str]:
    names: list[str] = []
    sensors = [("acc", 0)] if acc_only else [("acc", 0), ("gyro", 3)]
    for sensor, _ in sensors:
        for ax in (*_AXES, "mag"):
            names += [f"{sensor}_{ax}_{s}" for s in _STATS]
            names += [f"{sensor}_{ax}_{s}" for s in _SPEC_NAMES]
        names += [f"{sensor}_corr_{a}{b}" for a, b in (("x", "y"), ("x", "z"), ("y", "z"))]
    # Orientation of gravity (mean acc direction) - separates sitting / standing / lying.
    names += ["grav_angle_x", "grav_angle_y", "grav_angle_z", "acc_jerk_mean", "acc_jerk_std"]
    return names


def _corr(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = a - a.mean(axis=1, keepdims=True)
    b = b - b.mean(axis=1, keepdims=True)
    denom = np.sqrt((a**2).sum(axis=1) * (b**2).sum(axis=1)) + 1e-12
    return (a * b).sum(axis=1) / denom


def extract(windows: np.ndarray, acc_only: bool = False, fs: float = HAR_SAMPLE_RATE_HZ) -> np.ndarray:
    """windows: (n, t, 6) or (n, t, 3) when acc_only. Returns (n, len(feature_names(acc_only)))."""
    if windows.ndim != 3:
        raise ValueError("windows must be 3-D (n, t, channels)")
    blocks: list[np.ndarray] = []
    sensors = [0] if acc_only else [0, 3]
    for off in sensors:
        xyz = windows[:, :, off : off + 3]
        mag = np.sqrt((xyz**2).sum(axis=2))
        for ch in (xyz[:, :, 0], xyz[:, :, 1], xyz[:, :, 2], mag):
            blocks += [_stats(ch), _spectral(ch, fs)]
        blocks.append(
            np.column_stack(
                [
                    _corr(xyz[:, :, 0], xyz[:, :, 1]),
                    _corr(xyz[:, :, 0], xyz[:, :, 2]),
                    _corr(xyz[:, :, 1], xyz[:, :, 2]),
                ]
            )
        )
    acc = windows[:, :, 0:3]
    g = acc.mean(axis=1)
    g_norm = g / (np.linalg.norm(g, axis=1, keepdims=True) + 1e-12)
    angles = np.degrees(np.arccos(np.clip(g_norm, -1.0, 1.0)))
    jerk = np.linalg.norm(np.diff(acc, axis=1), axis=2) * fs
    blocks.append(np.column_stack([angles, jerk.mean(axis=1), jerk.std(axis=1)]))
    out = np.hstack(blocks)
    return out.astype(np.float32)
