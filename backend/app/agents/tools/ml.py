"""ML tools: the Phase 3 services (checksum-verified artifacts, consent rules, timeouts) - no model code here.

Activity recognition and fall-like event detection run only on a recording the user supplied (a demo recording id
from the app); without one, the agent reports stored results instead and never invents input. Fall-like event
detection from an agent never records events (``record=False``): reviewing events stays a human workflow.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import Field

from app.agents.tools.common import Args, CallContext, ToolSpec, session


class AnomalyArgs(Args):
    analysis_days: int = Field(default=14, ge=3, le=30)
    baseline_days: int = Field(default=42, ge=14, le=120)


class RecordingArgs(Args):
    recording_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.\-]+$")


class LimitArgs(Args):
    limit: int = Field(default=10, ge=1, le=50)


class ModelArgs(Args):
    model_id: str = Field(pattern="^(har|fall|anomaly)$")


def analyze_health_anomaly(cc: CallContext, analysis_days: int = 14, baseline_days: int = 42) -> dict[str, Any]:
    """Personal-baseline analysis: robust z-score always; Isolation Forest and autoencoder only with consent."""
    from app.schemas.ml import AnomalyRequest
    from app.services import anomaly_service

    pid = cc.require_patient("analyze_health_anomaly")
    with session(cc) as (db, user):
        run = anomaly_service.analyze(
            db, user, pid, AnomalyRequest(analysis_days=analysis_days, baseline_days=baseline_days), cc.ctx
        )
        return run.model_dump(mode="json")


def _demo(kind: str, recording_id: str) -> Any:
    from app.services import activity_service

    return activity_service.demo_get(kind, recording_id)


def predict_activity(cc: CallContext, recording_id: str) -> dict[str, Any]:
    """Activity recognition on a demo recording (public dataset or synthetic). Needs the patient's AI consent."""
    from app.schemas.ml import ActivityPredictRequest
    from app.services import activity_service

    pid = cc.require_patient("predict_activity")
    rec = _demo("har", recording_id)
    with session(cc) as (db, user):
        req = ActivityPredictRequest(
            recorded_at=datetime.now(UTC) - timedelta(seconds=rec.duration_s),
            sample_rate_hz=rec.sample_rate_hz,
            acc_unit=rec.acc_unit,
            acc=rec.acc,
            gyro=rec.gyro or [],
            store=False,  # type: ignore[arg-type]
            source="simulated" if rec.synthetic else "public_dataset",
        )
        res = activity_service.predict(db, user, pid, req, cc.ctx)
    return {
        "patient_id": str(pid),
        "recording_id": recording_id,
        "source": res.source.value,
        "duration_s": round(res.duration_s, 1),
        "windows": len(res.windows),
        "dominant_activity": res.summary.get("dominant_activity"),
        "mean_confidence": res.summary.get("mean_confidence"),
        "low_confidence_windows": res.summary.get("low_confidence_windows"),
        "model": {"name": res.model.name, "version": res.model.version, "variant": res.model.variant},
    }


def detect_fall_like_event(cc: CallContext, recording_id: str) -> dict[str, Any]:
    """Fall-like pattern detection on a demo recording. Never records events and never confirms a fall."""
    from app.schemas.ml import FallPredictRequest
    from app.services import fall_service

    pid = cc.require_patient("detect_fall_like_event")
    rec = _demo("fall", recording_id)
    with session(cc) as (db, user):
        req = FallPredictRequest(
            recorded_at=datetime.now(UTC) - timedelta(seconds=rec.duration_s),
            sample_rate_hz=rec.sample_rate_hz,
            acc_unit=rec.acc_unit,
            acc=rec.acc,
            gyro=rec.gyro,
            record=False,  # type: ignore[arg-type]
            source="simulated" if rec.synthetic else "public_dataset",
        )
        res = fall_service.predict(db, user, pid, req, cc.ctx)
    likes = [c for c in res.candidates if c.fall_like]
    return {
        "patient_id": str(pid),
        "recording_id": recording_id,
        "method": res.method,
        "candidates": len(res.candidates),
        "fall_like_candidates": len(likes),
        "max_confidence": max((c.confidence for c in likes), default=None),
        "verification_status": "not_recorded",
        "events_created": res.events_created,
        "model": {
            "name": res.model.name,
            "version": res.model.version,
            "variant": res.model.variant,
            "synthetic_training_data": res.model.synthetic_training_data,
        },
    }


