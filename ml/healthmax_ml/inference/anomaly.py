"""Personal-baseline anomaly detection on daily health features.

Each patient is compared only with their own history:

* **robust_z** - modified z-score per feature, (x - median) / (1.4826 * MAD), where median and MAD are
  *rolling*: computed over the trailing `baseline_days` calendar days before each day (never the day itself
  or later days). |z| >= 3.5 is the outlier cut-off recommended by Iglewicz & Hoaglin (1993).
  A per-feature minimum scale stops tiny MADs from producing huge scores.
* **isolation_forest** - multivariate; fitted on the earlier 75% of the pre-analysis baseline. A day is flagged
  when it is more isolated than every day of the later 25% (held-out validation days).
* **autoencoder** - a small bottleneck MLP trained to reconstruct the same fit days; a day is flagged when its
  reconstruction error exceeds the largest error on the validation days.

The output is a statistical description of *unusual change relative to the person's own
recent data*. It does not detect disease and is not a diagnosis.
"""

from __future__ import annotations

import warnings
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

import numpy as np

# feature -> (metric_type, aggregation, hour filter or None)
DAILY_FEATURES: dict[str, tuple[str, str, tuple[int, int] | None]] = {
    "heart_rate_mean": ("heart_rate", "mean", None),
    "heart_rate_night": ("heart_rate", "mean", (0, 6)),  # overnight mean: closest proxy to resting HR
    "spo2_mean": ("spo2", "mean", None),
    "body_temperature_mean": ("body_temperature", "mean", None),
    "respiratory_rate_mean": ("respiratory_rate", "mean", None),
    "systolic_bp_mean": ("systolic_bp", "mean", None),
    "diastolic_bp_mean": ("diastolic_bp", "mean", None),
    "blood_glucose_mean": ("blood_glucose", "mean", None),
    "weight_mean": ("weight", "mean", None),
    "steps_total": ("steps", "sum", None),
    "active_minutes_total": ("active_minutes", "sum", None),
    "sleep_duration_total": ("sleep_duration", "sum", None),
}

# Smallest change treated as meaningful for each feature (in its unit). Prevents "z = 40"
# from a person whose readings happen to be very stable.
MIN_SCALE: dict[str, float] = {
    "heart_rate_mean": 2.0,
    "heart_rate_night": 2.0,
    "spo2_mean": 0.5,
    "body_temperature_mean": 0.1,
    "respiratory_rate_mean": 0.5,
    "systolic_bp_mean": 3.0,
    "diastolic_bp_mean": 2.0,
    "blood_glucose_mean": 5.0,
    "weight_mean": 0.3,
    "steps_total": 500.0,
    "active_minutes_total": 5.0,
    "sleep_duration_total": 0.25,
}

METHODS = ("robust_z", "isolation_forest", "autoencoder")
Z_THRESHOLD = 3.5


def daily_matrix(rows: Iterable[tuple[str, date, int, float]]) -> tuple[list[date], list[str], np.ndarray]:
    """rows: (metric_type, local_date, local_hour, value) -> (dates, feature_names, X[days, features]) with NaN gaps."""
    acc: dict[tuple[date, str], list[float]] = defaultdict(list)
    for metric, d, hour, value in rows:
        for feat, (m, _agg, hours) in DAILY_FEATURES.items():
            if m == metric and (hours is None or hours[0] <= hour < hours[1]):
                acc[(d, feat)].append(value)
    dates = sorted({d for d, _ in acc})
    names = list(DAILY_FEATURES)
    X = np.full((len(dates), len(names)), np.nan)
    di = {d: i for i, d in enumerate(dates)}
    for (d, feat), vals in acc.items():
        agg = DAILY_FEATURES[feat][1]
        X[di[d], names.index(feat)] = float(np.sum(vals)) if agg == "sum" else float(np.mean(vals))
    return dates, names, X


@dataclass(slots=True)
class FeatureDeviation:
    feature: str
    value: float
    baseline_median: float
    baseline_low: float  # 25th percentile
    baseline_high: float  # 75th percentile
    z: float


@dataclass(slots=True)
class DayResult:
    date: date
    flagged: bool
    methods_flagged: list[str]
    robust_z_max: float | None
    if_score: float | None
    ae_error: float | None
    confidence: str  # low | medium | high
    severity: str  # none | mild | moderate | marked
    deviations: list[FeatureDeviation] = field(default_factory=list)
    missing_features: list[str] = field(default_factory=list)


