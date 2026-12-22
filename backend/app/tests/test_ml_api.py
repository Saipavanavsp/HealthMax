"""API tests for activity recognition, fall-like event detection, anomaly analysis and model info.

Uses small, real model artifacts built into a temporary store (not the full trained models), so the
tests are fast and deterministic. Requires scikit-learn (skipped where it cannot load).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sklearn.ensemble", reason="scikit-learn unavailable in this environment")

import joblib
import numpy as np
from fastapi.testclient import TestClient
from healthmax_ml.constants import ACTIVITY_LABELS
from healthmax_ml.datasets.synthetic_falls import generate
from healthmax_ml.feature_engineering import har_features
from healthmax_ml.feature_engineering.fall_features import feature_matrix
from healthmax_ml.models.registry import write_version
from sklearn.ensemble import HistGradientBoostingClassifier
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ml import runtime
from app.models import AuditLog, FallEvent
from app.tests.conftest import Api


def _posture_windows(n_per: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Toy but physically meaningful windows: walking has 2 Hz oscillation, lying has gravity on x."""
    t = np.arange(128) / 50
    X, y = [], []
    for label in range(6):
        for _ in range(n_per):
            w = np.zeros((128, 6))
            if label == 5:  # lying
                w[:, 0] = 1.0
            else:
                w[:, 2] = 1.0
            if label in (0, 1, 2):
                w[:, 2] += (0.25 + 0.1 * label) * np.sin(2 * np.pi * (1.8 + 0.2 * label) * t)
            if label == 3:  # sitting: tilted
                w[:, 0], w[:, 2] = 0.5, 0.85
            w += rng.normal(0, 0.02, w.shape)
            X.append(w)
            y.append(label)
    return np.asarray(X, dtype=np.float32), np.asarray(y)


@pytest.fixture
def ml_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    rng = np.random.default_rng(0)
    # --- HAR
    X, y = _posture_windows(30, rng)
    har_dir = tmp_path / "har" / "test-v1"
    har_dir.mkdir(parents=True)
    clf = HistGradientBoostingClassifier(max_iter=30, random_state=0).fit(har_features.extract(X), y)
    joblib.dump(clf, har_dir / "har_features.joblib")
    sig = np.concatenate([X[i * 30 + j] for i in (0, 5) for j in range(3)])  # walking then lying
    (har_dir / "demo_recordings.json").write_text(
        json.dumps(
            [
                {
                    "id": "demo-1",
                    "title": "Demo",
                    "description": "test",
                    "source": "unit-test",
                    "sample_rate_hz": 50,
                    "acc_unit": "g",
                    "acc": sig[:, :3].tolist(),
                    "gyro": sig[:, 3:].tolist(),
                    "segments": [{"start_s": 0, "end_s": 7.68, "label": "walking"}],
                }
            ]
        )
    )
    write_version(
        tmp_path,
        "har",
        "test-v1",
        {
            "primary_model": "feature_model",
            "labels": list(ACTIVITY_LABELS),
            "models": {
                "feature_model": {
                    "file": "har_features.joblib",
                    "validation_macro_f1": 1.0,
                    "test": {"accuracy": 0.9, "macro_f1": 0.9, "n": 10},
                }
            },
            "data": {"dataset": "unit-test windows"},
        },
    )
    # --- fall
    s = generate(n_participants=6, per_kind=3, seed=1)
    fall_dir = tmp_path / "fall" / "test-v1"
    fall_dir.mkdir(parents=True)
    fclf = HistGradientBoostingClassifier(max_iter=50, random_state=0).fit(feature_matrix(s.X), s.y)
    joblib.dump(fclf, fall_dir / "fall_hgb.joblib")
    (fall_dir / "demo_recordings.json").write_text(json.dumps([]))
    write_version(
        tmp_path,
        "fall",
        "test-v1",
        {
            "dataset": {"name": "synthetic", "synthetic": True},
            "served_classifier": "hgb",
            "models": {
                "rules": {"kind": "rules", "file": None, "validation_f1": 0.8, "test": {"f1": 0.8}},
                "hgb": {
                    "kind": "scikit-learn",
                    "file": "fall_hgb.joblib",
                    "validation_f1": 1.0,
                    "test": {"precision": 1, "recall_sensitivity": 1, "specificity": 1, "f1": 1, "n": 1},
                },
            },
        },
    )
    monkeypatch.setattr(get_settings(), "ml_model_dir", str(tmp_path))
    runtime.reset()
    yield tmp_path
    runtime.reset()


