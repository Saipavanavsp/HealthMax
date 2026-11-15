"""Activity recognition: inference, storage, history and demo recordings."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from healthmax_ml.preprocessing.signals import SignalError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError, NotFoundError, PermissionDeniedError
from app.ml import runtime
from app.models.ml import ActivityPrediction, InputSource
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.ml import (
    ActivityPredictRequest,
    ActivityPredictResponse,
    DemoRecording,
    DemoRecordingInfo,
    ModelInfo,
    WindowPredictionRead,
)
from app.services import audit_service
from app.services.access_control import Access
from app.services.context import RequestContext
from app.services.measurement_service import resolve_patient

NOTICE = (
    "Activity labels are model estimates from motion data, not observations. They are most reliable for a phone "
    "worn at the waist, like the data the model was trained on."
)


class SignalValidationError(AppError):
    status_code = 422
    code = "invalid_signal"


def has_ai_consent(patient: User) -> bool:
    return bool(patient.patient_profile and patient.patient_profile.consent_ai_processing)


def require_ai_consent(patient: User, actor: User) -> None:
    if not has_ai_consent(patient):
        who = "You have" if actor.id == patient.id else "This patient has"
        raise PermissionDeniedError(
            f"{who} not consented to AI analysis of health data. "
            "Turn on 'Let AI features analyse my data' in Settings to use activity recognition."
        )


def model_info(meta: dict[str, Any], variant: str) -> ModelInfo:
    m = meta["models"].get(variant, {})
    test = m.get("test", {})
    return ModelInfo(
        name="har",
        version=meta["version"],
        variant=variant,
        trained_on=meta["data"]["dataset"],
        synthetic_training_data=False,
        test_metrics={k: test.get(k) for k in ("accuracy", "macro_f1", "macro_precision", "macro_recall", "n")},
    )


def predict(
    db: Session, actor: User, patient_id: uuid.UUID | None, data: ActivityPredictRequest, ctx: RequestContext
) -> ActivityPredictResponse:
    patient = resolve_patient(db, actor, patient_id, Access.WRITE)
    require_ai_consent(patient, actor)
    if len(data.acc) > get_settings().ml_max_samples:
        raise SignalValidationError(f"At most {get_settings().ml_max_samples} samples per request.")
    predictor = runtime.har_predictor()
    try:
        variant, windows = runtime.with_timeout(
            predictor.predict, data.acc, data.gyro, data.sample_rate_hz, data.acc_unit, data.model
        )
    except SignalError as exc:
        raise SignalValidationError(str(exc)) from exc
    from healthmax_ml.inference.har import summarize

    summary = summarize(windows)
    rows = [
        WindowPredictionRead(
            index=w.index,
            start_s=w.start_s,
            end_s=w.end_s,
            start_time=data.recorded_at + timedelta(seconds=w.start_s),
            end_time=data.recorded_at + timedelta(seconds=w.end_s),
            label=w.label,
            confidence=w.confidence,
            probabilities=w.probabilities,
        )
        for w in windows
    ]
    pred_id = None
    if data.store:
        rec = ActivityPrediction(
            patient_id=patient.id,
            recorded_at=data.recorded_at,
            duration_s=data.duration_s,
            source=InputSource(data.source),
            model_version=predictor.version,
            model_variant=variant,
            dominant_activity=summary["dominant_activity"],
            summary=summary,
            windows=[
                {"start_s": r.start_s, "end_s": r.end_s, "label": r.label, "confidence": r.confidence} for r in rows
            ],
            created_by_id=actor.id,
        )
        db.add(rec)
        db.flush()
        pred_id = rec.id
    audit_service.record(
        db,
        "ml.activity_predict",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="patient",
        resource_id=patient.id,
        details={"windows": len(rows), "model": variant, "stored": data.store},
    )
    db.commit()
    return ActivityPredictResponse(
        prediction_id=pred_id,
        model=model_info(predictor.meta, variant),
        source=InputSource(data.source),
        duration_s=data.duration_s,
        windows=rows,
        summary=summary,
        notice=NOTICE,
    )


def history(
    db: Session, actor: User, patient_id: uuid.UUID | None, params: PageParams
) -> tuple[list[ActivityPrediction], int]:
    patient = resolve_patient(db, actor, patient_id, Access.READ)
    stmt = select(ActivityPrediction).where(ActivityPrediction.patient_id == patient.id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(ActivityPrediction.created_at.desc()).offset(params.offset).limit(params.page_size)
    )
    return list(items), total


def get_prediction(db: Session, actor: User, prediction_id: uuid.UUID) -> ActivityPrediction:
    rec = db.get(ActivityPrediction, prediction_id)
    if rec is None:
        raise NotFoundError("Prediction not found.")
    resolve_patient(db, actor, rec.patient_id, Access.READ)
    return rec


def _recordings(model: str) -> list[dict[str, Any]]:
    try:
        return list(runtime.store().load_json(model, "demo_recordings.json"))
    except Exception as exc:
        raise runtime.ModelUnavailableError("Demo recordings are not available until the model is trained.") from exc


def demo_list(model: str) -> list[DemoRecordingInfo]:
    out = []
    for r in _recordings(model):
        out.append(
            DemoRecordingInfo(
                id=r["id"],
                title=r["title"],
                description=r.get("description"),
                source=r["source"],
                synthetic=bool(r.get("synthetic", False)),
                sample_rate_hz=r["sample_rate_hz"],
                duration_s=round(len(r["acc"]) / r["sample_rate_hz"], 2),
                expected_fall_like=r.get("expected_fall_like"),
                segments=r.get("segments"),
            )
        )
    return out


def demo_get(model: str, recording_id: str) -> DemoRecording:
    for r in _recordings(model):
        if r["id"] == recording_id:
            info = next(i for i in demo_list(model) if i.id == recording_id)
            return DemoRecording(**info.model_dump(), acc_unit=r["acc_unit"], acc=r["acc"], gyro=r.get("gyro"))
    raise NotFoundError("Demo recording not found.")
