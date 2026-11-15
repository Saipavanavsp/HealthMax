from __future__ import annotations

import numpy as np
import pytest

from healthmax_ml.feature_engineering import har_features
from healthmax_ml.preprocessing.signals import SignalError, acc_to_g, as_matrix, low_pass, resample, sliding_windows


def test_sliding_windows_shape_and_overlap() -> None:
    sig = np.arange(300 * 6, dtype=float).reshape(300, 6)
    w = sliding_windows(sig, 128, 64)
    assert w.shape == (3, 128, 6)
    assert np.array_equal(w[1, 0], sig[64])
    assert sliding_windows(sig[:100], 128, 64).shape[0] == 0


def test_resample_preserves_duration_and_values() -> None:
    t = np.arange(0, 10, 1 / 20)
    sig = np.column_stack([np.sin(t), np.cos(t)])
    out = resample(sig, 20, 50)
    assert out.shape[0] == int(np.floor((len(t) - 1) / 20 * 50)) + 1
    t50 = np.arange(out.shape[0]) / 50
    assert np.allclose(out[:, 0], np.sin(t50), atol=2e-3)


def test_unit_conversion_and_validation() -> None:
    assert np.allclose(acc_to_g(np.array([[0, 0, 9.80665]]), "m/s2"), [[0, 0, 1]])
    with pytest.raises(SignalError):
        as_matrix([[1, 2]], 3, "acc")
    with pytest.raises(SignalError):
        as_matrix([[1, 2, float("nan")]], 3, "acc")


def test_low_pass_recovers_constant_gravity() -> None:
    t = np.arange(0, 10, 1 / 50)
    sig = np.column_stack([np.zeros_like(t), np.zeros_like(t), 1 + 0.3 * np.sin(2 * np.pi * 2 * t)])
    g = low_pass(sig, 50, 0.3)
    assert abs(g[100:-100, 2].mean() - 1.0) < 0.02 and g[100:-100, 2].std() < 0.05


def test_feature_vector_matches_names_and_is_finite() -> None:
    rng = np.random.default_rng(0)
    w = rng.normal(size=(5, 128, 6)).astype(np.float32)
    F = har_features.extract(w)
    assert F.shape == (5, len(har_features.feature_names()))
    assert np.all(np.isfinite(F))
    Fa = har_features.extract(w[:, :, :3], acc_only=True)
    assert Fa.shape == (5, len(har_features.feature_names(acc_only=True)))


def test_features_separate_postures() -> None:
    """Gravity-angle features must distinguish upright from lying even without motion."""
    n = 128
    upright = np.tile([0.0, 0.0, 1.0, 0, 0, 0], (n, 1))
    lying = np.tile([1.0, 0.0, 0.0, 0, 0, 0], (n, 1))
    F = har_features.extract(np.stack([upright, lying]))
    names = har_features.feature_names()
    gz = names.index("grav_angle_z")
    assert F[0, gz] < 5 and F[1, gz] > 85


def test_dominant_frequency_of_gait_like_signal() -> None:
    t = np.arange(128) / 50
    w = np.zeros((1, 128, 6))
    w[0, :, 2] = 1 + 0.3 * np.sin(2 * np.pi * 2.0 * t)
    names = har_features.feature_names()
    F = har_features.extract(w)
    assert abs(F[0, names.index("acc_z_dom_freq")] - 2.0) < 0.4