def _consent(client: TestClient, h: dict[str, str], on: bool = True) -> None:
    r = client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": on}})
    assert r.status_code == 200


def _auth(api: Api, email: str, role: str = "patient") -> tuple[dict[str, str], dict[str, Any]]:
    u = api.register(email, role)
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}, u


def _now_iso(minutes_ago: int = 10) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat()


def _fall_signal() -> list[list[float]]:
    acc = np.tile([0.0, 0.0, 1.0], (400, 1))
    acc[100:115] *= 0.1
    acc[115:117] = [0.5, 0.2, 4.0]
    acc[117:] = [0.0, 1.0, 0.0]
    return (acc + np.random.default_rng(0).normal(0, 0.01, acc.shape)).tolist()


# ------------------------------------------------------------------ activity


def test_activity_requires_consent_then_predicts(api: Api, client: TestClient, ml_store: Path) -> None:
    h, _ = _auth(api, "p@example.org")
    sample = client.get("/api/v1/activity/samples/demo-1", headers=h).json()
    body = {
        "recorded_at": _now_iso(),
        "sample_rate_hz": 50,
        "acc": sample["acc"],
        "gyro": sample["gyro"],
        "source": "public_dataset",
    }
    r = client.post("/api/v1/activity/predict", headers=h, json=body)
    assert r.status_code == 403 and "consented" in r.json()["error"]["message"]

    _consent(client, h)
    r = client.post("/api/v1/activity/predict", headers=h, json=body)
    assert r.status_code == 200, r.text
    res = r.json()
    labels = [w["label"] for w in res["windows"]]
    assert labels[0] == "walking" and labels[-1] == "lying"
    assert res["model"]["version"] == "test-v1" and res["model"]["variant"] == "feature_model"
    assert set(res["summary"]["seconds_by_activity"]) >= {"walking", "lying"}
    assert res["source"] == "public_dataset" and "estimates" in res["notice"]
    hist = client.get("/api/v1/activity/history", headers=h).json()
    assert hist["total"] == 1 and hist["items"][0]["dominant_activity"] in ACTIVITY_LABELS
    detail = client.get(f"/api/v1/activity/history/{res['prediction_id']}", headers=h).json()
    assert len(detail["windows"]) == len(res["windows"])


