from __future__ import annotations

import numpy as np

from healthmax_ml.datasets.synthetic_falls import ADL_KINDS, FALL_KINDS, generate
from healthmax_ml.feature_engineering.fall_features import FEATURE_NAMES, analyse, feature_matrix
from healthmax_ml.inference.fall import FallDetector
from healthmax_ml.inference.fall_rules import evaluate


def _fall_signal(fs: int = 50) -> np.ndarray:
    """Standing 2 s, 0.3 s free fall, 4 g impact, lying still on the side."""
    n = 8 * fs
    acc = np.tile([0.0, 0.0, 1.0], (n, 1))
    ff0, ff1 = 2 * fs, int(2.3 * fs)
    acc[ff0:ff1] *= 0.1
    acc[ff1 : ff1 + 2] = [0.5, 0.2, 4.0]
    acc[ff1 + 2 :] = [0.0, 1.0, 0.0]
    return acc + np.random.default_rng(0).normal(0, 0.01, acc.shape)


def test_phases_of_clear_fall() -> None:
    ph = analyse(_fall_signal())
    assert ph.peak_svm_g > 3.5
    assert ph.free_fall_duration_s >= 0.2
    assert ph.orientation_change_deg > 80
    assert ph.post_impact_std_g < 0.05


def test_rule_detector_flags_fall_and_not_standing() -> None:
    fall = evaluate(_fall_signal(), 50)
    assert fall.fall_like and fall.score > 0.7
    assert {c["name"] for c in fall.criteria if c["met"]} == {"impact", "free_fall", "stillness", "posture"}
    standing = evaluate(np.tile([0.0, 0.0, 1.0], (300, 1)) + 0.01, 50)
    assert not standing.fall_like


def test_detector_without_model_uses_rules_and_finds_peak() -> None:
    det = FallDetector(store=None)
    sig = _fall_signal()
    cands = det.detect(sig.tolist(), None, 50)
    assert len(cands) == 1
    c = cands[0]
    assert c.fall_like and c.model_probability is None and abs(c.peak_time_s - 2.3) < 0.1
    # m/s^2 input + resampling from 100 Hz gives the same answer
    sig100 = np.repeat(sig, 2, axis=0) * 9.80665
    c2 = det.detect(sig100.tolist(), None, 100, acc_unit="m/s2")[0]
    assert c2.fall_like and abs(c2.peak_time_s - c.peak_time_s) < 0.1
    # quiet signal -> no candidates at all
    assert det.detect(np.tile([0, 0, 1.0], (500, 1)).tolist(), None, 50) == []


def test_synthetic_generator_is_deterministic_and_labelled() -> None:
    a, b = generate(n_participants=3, per_kind=2, seed=5), generate(n_participants=3, per_kind=2, seed=5)
    assert np.array_equal(a.X, b.X)
    assert set(a.kinds) == set(FALL_KINDS + ADL_KINDS)
    assert all((k in FALL_KINDS) == bool(y) for k, y in zip(a.kinds, a.y, strict=True))
    F = feature_matrix(a.X)
    assert F.shape == (len(a.y), len(FEATURE_NAMES)) and np.all(np.isfinite(F))
