"""MobiAct v2 loader (Vavoulas et al., 2016) for fall-like event training.

MobiAct must be requested from the authors (BMI lab, Hellenic Mediterranean University)
and cannot be downloaded automatically. Place the "Annotated Data" folder at
``ml/datasets/raw/mobiact/Annotated Data`` (see docs/ml.md).

Expected file layout and columns (MobiAct v2 annotated CSV)::

    Annotated Data/<CODE>/<CODE>_<subject>_<trial>_annotated.csv
    timestamp,rel_time,acc_x,acc_y,acc_z,gyro_x,gyro_y,gyro_z,azimuth,pitch,roll,label

Acceleration is in m/s^2, angular rate in rad/s, sampling is irregular (~87-200 Hz).
Fall codes: FOL (forward-lying), FKL (front-knees-lying), BSC (back-sitting-chair),
SDL (sideward-lying). All other codes are activities of daily living.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import numpy as np

from healthmax_ml.constants import FALL_SAMPLE_RATE_HZ, FALL_WINDOW_SECONDS, GRAVITY_MS2
from healthmax_ml.datasets.download import RAW_DIR
from healthmax_ml.preprocessing.signals import magnitude, resample_timestamps, sliding_windows

FALL_CODES = {"FOL", "FKL", "BSC", "SDL"}
_NAME = re.compile(r"^([A-Z]{3})_(\d+)_(\d+)_annotated\.csv$")


def default_root() -> Path:
    return RAW_DIR / "mobiact" / "Annotated Data"


def available(root: Path | None = None) -> bool:
    root = root or default_root()
    return root.exists() and any(root.rglob("*_annotated.csv"))


def read_file(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Returns (t_seconds, signal[n, 6]) with acc converted to g."""
    t: list[float] = []
    rows: list[list[float]] = []
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t.append(float(r["rel_time"]))
            rows.append([float(r[k]) for k in ("acc_x", "acc_y", "acc_z", "gyro_x", "gyro_y", "gyro_z")])
    sig = np.asarray(rows, dtype=np.float64)
    sig[:, :3] /= GRAVITY_MS2
    return np.asarray(t), sig


def load_fall_windows(root: Path | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """6-second windows at 50 Hz. Falls: one window centred on the impact peak. ADLs: windows every 3 s.
    Returns (X[n, 300, 6], y[n] 1=fall, subjects[n], codes[n])."""
    root = root or default_root()
    n = int(FALL_WINDOW_SECONDS * FALL_SAMPLE_RATE_HZ)
    X: list[np.ndarray] = []
    y: list[int] = []
    subj: list[int] = []
    codes: list[str] = []
    for path in sorted(root.rglob("*_annotated.csv")):
        m = _NAME.match(path.name)
        if not m:
            continue
        code, subject = m.group(1), int(m.group(2))
        t, sig = read_file(path)
        if len(t) < 10:
            continue
        sig50 = resample_timestamps(t, sig, FALL_SAMPLE_RATE_HZ)
        if len(sig50) < n:
            continue
        if code in FALL_CODES:
            peak = int(np.argmax(magnitude(sig50[:, :3])))
            start = int(np.clip(peak - n // 2, 0, len(sig50) - n))
            windows = sig50[start : start + n][None]
        else:
            windows = sliding_windows(sig50, n, n // 2)
        for w in windows:
            X.append(w.astype(np.float32))
            y.append(int(code in FALL_CODES))
            subj.append(subject)
            codes.append(code)
    if not X:
        raise FileNotFoundError(f"No MobiAct annotated files found under {root}")
    return np.stack(X), np.asarray(y), np.asarray(subj), codes