def test_activity_validation(api: Api, client: TestClient, ml_store: Path) -> None:
    h, _ = _auth(api, "p@example.org")
    _consent(client, h)
    short = {"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": [[0, 0, 1]] * 50, "gyro": [[0, 0, 0]] * 50}
    r = client.post("/api/v1/activity/predict", headers=h, json=short)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_signal"
    mismatch = {**short, "gyro": [[0, 0, 0]] * 10}
    assert client.post("/api/v1/activity/predict", headers=h, json=mismatch).status_code == 422
    future = {**short, "recorded_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat()}
    assert client.post("/api/v1/activity/predict", headers=h, json=future).status_code == 422
    cnn = {**short, "acc": [[0, 0, 1]] * 300, "gyro": [[0, 0, 0]] * 300, "model": "cnn"}
    assert client.post("/api/v1/activity/predict", headers=h, json=cnn).status_code == 422  # not in this version


def test_activity_model_missing_is_503(
    api: Api, client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ml_model_dir", str(tmp_path / "empty"))
    runtime.reset()
    h, _ = _auth(api, "p@example.org")
    _consent(client, h)
    r = client.post(
        "/api/v1/activity/predict",
        headers=h,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": [[0, 0, 1]] * 200, "gyro": [[0, 0, 0]] * 200},
    )
    assert r.status_code == 503 and "train" in r.json()["error"]["message"]
    runtime.reset()


# ------------------------------------------------------------------ falls


def test_fall_detection_creates_pending_event_and_review(
    api: Api, client: TestClient, ml_store: Path, db: Session
) -> None:
    ph, patient = _auth(api, "pat@example.org")
    ch, _ = _auth(api, "cg@example.org", "caregiver")
    client.post(
        "/api/v1/users/me/care-team", headers=ph, json={"email": "cg@example.org", "relationship_type": "caregiver"}
    )
    body = {"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": _fall_signal(), "source": "simulated"}

    # Without consent: rules only, still produces an event for a clear fall-like pattern.
    r = client.post("/api/v1/fall-detection/predict", headers=ph, json=body)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["method"] == "rules" and res["model"]["variant"] == "rules"
    assert "consent is off" in res["notice"] and "not a confirmed fall" in res["notice"]
    cand = res["candidates"][0]
    assert cand["fall_like"] and cand["model_probability"] is None and cand["event_id"]
    assert {c["name"] for c in cand["criteria"]} == {"impact", "free_fall", "stillness", "posture"}

    # With consent: classifier probability is added and its synthetic training data is disclosed.
    _consent(client, ph)
    res2 = client.post("/api/v1/fall-detection/predict", headers=ph, json=body).json()
    assert res2["method"] == "rules+classifier" and res2["candidates"][0]["model_probability"] is not None
    assert res2["model"]["synthetic_training_data"] is True and "synthetic" in res2["notice"]

    events = client.get(
        "/api/v1/fall-detection/events", headers=ch, params={"patient_id": patient["id"], "status": "pending_review"}
    ).json()
    assert events["total"] >= 1
    eid = events["items"][0]["id"]
    # Caregiver reviews (verification workflow); second review conflicts.
    rv = client.post(
        f"/api/v1/fall-detection/events/{eid}/review",
        headers=ch,
        json={"status": "false_alarm", "note": "Phone fell off the table"},
    )
    assert rv.status_code == 200 and rv.json()["status"] == "false_alarm" and rv.json()["reviewed_by_id"]
    assert (
        client.post(f"/api/v1/fall-detection/events/{eid}/review", headers=ch, json={"status": "confirmed"}).status_code
        == 409
    )
    assert db.scalar(select(AuditLog).where(AuditLog.action == "fall.review")) is not None


def test_fall_settings_disable_and_sensitivity(api: Api, client: TestClient, ml_store: Path, db: Session) -> None:
    ph, patient = _auth(api, "pat@example.org")
    ch, _ = _auth(api, "cg@example.org", "caregiver")
    client.post(
        "/api/v1/users/me/care-team", headers=ph, json={"email": "cg@example.org", "relationship_type": "caregiver"}
    )
    assert client.get("/api/v1/fall-detection/settings", headers=ph).json()["is_default"] is True
    r = client.put("/api/v1/fall-detection/settings", headers=ph, json={"enabled": False, "sensitivity": 0.7})
    assert r.status_code == 200 and r.json() == {"enabled": False, "sensitivity": 0.7, "is_default": False}
    # caregivers cannot change settings
    assert (
        client.put(
            "/api/v1/fall-detection/settings",
            headers=ch,
            params={"patient_id": patient["id"]},
            json={"enabled": True, "sensitivity": 0.5},
        ).status_code
        == 404
    )
    res = client.post(
        "/api/v1/fall-detection/predict",
        headers=ph,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": _fall_signal()},
    ).json()
    assert res["detection_enabled"] is False and res["events_created"] == 0
    assert db.scalars(select(FallEvent)).all() == []


def test_quiet_signal_has_no_candidates(api: Api, client: TestClient, ml_store: Path) -> None:
    h, _ = _auth(api, "p@example.org")
    res = client.post(
        "/api/v1/fall-detection/predict",
        headers=h,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": [[0, 0, 1]] * 500},
    ).json()
    assert res["candidates"] == [] and res["events_created"] == 0


# ------------------------------------------------------------------ anomaly


def test_anomaly_finds_simulated_episode(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    sim = client.post("/api/v1/health/simulate", headers=h, json={"days": 60, "seed": 11}).json()
    ep_start = sim["injected_episode_start"]

    # Without consent: statistical method only.
    r = client.post("/api/v1/anomaly/analyze", headers=h, json={"analysis_days": 14, "baseline_days": 42})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["methods_run"] == ["robust_z"] and not run["ml_consent"]
    assert set(run["methods_skipped"]) == {"isolation_forest", "autoencoder"}
    assert run["includes_simulated"] and "simulated" in run["notice"] and "not a diagnosis" in run["notice"]

    _consent(client, h)
    run = client.post("/api/v1/anomaly/analyze", headers=h, json={"analysis_days": 14, "baseline_days": 42}).json()
    assert set(run["methods_run"]) == {"robust_z", "isolation_forest", "autoencoder"}
    flagged = [d for d in run["days"] if d["flagged"]]
    assert ep_start in {d["date"] for d in flagged}
    top = next(d for d in flagged if d["date"] == ep_start)["deviations"][0]
    assert top["direction"] == "higher" and "than your usual" in top["text"]

    # The incomplete current day is excluded by default (it would look unusual simply for being partial).
    today = datetime.now(UTC).date().isoformat()  # test patients use the UTC timezone
    assert run["analysis_end"] < today and today not in {d["date"] for d in run["days"]}
    with_today = client.post("/api/v1/anomaly/analyze", headers=h, json={"include_today": True}).json()
    assert with_today["analysis_end"] == today

    hist = client.get("/api/v1/anomaly/history", headers=h).json()
    assert hist["total"] == 3
    again = client.get(f"/api/v1/anomaly/runs/{run['id']}", headers=h).json()
    assert again["flagged_days"] == run["flagged_days"]


def test_anomaly_with_little_data_reports_why(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    run = client.post("/api/v1/anomaly/analyze", headers=h, json={}).json()
    assert run["flagged_days"] == 0 and run["methods_run"] == []
    assert run["methods_skipped"]


def test_ml_endpoints_respect_care_relationships(api: Api, client: TestClient, ml_store: Path) -> None:
    _, patient = _auth(api, "pat@example.org")
    oh, _ = _auth(api, "other@example.org", "caregiver")
    pid = {"patient_id": patient["id"]}
    assert client.get("/api/v1/fall-detection/events", headers=oh, params=pid).status_code == 404
    assert client.post("/api/v1/anomaly/analyze", headers=oh, params=pid, json={}).status_code == 404
    assert client.get("/api/v1/activity/history", headers=oh, params=pid).status_code == 404


def test_model_overview(api: Api, client: TestClient, ml_store: Path) -> None:
    h, _ = _auth(api, "p@example.org")
    models = {m["name"]: m for m in client.get("/api/v1/ml/models", headers=h).json()}
    assert models["har"]["available"] and models["har"]["metadata"]["version"] == "test-v1"
    assert "files" not in models["har"]["metadata"]


def test_tampered_artifact_is_refused(api: Api, client: TestClient, ml_store: Path) -> None:
    (ml_store / "har" / "test-v1" / "har_features.joblib").write_bytes(b"tampered")
    runtime.reset()
    h, _ = _auth(api, "p@example.org")
    _consent(client, h)
    r = client.post(
        "/api/v1/activity/predict",
        headers=h,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": [[0, 0, 1]] * 200, "gyro": [[0, 0, 0]] * 200},
    )
    assert r.status_code == 503


# ------------------------------------------------------------------ /api/v1/ml/* paths, provenance, timeouts


def test_documented_ml_paths_and_prediction_provenance(api: Api, client: TestClient, ml_store: Path) -> None:
    h, _ = _auth(api, "p@example.org")
    _consent(client, h)
    sample = client.get("/api/v1/activity/samples/demo-1", headers=h).json()
    recorded = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
    r = client.post(
        "/api/v1/ml/activity/predict",
        headers=h,
        json={
            "recorded_at": recorded.isoformat(),
            "sample_rate_hz": 50,
            "acc": sample["acc"],
            "gyro": sample["gyro"],
            "source": "public_dataset",
        },
    )
    assert r.status_code == 200, r.text
    w = r.json()["windows"][1]
    assert datetime.fromisoformat(w["start_time"]) == recorded + timedelta(seconds=w["start_s"])
    assert datetime.fromisoformat(w["end_time"]) == recorded + timedelta(seconds=w["end_s"])
    assert r.json()["model"]["version"] == "test-v1" and r.json()["source"] == "public_dataset"

    f = client.post(
        "/api/v1/ml/fall/predict",
        headers=h,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": _fall_signal(), "source": "simulated"},
    )
    assert f.status_code == 200, f.text
    cand = f.json()["candidates"][0]
    # Status always matches whether an event was stored for review.
    assert cand["verification_status"] == ("pending_review" if cand["event_id"] else "not_recorded")
    assert f.json()["model"]["variant"] == "rules+hgb" and f.json()["model"]["version"] == "test-v1"

    # Rules path (patient without AI consent): a clear fall-like pattern is stored as pending review.
    h2, _ = _auth(api, "p2@example.org")
    f2 = client.post(
        "/api/v1/ml/fall/predict",
        headers=h2,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": _fall_signal()},
    ).json()
    assert f2["candidates"][0]["verification_status"] == "pending_review" and f2["candidates"][0]["event_id"]

    a = client.post("/api/v1/ml/anomaly/analyze", headers=h, json={})
    assert a.status_code == 201
    assert client.get("/api/v1/ml/anomaly/history", headers=h).json()["total"] == 1


def test_model_detail_and_evaluations(api: Api, client: TestClient, ml_store: Path) -> None:
    h, _ = _auth(api, "p@example.org")
    d = client.get("/api/v1/ml/models/fall", headers=h).json()
    assert d["current_version"] == "test-v1" and d["versions"] == ["test-v1"]
    assert "files" not in d["metadata"] and d["metadata"]["served_classifier"] == "hgb"
    assert client.get("/api/v1/ml/models/unknown", headers=h).status_code == 404
    assert client.get("/api/v1/ml/models/har", headers=h, params={"version": "nope"}).status_code == 404
    ev = client.get("/api/v1/ml/evaluations", headers=h).json()
    assert ev["fall"]["served"] == "hgb" and {c["model"] for c in ev["fall"]["comparison"]} == {"rules", "hgb"}
    assert ev["har"]["available"] and ev["anomaly"]["available"] is False  # no anomaly report in this test store


def test_inference_timeout_returns_504(
    api: Api, client: TestClient, ml_store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time as _time

    h, _ = _auth(api, "p@example.org")
    _consent(client, h)
    predictor = runtime.har_predictor()
    monkeypatch.setattr(get_settings(), "ml_inference_timeout_seconds", 1.0)
    monkeypatch.setattr(predictor, "predict", lambda *a, **k: _time.sleep(3))
    r = client.post(
        "/api/v1/ml/activity/predict",
        headers=h,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": [[0, 0, 1]] * 200, "gyro": [[0, 0, 0]] * 200},
    )
    assert r.status_code == 504 and r.json()["error"]["code"] == "inference_timeout"


def test_tampered_fall_classifier_falls_back_to_rules_visibly(api: Api, client: TestClient, ml_store: Path) -> None:
    """Phase 9: a classifier that fails checksum verification is never loaded; detection continues with the
    documented rules, the response says so, and the failure is counted for alerting."""
    from app.core import metrics

    (ml_store / "fall" / "test-v1" / "fall_hgb.joblib").write_bytes(b"tampered")
    runtime.reset()
    before = metrics.model_loads.value(model="fall_classifier", outcome="error")
    h, _ = _auth(api, "p@example.org")
    f = client.post(
        "/api/v1/ml/fall/predict",
        headers=h,
        json={"recorded_at": _now_iso(), "sample_rate_hz": 50, "acc": _fall_signal(), "source": "simulated"},
    )
    assert f.status_code == 200, f.text
    assert f.json()["model"]["variant"] == "rules" and f.json()["model"]["version"] == "rules-v1"  # not test-v1
    assert metrics.model_loads.value(model="fall_classifier", outcome="error") == before + 1
    runtime.reset()


def test_readiness_reports_model_check(client: TestClient, ml_store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "_models_ok", None)
    assert client.get("/readyz").json()["checks"]["models"] == "ok"
    (ml_store / "fall" / "test-v1" / "fall_hgb.joblib").write_bytes(b"tampered")
    monkeypatch.setattr(main_mod, "_models_ok", None)
    r = client.get("/readyz")
    assert r.status_code == 503 and "Checksum" in r.json()["checks"]["models"]
