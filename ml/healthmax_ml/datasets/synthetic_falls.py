"""SYNTHETIC fall / daily-activity motion windows - demonstration only.

Used when MobiAct is not available. Signals are generated from simple physical
sketches (gravity vector, gait oscillation, free-fall dip, impact spike, posture
change, sensor noise, random device orientation). They are NOT recordings of people,
and a model trained or evaluated on them says nothing about real-world fall
detection performance. Everything produced here is labelled synthetic downstream.

Hard negatives are included on purpose (jumping, sitting down hard, dropping the
phone onto a table, lying down slowly) so the classifier cannot rely on one cue.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from healthmax_ml.constants import FALL_SAMPLE_RATE_HZ, FALL_WINDOW_SECONDS

FALL_KINDS = ("fall_forward", "fall_backward", "fall_sideways")
ADL_KINDS = ("standing", "walking", "sit_down_hard", "lie_down_slowly", "jump", "phone_drop", "stumble_recover")


@dataclass(slots=True)
class SyntheticSet:
    X: np.ndarray  # (n, 300, 6) acc g + gyro rad/s
    y: np.ndarray  # 1 = fall-like, 0 = ADL
    kinds: list[str]
    groups: np.ndarray  # synthetic "participant" ids for grouped splits


def _rotation(rng: np.random.Generator) -> np.ndarray:
    q = rng.normal(size=4)
    q /= np.linalg.norm(q)
    w, x, y, z = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def _smoothstep(n: int) -> np.ndarray:
    s = np.linspace(0, 1, n)
    return s * s * (3 - 2 * s)


def _one(kind: str, rng: np.random.Generator, person: dict[str, float]) -> np.ndarray:
    fs = FALL_SAMPLE_RATE_HZ
    n = int(FALL_WINDOW_SECONDS * fs)
    t = np.arange(n) / fs
    up = np.array([0.0, 0.0, 1.0])
    g = np.tile(up, (n, 1))  # gravity direction in body frame (1 g)
    dyn = np.zeros((n, 3))
    gyro = np.zeros((n, 3))
    ev = int(rng.uniform(2.2, 3.4) * fs)  # event time

    def gait(a: int, b: int, amp: float) -> None:
        f = person["cadence"]
        tt = t[a:b]
        dyn[a:b, 2] += amp * np.sin(2 * np.pi * f * tt + rng.uniform(0, 6))
        dyn[a:b, 0] += 0.5 * amp * np.sin(np.pi * f * tt + rng.uniform(0, 6))
        gyro[a:b, 1] += 1.2 * amp * np.sin(np.pi * f * tt)

    def posture_change(a: int, dur: int, to: np.ndarray) -> None:
        to = to / np.linalg.norm(to)
        s = _smoothstep(dur)[:, None]
        seg = (1 - s) * up + s * to
        g[a : a + dur] = seg / np.linalg.norm(seg, axis=1, keepdims=True)
        g[a + dur :] = to
        gyro[a : a + dur, 0] += rng.uniform(1.0, 3.0)

    def free_fall_and_impact(a: int, ff: float, peak: float) -> int:
        k = max(2, int(ff * fs))
        g[a : a + k] *= rng.uniform(0.05, 0.4)  # near weightless
        i = a + k
        width = int(rng.integers(2, 5))
        dyn[i : i + width] += (
            peak * np.array([rng.normal(0, 0.4), rng.normal(0, 0.4), 1.0])[None, :] * np.hanning(width + 2)[1:-1, None]
        )
        gyro[a : i + width] += rng.normal(0, 3.0, size=(i + width - a, 3))
        return i + width

    if kind in FALL_KINDS:
        if rng.random() < 0.6:
            gait(0, ev - 10, person["gait_amp"])
        end = free_fall_and_impact(ev, rng.uniform(0.15, 0.5), rng.uniform(2.6, 6.5))
        to = {"fall_forward": [1, 0, 0.1], "fall_backward": [-1, 0, 0.1], "fall_sideways": [0, 1, 0.1]}[kind]
        posture_change(ev - 5, max(6, end - ev + 5), np.array(to, dtype=float) + rng.normal(0, 0.15, 3))
        if rng.random() < 0.3:  # some movement after the fall (trying to get up)
            dyn[end + int(1.5 * fs) : end + int(2.2 * fs)] += rng.normal(
                0, 0.3, size=(len(dyn[end + int(1.5 * fs) : end + int(2.2 * fs)]), 3)
            )
    elif kind == "standing":
        dyn += rng.normal(0, 0.02, size=(n, 3))
    elif kind == "walking":
        gait(0, n, person["gait_amp"])
    elif kind == "sit_down_hard":
        gait(0, ev - 25, person["gait_amp"])
        g[ev - 15 : ev] *= rng.uniform(0.55, 0.85)
        dyn[ev : ev + 4] += np.array([0, 0, rng.uniform(1.2, 2.6)])
        posture_change(ev - 15, 20, np.array([0.5, 0, 0.85]) + rng.normal(0, 0.1, 3))
    elif kind == "lie_down_slowly":
        posture_change(ev - int(1.5 * fs), int(2.0 * fs), np.array([1.0, 0, 0.05]) + rng.normal(0, 0.1, 3))
    elif kind == "jump":
        gait(0, ev - 25, person["gait_amp"])
        free_fall_and_impact(ev, rng.uniform(0.2, 0.4), rng.uniform(2.5, 4.5))
        gait(ev + 30, n, person["gait_amp"])  # keeps moving, posture unchanged
    elif kind == "phone_drop":
        # Phone falls onto a table: free fall + impact + stillness + orientation change, but very short
        # free fall and a sharp, high spike - a deliberately confusing negative.
        gait(0, ev - 10, person["gait_amp"] * 0.5)
        end = free_fall_and_impact(ev, rng.uniform(0.25, 0.45), rng.uniform(4.0, 9.0))
        posture_change(ev, max(4, end - ev), np.array([0, 0, -1.0]) + rng.normal(0, 0.1, 3))
        dyn[end:] *= 0.0
        gyro[end:] *= 0.0
    elif kind == "stumble_recover":
        gait(0, n, person["gait_amp"])
        dyn[ev : ev + 6] += np.array([rng.uniform(0.8, 1.8), 0, rng.uniform(0.8, 1.8)])
    acc = g + dyn + rng.normal(0, person["noise"], size=(n, 3))
    gyro = gyro + rng.normal(0, 0.03, size=(n, 3))
    r = _rotation(rng) if rng.random() < 0.7 else np.eye(3)  # device mounted at an arbitrary orientation
    return np.hstack([acc @ r.T, gyro @ r.T]).astype(np.float32)


def generate(n_participants: int = 40, per_kind: int = 6, seed: int = 0) -> SyntheticSet:
    rng = np.random.default_rng(seed)
    X: list[np.ndarray] = []
    y: list[int] = []
    kinds: list[str] = []
    groups: list[int] = []
    for p in range(n_participants):
        person = {
            "cadence": rng.uniform(1.6, 2.2),
            "gait_amp": rng.uniform(0.15, 0.45),
            "noise": rng.uniform(0.01, 0.05),
        }
        for kind in FALL_KINDS + ADL_KINDS:
            reps = per_kind if kind in FALL_KINDS else max(2, per_kind // 2 + 1)
            for _ in range(reps):
                X.append(_one(kind, rng, person))
                y.append(int(kind in FALL_KINDS))
                kinds.append(kind)
                groups.append(p)
    return SyntheticSet(np.stack(X), np.asarray(y), kinds, np.asarray(groups))
