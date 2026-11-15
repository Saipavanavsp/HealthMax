"""WISDM v1.1 loader (Kwapisz et al., 2010): 36 users, phone in front trouser pocket,
accelerometer only, nominally 20 Hz, values in m/s^2.

Records are converted to g, resampled to 50 Hz and windowed exactly like UCI HAR so the
same feature extractor applies (accelerometer-only features). Jogging has no UCI HAR
counterpart and is dropped; WISDM has no "lying" class.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from healthmax_ml.constants import ACTIVITY_LABELS, GRAVITY_MS2, HAR_SAMPLE_RATE_HZ, HAR_STEP, HAR_WINDOW
from healthmax_ml.datasets.download import RAW_DIR
from healthmax_ml.datasets.uci_har import HARSplit
from healthmax_ml.preprocessing.signals import resample, sliding_windows

WISDM_HZ = 20.0
LABEL_MAP = {
    "Walking": "walking",
    "Upstairs": "walking_upstairs",
    "Downstairs": "walking_downstairs",
    "Sitting": "sitting",
    "Standing": "standing",
}


def parse_raw(path: Path) -> list[tuple[int, str, float, float, float, float]]:
    """Tolerant parser: the raw file has records split/merged across lines and some malformed rows."""
    rows: list[tuple[int, str, float, float, float, float]] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for rec in text.replace("\n", ";").split(";"):
        parts = [p.strip() for p in rec.split(",")]
        if len(parts) < 6 or not parts[0]:
            continue
        try:
            rows.append((int(parts[0]), parts[1], float(parts[2]), float(parts[3]), float(parts[4]), float(parts[5])))
        except ValueError:
            continue
    return rows


def load(root: Path | None = None, max_gap_s: float = 1.0) -> HARSplit:
    root = root or RAW_DIR / "wisdm" / "WISDM_ar_v1.1"
    path = root / "WISDM_ar_v1.1_raw.txt"
    if not path.exists():
        raise FileNotFoundError(f"WISDM not found at {path}. Run: python -m healthmax_ml.datasets.download wisdm")
    rows = parse_raw(path)
    Xs: list[np.ndarray] = []
    ys: list[int] = []
    subj: list[int] = []
    # Split into contiguous segments: same user + activity, timestamps increasing without big gaps.
    seg: list[tuple[float, float, float]] = []
    key: tuple[int, str] | None = None
    last_ts = 0.0

    def flush() -> None:
        if key is None or key[1] not in LABEL_MAP or len(seg) < int(WISDM_HZ * 3):
            return
        sig = np.asarray(seg, dtype=np.float64) / GRAVITY_MS2
        sig50 = resample(sig, WISDM_HZ, HAR_SAMPLE_RATE_HZ)
        w = sliding_windows(sig50, HAR_WINDOW, HAR_STEP)
        if len(w):
            Xs.append(w.astype(np.float32))
            ys.extend([ACTIVITY_LABELS.index(LABEL_MAP[key[1]])] * len(w))
            subj.extend([key[0]] * len(w))

    for user, act, ts, x, y, z in rows:
        ts_s = ts / 1e9
        new_key = (user, act)
        gap = ts_s - last_ts
        if new_key != key or gap <= 0 or gap > max_gap_s:
            flush()
            seg = []
            key = new_key
        seg.append((x, y, z))
        last_ts = ts_s
    flush()
    return HARSplit(np.concatenate(Xs), np.asarray(ys), np.asarray(subj))