@dataclass(slots=True)
class AnomalyReport:
    baseline_start: date | None
    baseline_end: date | None
    baseline_days: int
    analysis_days: int
    features_used: list[str]
    features_skipped: dict[str, str]
    methods_run: list[str]
    methods_skipped: dict[str, str]
    thresholds: dict[str, float]
    days: list[DayResult]


def _severity(zmax: float | None) -> str:
    if zmax is None or zmax < Z_THRESHOLD:
        return "none"
    if zmax < 5:
        return "mild"
    if zmax < 8:
        return "moderate"
    return "marked"


def _rolling_stats(dates: list[date], values: np.ndarray, window_days: int, min_periods: int) -> dict[str, np.ndarray]:
    """Trailing (left-closed) time-window median / MAD / quartiles per day and feature, with pandas.

    The window for day d covers [d - window_days, d) in calendar days: the day itself and later days are never
    included, which rules out look-ahead leakage."""
    import pandas as pd

    idx = pd.DatetimeIndex(pd.to_datetime(dates))
    df = pd.DataFrame(values, index=idx)
    r = df.rolling(f"{window_days}D", closed="left", min_periods=min_periods)
    med = r.median()
    mad = r.apply(lambda w: np.nanmedian(np.abs(w - np.nanmedian(w))), raw=True)
    return {
        "median": med.to_numpy(),
        "mad": mad.to_numpy(),
        "q25": r.quantile(0.25).to_numpy(),
        "q75": r.quantile(0.75).to_numpy(),
    }


