"""Phase 7 ML validation: recompute the stored evaluation numbers and probe behaviour.

Uses the installed, checksummed artifacts in ML_MODEL_DIR (the real Phase 3 models).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pytest

pytest.importorskip("sklearn.ensemble", reason="scikit-learn unavailable in this environment")

from healthmax_ml.inference.anomaly import DAILY_FEATURES, detect

from app.ml import runtime


def _meta(name: str) -> dict[str, Any]:
    runtime.reset()
    meta = runtime.store().metadata(name)
    for f in meta["files"]:  # every artifact file matches its recorded SHA-256
        runtime.store().verified_path(name, f)
    return meta


def _prf_from_cm(cm: list[list[int]]) -> tuple[list[float], list[float], float]:
    m = np.asarray(cm, dtype=float)
    tp = np.diag(m)
    prec = np.divide(tp, m.sum(0), out=np.zeros_like(tp), where=m.sum(0) > 0)
    rec = np.divide(tp, m.sum(1), out=np.zeros_like(tp), where=m.sum(1) > 0)
    f1 = np.divide(2 * prec * rec, prec + rec, out=np.zeros_like(tp), where=(prec + rec) > 0)
    return list(prec), list(rec), float(f1.mean())


def test_har_is_subject_independent_and_reported_metrics_recompute() -> None:
    meta = _meta("har")
    d = meta["data"]
    train, val, test = set(d["train_subjects"]), set(d["validation_subjects"]), set(d["test_subjects"])
    assert not (train & val) and not (train & test) and not (val & test)
    assert d["dataset"].startswith("UCI HAR") and d["dataset_version"].startswith("sha256:")
    for name, spec in meta["models"].items():
        t = spec["test"]
        cm = t["confusion_matrix"]
        assert sum(map(sum, cm)) == t["n"] == d["n_test_windows"], name
        _, rec, macro_f1 = _prf_from_cm(cm)
        assert abs(macro_f1 - t["macro_f1"]) < 2e-3, (name, macro_f1, t["macro_f1"])
        for i, label in enumerate(t["labels"]):
            assert abs(rec[i] - t["per_class"][label]["recall"]) < 2e-3, (name, label)
    assert meta["selection"].startswith("highest macro-F1 on the validation subjects")
    assert meta["cross_dataset"]["wisdm_trained_on_uci"]["macro_f1"] < 0.2  # placement limitation is recorded
    assert any("waist" in x.lower() or "placement" in x.lower() or "position" in x.lower() for x in meta["limitations"])


def test_fall_model_is_labelled_synthetic_and_keeps_real_metrics_apart() -> None:
    meta = _meta("fall")
    assert meta["dataset"]["synthetic"] is True and "SYNTHETIC" in meta["dataset"]["warning"]
    s = meta["split"]
    tr, va, te = set(s["train_subjects"]), set(s["validation_subjects"]), set(s["test_subjects"])
    assert not (tr & va) and not (tr & te) and not (va & te)
    for name, spec in meta["models"].items():
        t = spec["test"]
        assert t["tp"] + t["tn"] + t["fp"] + t["fn"] == t["n"] == s["n_test"], name
        assert abs(t["tp"] / (t["tp"] + t["fn"]) - t["recall_sensitivity"]) < 1e-3, name
        assert abs(t["tn"] / (t["tn"] + t["fp"]) - t["specificity"]) < 1e-3, name
        # No real-world stream metrics (false alarms per hour) exist for synthetic data, so none are reported.
        assert "stream" not in spec, name
    assert s["test_recordings"] == 0
    assert any("human review" in x.lower() for x in meta["limitations"])


def test_agent_provenance_never_presents_synthetic_fall_metrics_as_real() -> None:
    from app.agents.provenance import provenance

    runtime.reset()
    p = provenance("fall")
    assert p["synthetic_training_data"] is True and p["evaluation"]["data_kind"] == "synthetic"
    assert "not evidence of real-world" in p["evaluation"]["warning"]
    assert p["real_world_validation"] == "not performed"
    assert "false_alarms_per_hour" not in p["evaluation"]


# ------------------------------------------------------------------ anomaly detection behaviour


def _series(seed: int, days: int = 60) -> tuple[list[date], list[str], np.ndarray]:
    rng = np.random.default_rng(seed)
    names = list(DAILY_FEATURES)[:6]
    start = date(2026, 9, 1)
    dates = [start + timedelta(days=i) for i in range(days)]
    X = rng.normal(70, 3, size=(days, len(names)))
    return dates, names, X


def _flags(rep: Any) -> list[tuple[str, bool, tuple[str, ...], float | None]]:
    return [
        (str(d.date), d.flagged, tuple(d.methods_flagged), None if d.robust_z_max is None else round(d.robust_z_max, 6))
        for d in rep.days
    ]


def test_anomaly_detection_has_no_look_ahead() -> None:
    dates, names, X = _series(1)
    base = detect(dates, names, X, methods=("robust_z",))
    # Change only the last 5 days drastically: results for earlier analysis days must not change.
    X2 = X.copy()
    X2[-5:] += 50
    after = detect(dates, names, X2, methods=("robust_z",))
    assert _flags(base)[:-5] == _flags(after)[:-5]
    assert any(d.flagged for d in after.days[-5:])  # and the changed days themselves are found


def test_multivariate_thresholds_come_only_from_the_baseline() -> None:
    dates, names, X = _series(2)
    a = detect(dates, names, X, methods=("isolation_forest", "autoencoder"))
    X2 = X.copy()
    X2[-14:] += 40  # the analysis window only
    b = detect(dates, names, X2, methods=("isolation_forest", "autoencoder"))
    assert a.thresholds == b.thresholds and a.baseline_end == b.baseline_end
    assert a.baseline_end is not None and a.baseline_end < a.days[0].date


def test_anomaly_detection_is_reproducible() -> None:
    dates, names, X = _series(3)
    assert _flags(detect(dates, names, X)) == _flags(detect(dates, names, X))


def test_missing_data_is_reported_not_imputed_into_flags() -> None:
    dates, names, X = _series(4)
    X[:-14, 0] = np.nan  # the first feature has no baseline at all
    X[-3, 1] = np.nan  # one analysis day is missing another feature
    rep = detect(dates, names, X, methods=("robust_z",))
    assert names[0] in rep.features_skipped
    assert names[1] in rep.days[-3].missing_features
    rep2 = detect(dates[:10], names, X[:10], methods=("robust_z",))  # too little history
    assert rep2.methods_run == [] and "baseline" in rep2.methods_skipped["robust_z"]


def test_patients_are_analysed_independently(client: Any, api: Any) -> None:
    def patient(email: str, seed: int) -> dict[str, str]:
        api.register(email)
        h = {"Authorization": f"Bearer {api.login(email)['access_token']}"}
        client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True}})
        assert client.post("/api/v1/health/simulate", headers=h, json={"days": 60, "seed": seed}).status_code == 201
        return h

    a = patient("a@example.org", 7)
    first = client.post("/api/v1/anomaly/analyze", headers=a, json={}).json()
    b = patient("b@example.org", 8)
    client.post("/api/v1/anomaly/analyze", headers=b, json={})
    second = client.post("/api/v1/anomaly/analyze", headers=a, json={}).json()
    key = [(d["date"], d["flagged"], tuple(d["methods_flagged"])) for d in first["days"]]
    assert key == [(d["date"], d["flagged"], tuple(d["methods_flagged"])) for d in second["days"]]