def get_fall_event_history(cc: CallContext, limit: int = 20) -> dict[str, Any]:
    """Recent fall-like events and how many wait for human review (read-only)."""
    from app.models.ml import FallEventStatus
    from app.schemas.common import PageParams
    from app.services import fall_service

    pid = cc.require_patient("get_fall_event_history")
    with session(cc) as (db, user):
        pending, n_pending = fall_service.list_events(
            db, user, pid, PageParams(page=1, page_size=limit), FallEventStatus.PENDING_REVIEW
        )
        _, n_all = fall_service.list_events(db, user, pid, PageParams(page=1, page_size=1), None)
        return {
            "patient_id": str(pid),
            "pending_review": n_pending,
            "total_events": n_all,
            "pending": [
                {
                    "event_id": str(e.id),
                    "occurred_at": e.occurred_at.isoformat(),
                    "confidence": round(e.confidence, 2),
                    "source": e.source.value,
                    "model_version": e.model_version,
                    "method": (e.explanation or {}).get("method"),
                }
                for e in pending
            ],
        }


def get_activity_history(cc: CallContext, limit: int = 5) -> dict[str, Any]:
    from app.schemas.common import PageParams
    from app.services import activity_service

    pid = cc.require_patient("get_activity_history")
    with session(cc) as (db, user):
        items, total = activity_service.history(db, user, pid, PageParams(page=1, page_size=limit))
        return {
            "patient_id": str(pid),
            "total": total,
            "items": [
                {
                    "recorded_at": a.recorded_at.isoformat(),
                    "duration_s": round(a.duration_s, 1),
                    "dominant_activity": a.dominant_activity,
                    "mean_confidence": (a.summary or {}).get("mean_confidence"),
                    "source": a.source.value,
                    "model_version": a.model_version,
                    "model_variant": a.model_variant,
                }
                for a in items
            ],
        }


def get_model_metadata(cc: CallContext, model_id: str) -> dict[str, Any]:
    """Version, training data, evaluation (real and synthetic kept apart) and limitations of an installed model."""
    from app.agents.provenance import provenance

    return provenance(model_id)


ML = frozenset({"ml"})
SPECS = [
    ToolSpec(
        "analyze_health_anomaly",
        analyze_health_anomaly,
        AnomalyArgs,
        ML,
        lambda o: {"days_analysed": len(o["days"]), "methods_run": o["methods_run"]},
    ),
    ToolSpec(
        "predict_activity",
        predict_activity,
        RecordingArgs,
        ML,
        lambda o: {"windows": o["windows"], "model_version": o["model"]["version"]},
    ),
    ToolSpec(
        "detect_fall_like_event",
        detect_fall_like_event,
        RecordingArgs,
        ML,
        lambda o: {"candidates": o["candidates"], "events_created": o["events_created"], "method": o["method"]},
    ),
    ToolSpec(
        "get_fall_event_history", get_fall_event_history, LimitArgs, ML, lambda o: {"items_returned": len(o["pending"])}
    ),
    ToolSpec(
        "get_activity_history", get_activity_history, LimitArgs, ML, lambda o: {"items_returned": len(o["items"])}
    ),
    ToolSpec(
        "get_model_metadata",
        get_model_metadata,
        ModelArgs,
        frozenset({"ml", "report"}),
        lambda o: {"model": o.get("model"), "version": o.get("version"), "available": o.get("available")},
    ),
]