def detect(
    dates: list[date],
    names: list[str],
    X: np.ndarray,
    analysis_days: int = 14,
    baseline_days: int = 42,
    min_baseline_days: int = 14,
    methods: Iterable[str] = METHODS,
    random_state: int = 0,
) -> AnomalyReport:
    methods = [m for m in methods if m in METHODS]
    n = len(dates)
    a_start = max(0, n - analysis_days)
    b_start = max(0, a_start - baseline_days)
    base_idx = np.arange(b_start, a_start)
    ana_idx = np.arange(a_start, n)
    report = AnomalyReport(
        baseline_start=dates[b_start] if len(base_idx) else None,
        baseline_end=dates[a_start - 1] if len(base_idx) else None,
        baseline_days=len(base_idx),
        analysis_days=len(ana_idx),
        features_used=[],
        features_skipped={},
        methods_run=[],
        methods_skipped={},
        thresholds={"robust_z": Z_THRESHOLD},
        days=[],
    )
    if len(base_idx) < min_baseline_days:
        report.methods_skipped = {m: f"needs at least {min_baseline_days} baseline days" for m in methods}
        report.days = [DayResult(dates[i], False, [], None, None, None, "low", "none", [], []) for i in ana_idx]
        return report

    B = X[base_idx]
    usable: list[int] = []
    for j, name in enumerate(names):
        have = int(np.sum(~np.isnan(B[:, j])))
        if have >= max(7, int(0.5 * len(base_idx))):
            usable.append(j)
        else:
            report.features_skipped[name] = f"only {have} baseline days with data"
    report.features_used = [names[j] for j in usable]
    if not usable:
        report.methods_skipped = dict.fromkeys(methods, "no feature has enough baseline data")
        return report
    floor = np.array([MIN_SCALE.get(names[j], 1e-6) for j in usable])

    # --- A. Rolling robust statistics: each day vs. the trailing `baseline_days` before it (never itself or
    # anything later), so there is no look-ahead even inside the analysis window.
    roll = _rolling_stats(dates, X[:, usable], baseline_days, min_periods=max(7, min_baseline_days // 2))
    med_r, scale_r, q25_r, q75_r = roll["median"], np.maximum(roll["mad"] * 1.4826, floor), roll["q25"], roll["q75"]
    Z = (X[:, usable] - med_r) / scale_r  # NaN where missing or without enough history

    # --- B./C. Multivariate models: chronological split of the pre-analysis baseline into fit (earlier 75%) and
    # validation (later 25%); thresholds come from the validation days only.
    n_val = max(5, len(base_idx) // 4)
    fit_idx, val_idx = base_idx[:-n_val], base_idx[-n_val:]
    Fb = X[fit_idx][:, usable]
    med_f = np.nanmedian(Fb, axis=0)
    scale_f = np.maximum(np.nanmedian(np.abs(Fb - med_f), axis=0) * 1.4826, floor)
    Zm = np.nan_to_num((X[:, usable] - med_f) / scale_f, nan=0.0)  # missing -> typical value
    Zfit, Zval, Za = Zm[fit_idx], Zm[val_idx], Zm[ana_idx]
    report.thresholds["validation_days"] = float(len(val_idx))

    flags: dict[str, np.ndarray] = {}
    scores: dict[str, np.ndarray] = {}
    if "robust_z" in methods:
        absz = np.abs(np.nan_to_num(Z[ana_idx], nan=0.0))
        flags["robust_z"] = absz.max(axis=1) >= Z_THRESHOLD
        report.methods_run.append("robust_z")

    if "isolation_forest" in methods:
        from sklearn.ensemble import IsolationForest

        iforest = IsolationForest(n_estimators=300, random_state=random_state).fit(Zfit)
        thr = float((-iforest.score_samples(Zval)).max())
        sa = -iforest.score_samples(Za)
        flags["isolation_forest"] = sa > thr
        scores["isolation_forest"] = sa
        report.thresholds["isolation_forest"] = round(thr, 4)
        report.methods_run.append("isolation_forest")

    if "autoencoder" in methods:
        if len(fit_idx) < 16 or len(usable) < 2:
            report.methods_skipped["autoencoder"] = "needs at least 21 baseline days and 2 features"
        else:
            from sklearn.exceptions import ConvergenceWarning
            from sklearn.neural_network import MLPRegressor

            k = len(usable)
            hidden = (max(2, k), max(1, k // 2), max(2, k))
            ae = MLPRegressor(
                hidden_layer_sizes=hidden, activation="tanh", alpha=1e-3, max_iter=3000, random_state=random_state
            )
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", ConvergenceWarning)
                ae.fit(Zfit, Zfit)
            thr = float(np.mean((ae.predict(Zval) - Zval) ** 2, axis=1).max())
            ea = np.mean((ae.predict(Za) - Za) ** 2, axis=1)
            flags["autoencoder"] = ea > thr
            scores["autoencoder"] = ea
            report.thresholds["autoencoder"] = round(thr, 4)
            report.methods_run.append("autoencoder")

    for pos, i in enumerate(ana_idx):
        zrow = Z[i]
        present = ~np.isnan(zrow)
        zmax = float(np.nanmax(np.abs(zrow))) if present.any() else None
        flagged_by = [m for m in report.methods_run if bool(flags[m][pos])]
        n_methods = len(report.methods_run)
        flagged = ("robust_z" in flagged_by) or len(flagged_by) >= 2
        if not flagged:
            confidence = "high" if n_methods >= 2 else "medium"  # confident it looks normal
        elif len(flagged_by) >= 2 and report.baseline_days >= 21:
            confidence = "high"
        elif len(flagged_by) >= 2 or (zmax is not None and zmax >= 5):
            confidence = "medium"
        else:
            confidence = "low"
        devs = sorted(
            (
                FeatureDeviation(
                    feature=names[j],
                    value=float(X[i, j]),
                    baseline_median=float(med_r[i, k]),
                    baseline_low=float(q25_r[i, k]),
                    baseline_high=float(q75_r[i, k]),
                    z=round(float(zrow[k]), 2),
                )
                for k, j in enumerate(usable)
                if present[k] and abs(zrow[k]) >= 2.0
            ),
            key=lambda d: -abs(d.z),
        )
        report.days.append(
            DayResult(
                date=dates[i],
                flagged=flagged,
                methods_flagged=flagged_by,
                robust_z_max=round(zmax, 2) if zmax is not None else None,
                if_score=round(float(scores["isolation_forest"][pos]), 4) if "isolation_forest" in scores else None,
                ae_error=round(float(scores["autoencoder"][pos]), 4) if "autoencoder" in scores else None,
                confidence=confidence,
                severity=_severity(zmax) if flagged else "none",
                deviations=devs[:4],
                missing_features=[names[j] for k, j in enumerate(usable) if not present[k]],
            )
        )
    return report
