from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from healthmax_ml.inference.anomaly import daily_matrix, detect


def _series(days: int = 60, spike_at: list[int] | None = None, seed: int = 0):
    rng = np.random.default_rng(seed)
    d0 = date(2026, 9, 1)
    rows = []
    for i in range(days):
        d = d0 + timedelta(days=i)
        bump = 15 if spike_at and i in spike_at else 0
        for h in range(24):
            rows.append(("heart_rate", d, h, 65 + bump + rng.normal(0, 3) - (6 if h < 6 else 0)))
        rows.append(("body_temperature", d, 8, 36.6 + rng.normal(0, 0.12) + (0.6 if bump else 0)))
        rows.append(("steps", d, 12, max(0, 8000 + rng.normal(0, 1200))))
        rows.append(("sleep_duration", d, 7, 7.2 + rng.normal(0, 0.5)))
    return daily_matrix(rows)


def test_daily_matrix_aggregates_and_night_window() -> None:
    rows = [
        ("heart_rate", date(2026, 1, 1), 2, 50.0),
        ("heart_rate", date(2026, 1, 1), 14, 90.0),
        ("steps", date(2026, 1, 1), 9, 100.0),
        ("steps", date(2026, 1, 1), 10, 250.0),
    ]
    dates, names, X = daily_matrix(rows)
    assert dates == [date(2026, 1, 1)]
    assert X[0, names.index("heart_rate_mean")] == 70.0
    assert X[0, names.index("heart_rate_night")] == 50.0
    assert X[0, names.index("steps_total")] == 350.0
    assert np.isnan(X[0, names.index("spo2_mean")])


def test_detects_injected_episode_with_explanation() -> None:
    dates, names, X = _series(spike_at=[52, 53, 54])
    rep = detect(dates, names, X, analysis_days=14, baseline_days=42)
    flagged = {d.date for d in rep.days if d.flagged}
    expected = {dates[52], dates[53], dates[54]}
    assert expected <= flagged
    assert len(flagged - expected) <= 1  # at most one false alarm in 11 normal days
    day = next(d for d in rep.days if d.date == dates[53])
    assert day.deviations[0].feature.startswith(("heart_rate", "body_temperature"))
    assert day.deviations[0].z > 3.5
    assert day.confidence in {"medium", "high"} and day.severity != "none"
    assert set(rep.methods_run) == {"robust_z", "isolation_forest", "autoencoder"}
    assert "spo2_mean" in rep.features_skipped  # no data -> reported, not silently used


def test_normal_period_mostly_not_flagged() -> None:
    dates, names, X = _series(seed=3)
    rep = detect(dates, names, X)
    assert sum(d.flagged for d in rep.days) <= 1


def test_short_history_is_reported_not_guessed() -> None:
    dates, names, X = _series(days=20)
    rep = detect(dates, names, X, analysis_days=14, min_baseline_days=14)
    assert rep.methods_run == [] and all(not d.flagged for d in rep.days)
    assert all("baseline" in reason for reason in rep.methods_skipped.values())
