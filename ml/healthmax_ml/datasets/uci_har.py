"""UCI HAR loader (Anguita et al., 2013): 30 subjects, waist-mounted smartphone, 50 Hz.

Returns raw windows of shape (n, 128, 6): total acceleration (g, incl. gravity) and
body gyroscope (rad/s) - the two signals a deployed phone/wearable can provide
directly. The provided split is subject-disjoint (21 train / 9 test subjects).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from healthmax_ml.datasets.download import RAW_DIR, UCI_SIGNALS


@dataclass(slots=True)
class HARSplit:
    X: np.ndarray  # (n, 128, 6)
    y: np.ndarray  # (n,) 0..5 indexes into constants.ACTIVITY_LABELS
    subjects: np.ndarray  # (n,)


def default_root() -> Path:
    return RAW_DIR / "uci_har" / "UCI HAR Dataset"


def load_split(split: str, root: Path | None = None) -> HARSplit:
    root = root or default_root()
    if not (root / split).exists():
        raise FileNotFoundError(f"UCI HAR not found at {root}. Run: python -m healthmax_ml.datasets.download uci_har")
    channels = [np.loadtxt(root / split / "Inertial Signals" / f"{sig}_{split}.txt") for sig in UCI_SIGNALS]
    X = np.stack(channels, axis=2).astype(np.float32)
    y = np.loadtxt(root / split / f"y_{split}.txt", dtype=int) - 1
    subjects = np.loadtxt(root / split / f"subject_{split}.txt", dtype=int)
    return HARSplit(X, y, subjects)


def continuous_recordings(split: HARSplit, max_seconds: float = 60.0) -> list[dict[str, object]]:
    """Rebuild continuous signals from 50 %-overlapping windows (take the first half of each window
    within a run of consecutive windows from the same subject and activity). Used to create demo
    recordings from *test* subjects only."""
    recs: list[dict[str, object]] = []
    i = 0
    n = len(split.y)
    while i < n:
        j = i
        while j + 1 < n and split.subjects[j + 1] == split.subjects[i] and split.y[j + 1] == split.y[i]:
            j += 1
        parts = [split.X[k, :64] for k in range(i, j)] + [split.X[j]]
        sig = np.concatenate(parts, axis=0)
        recs.append(
            {
                "subject": int(split.subjects[i]),
                "label": int(split.y[i]),
                "signal": sig[: int(max_seconds * 50)],
            }
        )
        i = j + 1
    return recs
