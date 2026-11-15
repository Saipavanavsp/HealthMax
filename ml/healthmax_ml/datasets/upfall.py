"""UP-Fall Detection Dataset loader (Martinez-Villasenor et al., Sensors 19(9):1988, 2019).

17 young healthy adults, 11 activities x 3 trials. We use the **belt (waist) IMU**: acceleration in g
and angular velocity in deg/s (converted to rad/s), sampled at ~20 Hz with irregular timestamps
(resampled onto a 50 Hz grid). The last CSV column tags what the person is doing at each sample, so
inside a fall trial the actual fall segment is known (e.g. standing -> falling -> lying).

Activities: 1 falling forward using hands, 2 falling forward using knees, 3 falling backwards,
4 falling sideward, 5 falling sitting in an empty chair, 6 walking, 7 standing, 8 sitting,
9 picking up an object, 10 jumping, 11 laying.

Terms: publicly available from the authors; cite the paper. No explicit data licence is stated, so the
raw data stays local (git-ignored) and no UP-Fall signal is redistributed in this repository.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from healthmax_ml.constants import FALL_SAMPLE_RATE_HZ, FALL_WINDOW_SECONDS
from healthmax_ml.datasets.download import RAW_DIR
from healthmax_ml.preprocessing.signals import magnitude, resample_timestamps, sliding_windows

ACTIVITIES = {
    1: "fall_forward_hands",
    2: "fall_forward_knees",
    3: "fall_backwards",
    4: "fall_sideward",
    5: "fall_sitting_empty_chair",
    6: "walking",
    7: "standing",
    8: "sitting",
    9: "picking_up_object",
    10: "jumping",
    11: "laying",
}
FALL_IDS = {1, 2, 3, 4, 5}
BELT_ACC = [15, 16, 17]  # column indexes in the CSV (after the two header rows)
BELT_GYRO = [18, 19, 20]


@dataclass(slots=True)
class Recording:
    subject: int
    activity: int
    trial: int
    signal: np.ndarray  # (n, 6) at 50 Hz: acc g, gyro rad/s
    tags: np.ndarray  # (n,) activity tag per resampled sample
    fall: bool

    @property
    def duration_s(self) -> float:
        return len(self.signal) / FALL_SAMPLE_RATE_HZ

    def fall_span_s(self) -> tuple[float, float] | None:
        """Start/end (s) of the samples tagged as the fall activity itself."""
        idx = np.flatnonzero(self.tags == self.activity) if self.fall else np.array([])
        if len(idx) == 0:
            return None
        return idx[0] / FALL_SAMPLE_RATE_HZ, idx[-1] / FALL_SAMPLE_RATE_HZ


def default_root() -> Path:
    return RAW_DIR / "upfall"


def available(root: Path | None = None) -> bool:
    return ((root or default_root()) / "manifest.json").exists()


def _parse_time(s: str) -> float:
    return datetime.fromisoformat(s.strip()).timestamp()


COMPLETE_FILE = "CompleteDataSet.csv"  # the authors' single-file "Complete Downloads > Data Set"


def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, header=None, skiprows=2, dtype=str, keep_default_na=False)


def read_trial(path: Path, subject: int, activity: int, trial: int) -> Recording | None:
    return _from_frame(_read(path), subject, activity, trial)


def read_complete(path: Path) -> list[Recording]:
    """Split the consolidated file into trials using its Subject / Activity / Trial columns (the last
    four columns are Subject, Activity, Trial, Tag, exactly as in the per-trial files)."""
    df = _read(path)
    keys = df.iloc[:, -4:-1].apply(pd.to_numeric, errors="coerce")
    df = df[keys.notna().all(axis=1).to_numpy()]
    keys = keys.loc[df.index].astype(int)
    recs: list[Recording] = []
    for (s, a, tr), part in df.groupby([keys.iloc[:, 0], keys.iloc[:, 1], keys.iloc[:, 2]], sort=True):
        if 1 <= s <= 17 and a in ACTIVITIES:
            rec = _from_frame(part, int(s), int(a), int(tr))
            if rec is not None:
                recs.append(rec)
    return recs


def _from_frame(df: pd.DataFrame, subject: int, activity: int, trial: int) -> Recording | None:
    if df.empty:
        return None
    t = np.array([_parse_time(v) for v in df.iloc[:, 0]], dtype=np.float64)
    cols = BELT_ACC + BELT_GYRO
    raw = df.iloc[:, cols].apply(pd.to_numeric, errors="coerce")
    tag = pd.to_numeric(df.iloc[:, -1], errors="coerce")
    ok = np.isfinite(t) & raw.notna().all(axis=1).to_numpy() & tag.notna().to_numpy()
    if ok.sum() < 20:
        return None
    t, sig, tg = t[ok], raw.to_numpy(dtype=np.float64)[ok], tag.to_numpy()[ok]
    order = np.argsort(t)
    t, sig, tg = t[order], sig[order], tg[order]
    keep = np.concatenate([[True], np.diff(t) > 0])  # drop duplicate timestamps
    t, sig, tg = t[keep], sig[keep], tg[keep]
    sig[:, 3:] = np.deg2rad(sig[:, 3:])
    sig50 = resample_timestamps(t, sig, FALL_SAMPLE_RATE_HZ)
    grid = np.arange(len(sig50)) / FALL_SAMPLE_RATE_HZ
    tags50 = tg[np.clip(np.searchsorted(t - t[0], grid), 0, len(tg) - 1)].astype(int)
    return Recording(subject, activity, trial, sig50.astype(np.float32), tags50, activity in FALL_IDS)


def load_recordings(root: Path | None = None) -> list[Recording]:
    root = root or default_root()
    if not available(root):
        raise FileNotFoundError(f"UP-Fall not found at {root}. Run: python -m healthmax_ml.datasets.download upfall")
    if (root / COMPLETE_FILE).exists():
        return read_complete(root / COMPLETE_FILE)
    recs: list[Recording] = []
    for s in range(1, 18):
        for a in range(1, 12):
            for tr in range(1, 4):
                p = root / f"Subject{s}" / f"Activity{a}" / f"Trial{tr}" / f"Subject{s}Activity{a}Trial{tr}.csv"
                rec = read_trial(p, s, a, tr) if p.exists() else None
                if rec is not None:
                    recs.append(rec)
    return recs


def _centred(signal: np.ndarray, centre: int, n: int) -> np.ndarray:
    start = centre - n // 2
    idx = np.clip(np.arange(start, start + n), 0, len(signal) - 1)  # edge-pad short recordings
    return signal[idx]


def windows(recs: list[Recording]) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """6 s windows at 50 Hz. Fall trials: one window centred on the impact peak inside the tagged fall
    segment. Other activities: windows every 3 s. Returns (X, y, subjects, activity names)."""
    n = int(FALL_WINDOW_SECONDS * FALL_SAMPLE_RATE_HZ)
    X: list[np.ndarray] = []
    y: list[int] = []
    subj: list[int] = []
    kinds: list[str] = []
    for r in recs:
        if r.fall:
            idx = np.flatnonzero(r.tags == r.activity)
            if len(idx) == 0:
                continue
            lo = max(0, idx[0] - FALL_SAMPLE_RATE_HZ)
            hi = min(len(r.signal), idx[-1] + FALL_SAMPLE_RATE_HZ)
            peak = lo + int(np.argmax(magnitude(r.signal[lo:hi, :3])))
            ws = [_centred(r.signal, peak, n)]
        else:
            ws = list(sliding_windows(r.signal, n, n // 2)) or [_centred(r.signal, len(r.signal) // 2, n)]
        for w in ws:
            X.append(w)
            y.append(int(r.fall))
            subj.append(r.subject)
            kinds.append(ACTIVITIES[r.activity])
    return np.stack(X).astype(np.float32), np.asarray(y), np.asarray(subj), kinds
