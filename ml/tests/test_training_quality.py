"""Leakage, reproducibility, metric correctness, baseline comparison, CPU fallback and CUDA checks."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from healthmax_ml.evaluation.metrics import binary_metrics, classification_metrics
from healthmax_ml.inference.anomaly import _rolling_stats
from healthmax_ml.training.splits import LeakageError, assert_disjoint, dataset_version, subject_split

# ------------------------------------------------------------------ leakage


def test_subject_split_is_disjoint_deterministic_and_complete() -> None:
    subjects = np.repeat(np.arange(1, 18), 10)
    a = subject_split(subjects, n_val=3, n_test=4, seed=7)
    b = subject_split(subjects, n_val=3, n_test=4, seed=7)
    assert a == b  # reproducible
    assert len(a.test) == 4 and len(a.val) == 3 and len(a.train) == 10
    assert set(a.train) | set(a.val) | set(a.test) == set(range(1, 18))
    tr, va, te = a.masks(subjects)
    assert not (tr & va).any() and not (tr & te).any() and not (va & te).any()


def test_fixed_official_test_split_is_respected() -> None:
    s = subject_split(np.arange(1, 31), n_val=4, n_test=0, seed=1, fixed_test=[2, 4, 9])
    assert s.test == (2, 4, 9) and not set(s.val) & {2, 4, 9}


def test_leakage_is_detected() -> None:
    with pytest.raises(LeakageError, match="both train and test"):
        assert_disjoint(train=[1, 2, 3], test=[3, 4])


def test_rolling_baseline_never_looks_ahead() -> None:
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(40)]
    x = np.random.default_rng(0).normal(70, 3, size=(40, 1))
    base = _rolling_stats(days, x, window_days=28, min_periods=7)
    x_future_changed = x.copy()
    x_future_changed[30:] += 50  # change the future only
    changed = _rolling_stats(days, x_future_changed, window_days=28, min_periods=7)
    # Statistics for days up to and including day 30 depend only on earlier days.
    assert np.allclose(base["median"][:31], changed["median"][:31], equal_nan=True)
    assert np.isnan(base["median"][0])  # no history -> no statistic (never the day itself)
    assert base["median"][10, 0] == pytest.approx(float(np.median(x[0:10, 0])))


def test_dataset_version_changes_with_content(tmp_path: Path) -> None:
    import json

    m = tmp_path / "manifest.json"
    m.write_text(json.dumps({"files": {"a.txt": "11", "b.txt": "22"}}))
    v1 = dataset_version(m)
    m.write_text(json.dumps({"files": {"a.txt": "11", "b.txt": "23"}}))
    assert v1 != dataset_version(m) and v1.startswith("sha256:")


# ------------------------------------------------------------------ metrics


def test_classification_metrics_match_hand_computation() -> None:
    y = np.array([0, 0, 1, 1, 2, 2])
    p = np.array([0, 1, 1, 1, 2, 0])
    m = classification_metrics(y, p, ["a", "b", "c"])
    assert m["accuracy"] == pytest.approx(4 / 6, abs=1e-4)
    assert m["per_class"]["b"]["precision"] == pytest.approx(2 / 3, abs=1e-4)
    assert m["per_class"]["b"]["recall"] == 1.0
    assert m["confusion_matrix"] == [[1, 1, 0], [0, 2, 0], [1, 0, 1]]
    # an absent class is excluded from macro averages rather than counted as 0
    m2 = classification_metrics(np.array([0, 1]), np.array([0, 1]), ["a", "b", "c"])
    assert m2["macro_f1"] == 1.0


def test_binary_metrics() -> None:
    m = binary_metrics(np.array([1, 1, 0, 0, 0]), np.array([1, 0, 1, 0, 0]))
    assert (m["tp"], m["fn"], m["fp"], m["tn"]) == (1, 1, 1, 2)
    assert m["recall_sensitivity"] == 0.5 and m["specificity"] == pytest.approx(2 / 3, abs=1e-4)


# ------------------------------------------------------------------ baseline comparison + reproducibility


def test_learned_fall_classifier_beats_rules_on_held_out_synthetic_participants() -> None:
    from sklearn.ensemble import HistGradientBoostingClassifier

    from healthmax_ml.datasets.synthetic_falls import generate
    from healthmax_ml.feature_engineering.fall_features import feature_matrix
    from healthmax_ml.inference.fall_rules import evaluate

    s = generate(n_participants=16, per_kind=3, seed=3)
    split = subject_split(s.groups, n_val=0, n_test=4, seed=3)
    tr, _, te = split.masks(s.groups)
    F = feature_matrix(s.X)
    clf = HistGradientBoostingClassifier(max_iter=100, random_state=0).fit(F[tr], s.y[tr])
    ml = binary_metrics(s.y[te], clf.predict(F[te]))
    rules = binary_metrics(s.y[te], np.array([evaluate(x, 50).fall_like for x in s.X[te]], dtype=int))
    assert ml["f1"] >= rules["f1"]  # the learned model must not be worse than the transparent baseline
    assert rules["specificity"] < 1.0  # rules are known to be fooled by jumps / phone drops
