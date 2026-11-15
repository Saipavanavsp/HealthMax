"""Signal preprocessing: validation, unit conversion, resampling and windowing (numpy only)."""

from __future__ import annotations

from typing import Literal

import numpy as np

from healthmax_ml.constants import GRAVITY_MS2

AccUnit = Literal["g", "m/s2"]


class SignalError(ValueError):
    """Input signal is unusable (shape, length, non-finite values)."""


def as_matrix(samples: object, n_cols: int, name: str) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != n_cols:
        raise SignalError(f"{name} must be a list of [x, y, z] samples")
    if not np.all(np.isfinite(arr)):
        raise SignalError(f"{name} contains non-finite values")
    return arr


def acc_to_g(acc: np.ndarray, unit: AccUnit) -> np.ndarray:
    return acc / GRAVITY_MS2 if unit == "m/s2" else acc


def resample(signal: np.ndarray, src_hz: float, dst_hz: float) -> np.ndarray:
    """Linear-interpolation resampling of an (n, c) signal sampled uniformly at ``src_hz``."""
    if src_hz <= 0 or dst_hz <= 0:
        raise SignalError("sample rates must be positive")
    if abs(src_hz - dst_hz) < 1e-9:
        return signal
    n = signal.shape[0]
    duration = (n - 1) / src_hz
    t_src = np.arange(n) / src_hz
    n_dst = int(np.floor(duration * dst_hz)) + 1
    t_dst = np.arange(n_dst) / dst_hz
    return np.column_stack([np.interp(t_dst, t_src, signal[:, c]) for c in range(signal.shape[1])])


def resample_timestamps(t_seconds: np.ndarray, signal: np.ndarray, dst_hz: float) -> np.ndarray:
    """Resample an irregularly timed signal (e.g. MobiAct) onto a uniform grid."""
    order = np.argsort(t_seconds)
    t = t_seconds[order] - t_seconds[order][0]
    s = signal[order]
    grid = np.arange(0.0, t[-1], 1.0 / dst_hz)
    return np.column_stack([np.interp(grid, t, s[:, c]) for c in range(s.shape[1])])


def sliding_windows(signal: np.ndarray, window: int, step: int) -> np.ndarray:
    """(n, c) -> (n_windows, window, c). Trailing samples that don't fill a window are dropped."""
    n = signal.shape[0]
    if n < window:
        return np.empty((0, window, signal.shape[1]))
    starts = range(0, n - window + 1, step)
    return np.stack([signal[s : s + window] for s in starts])


def low_pass(signal: np.ndarray, sample_hz: float, cutoff_hz: float = 0.3, order: int = 3) -> np.ndarray:
    """Zero-phase Butterworth low-pass (SciPy ``filtfilt``) per channel.

    With the default 0.3 Hz cut-off this separates the gravity component of acceleration from body
    movement (the same idea UCI HAR used to derive its body/gravity signals)."""
    from scipy.signal import butter, filtfilt

    b, a = butter(order, cutoff_hz / (sample_hz / 2), btype="low")
    padlen = min(3 * max(len(a), len(b)), signal.shape[0] - 1)
    if padlen < 1:
        return signal.copy()
    return filtfilt(b, a, signal, axis=0, padlen=padlen)


def magnitude(xyz: np.ndarray) -> np.ndarray:
    return np.sqrt(np.sum(xyz**2, axis=-1))
