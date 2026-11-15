"""ML endpoints: activity recognition, fall-like event detection, anomaly analysis, model info."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from healthmax_ml.models.registry import ArtifactError

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core.exceptions import NotFoundError
from app.core.rate_limit import rate_limit
from app.ml import runtime
from app.models.ml import FallEventStatus
from app.schemas.common import ErrorResponse, Page, PageParams
from app.schemas.ml import (
    ActivityPredictionRead,
    ActivityPredictRequest,
    ActivityPredictResponse,
    AnomalyRequest,
    AnomalyRunRead,
    AnomalyRunSummary,
    DemoRecording,
    DemoRecordingInfo,
    FallEventRead,
    FallPredictRequest,
    FallPredictResponse,
    FallReviewRequest,
    FallSettingsRead,
    FallSettingsUpdate,
)
from app.services import activity_service, anomaly_service, fall_service

_errors: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}
PatientParam = Annotated[uuid.UUID | None, Query(description="Optional for patients (defaults to self)")]
_ml_limit = [Depends(rate_limit("ml:inference", 30, 60))]

activity = APIRouter(prefix="/activity", tags=["activity recognition"], responses=_errors)
falls = APIRouter(prefix="/fall-detection", tags=["fall-like event detection"], responses=_errors)
anomaly = APIRouter(prefix="/anomaly", tags=["anomaly detection"], responses=_errors)
models = APIRouter(prefix="/ml", tags=["models"])


# ------------------------------------------------------------------ activity


@activity.post("/predict", response_model=ActivityPredictResponse, dependencies=_ml_limit)
def predict_activity(
    data: ActivityPredictRequest, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> ActivityPredictResponse:
    """Classify raw accelerometer (g or m/s²) + gyroscope (rad/s) samples into activities per 2.56 s window.
    Requires the patient's AI-analysis consent."""
    return activity_service.predict(db, user, patient_id, data, ctx)


@activity.get("/history", response_model=Page[ActivityPredictionRead])
def activity_history(
    user: CurrentUser, db: DbSession, params: Annotated[PageParams, Depends()], patient_id: PatientParam = None
) -> Page[ActivityPredictionRead]:
    items, total = activity_service.history(db, user, patient_id, params)
    return Page(
        items=[ActivityPredictionRead.model_validate(i) for i in items],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@activity.get("/history/{prediction_id}")
def activity_prediction(prediction_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    rec = activity_service.get_prediction(db, user, prediction_id)
    return {**ActivityPredictionRead.model_validate(rec).model_dump(mode="json"), "windows": rec.windows}


@activity.get("/samples", response_model=list[DemoRecordingInfo])
def activity_samples(_: CurrentUser) -> list[DemoRecordingInfo]:
    """Demo recordings from UCI HAR *test* participants (public research data, not patient data)."""
    return activity_service.demo_list("har")


@activity.get("/samples/{recording_id}", response_model=DemoRecording)
def activity_sample(recording_id: str, _: CurrentUser) -> DemoRecording:
    return activity_service.demo_get("har", recording_id)


# ------------------------------------------------------------------ falls


@falls.post("/predict", response_model=FallPredictResponse, dependencies=_ml_limit)
def predict_fall(
    data: FallPredictRequest, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> FallPredictResponse:
    """Scan motion samples for fall-like patterns. Detected events are stored as *pending review*."""
    return fall_service.predict(db, user, patient_id, data, ctx)


@falls.get("/events", response_model=Page[FallEventRead])
def fall_events(
    user: CurrentUser,
    db: DbSession,
    params: Annotated[PageParams, Depends()],
    patient_id: PatientParam = None,
    status_filter: Annotated[FallEventStatus | None, Query(alias="status")] = None,
) -> Page[FallEventRead]:
    items, total = fall_service.list_events(db, user, patient_id, params, status_filter)
    return Page(
        items=[FallEventRead.model_validate(i) for i in items],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@falls.post("/events/{event_id}/review", response_model=FallEventRead, responses={409: {"model": ErrorResponse}})
def review_fall_event(
    event_id: uuid.UUID, data: FallReviewRequest, user: CurrentUser, db: DbSession, ctx: Ctx
) -> FallEventRead:
    """Mark a fall-like event as a confirmed fall or a false alarm (patient, caregivers, professionals)."""
    return FallEventRead.model_validate(fall_service.review(db, user, event_id, data, ctx))


@falls.get("/settings", response_model=FallSettingsRead)
def fall_settings(user: CurrentUser, db: DbSession, patient_id: PatientParam = None) -> FallSettingsRead:
    return fall_service.read_settings(db, user, patient_id)


@falls.put("/settings", response_model=FallSettingsRead)
def update_fall_settings(
    data: FallSettingsUpdate, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> FallSettingsRead:
    """Turn event recording on/off and set the confidence needed to record an event (0.05-0.95)."""
    return fall_service.update_settings(db, user, patient_id, data, ctx)


@falls.get("/samples", response_model=list[DemoRecordingInfo])
def fall_samples(_: CurrentUser) -> list[DemoRecordingInfo]:
    """Demo motion windows. Synthetic unless the model was trained on MobiAct (see `synthetic`)."""
    return activity_service.demo_list("fall")


@falls.get("/samples/{recording_id}", response_model=DemoRecording)
def fall_sample(recording_id: str, _: CurrentUser) -> DemoRecording:
    return activity_service.demo_get("fall", recording_id)


# ------------------------------------------------------------------ anomaly


@anomaly.post("/analyze", response_model=AnomalyRunRead, status_code=status.HTTP_201_CREATED, dependencies=_ml_limit)
def analyze(
    data: AnomalyRequest, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> AnomalyRunRead:
    """Compare the most recent days with the patient's own baseline and explain unusual changes."""
    return anomaly_service.analyze(db, user, patient_id, data, ctx)


@anomaly.get("/history", response_model=Page[AnomalyRunSummary])
def anomaly_history(
    user: CurrentUser, db: DbSession, params: Annotated[PageParams, Depends()], patient_id: PatientParam = None
) -> Page[AnomalyRunSummary]:
    items, total = anomaly_service.history(db, user, patient_id, params)
    return Page(
        items=[AnomalyRunSummary.model_validate(i) for i in items],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@anomaly.get("/runs/{run_id}", response_model=AnomalyRunRead)
def anomaly_run(run_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AnomalyRunRead:
    return anomaly_service.get_run(db, user, run_id)


# ------------------------------------------------------------------ /api/v1/ml/* (documented paths)
# The same handlers are also served at /activity, /fall-detection and /anomaly for compatibility.

models.add_api_route(
    "/activity/predict",
    predict_activity,
    methods=["POST"],
    response_model=ActivityPredictResponse,
    dependencies=_ml_limit,
    responses=_errors,
    summary="Activity recognition",
)
models.add_api_route(
    "/fall/predict",
    predict_fall,
    methods=["POST"],
    response_model=FallPredictResponse,
    dependencies=_ml_limit,
    responses=_errors,
    summary="Fall-like event detection",
)
models.add_api_route(
    "/anomaly/analyze",
    analyze,
    methods=["POST"],
    response_model=AnomalyRunRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=_ml_limit,
    responses=_errors,
    summary="Anomaly analysis",
)
models.add_api_route(
    "/anomaly/history",
    anomaly_history,
    methods=["GET"],
    response_model=Page[AnomalyRunSummary],
    responses=_errors,
    summary="Anomaly analysis history",
)


# ------------------------------------------------------------------ model info

MODEL_IDS = ("har", "fall", "anomaly")


def _public(meta: dict[str, Any]) -> dict[str, Any]:
    """Metadata without file checksums and per-epoch histories."""
    out = {k: v for k, v in meta.items() if k not in ("files", "per_seed")}
    out["models"] = {
        name: {k: v for k, v in spec.items() if k != "history"} for name, spec in meta.get("models", {}).items()
    }
    return out


@models.get("/models")
def list_models(_: CurrentUser) -> list[dict[str, Any]]:
    """Installed model versions with their evaluation results, training data and limitations."""
    out = []
    for m in runtime.model_overview():
        meta = m.pop("metadata", None)
        if meta:
            m["metadata"] = _public(meta)
        out.append(m)
    return out


@models.get("/models/{model_id}", responses={404: {"model": ErrorResponse}})
def get_model(model_id: str, _: CurrentUser, version: str | None = None) -> dict[str, Any]:
    """Full card for one model (`har`, `fall` or `anomaly`): versions, per-model metrics, confusion matrices,
    data provenance and limitations."""
    if model_id not in MODEL_IDS:
        raise NotFoundError(f"Unknown model '{model_id}'. Available: {', '.join(MODEL_IDS)}.")
    store = runtime.store()
    try:
        meta = store.metadata(model_id, version)
    except ArtifactError as exc:
        raise NotFoundError(str(exc)) from exc
    root = store.root / model_id
    versions = sorted((p.name for p in root.iterdir() if p.is_dir()), reverse=True) if root.exists() else []
    return {
        "id": model_id,
        "current_version": store.current_version(model_id),
        "versions": versions,
        "metadata": _public(meta),
    }


@models.get("/evaluations")
def evaluations(_: CurrentUser) -> dict[str, Any]:
    """Evaluation summaries for every installed model: model comparisons on held-out data, stream-level fall
    results and the planted-episode anomaly report."""
    store = runtime.store()
    out: dict[str, Any] = {}
    for mid in MODEL_IDS:
        try:
            meta = store.metadata(mid)
        except ArtifactError as exc:
            out[mid] = {"available": False, "reason": str(exc)}
            continue
        if mid == "anomaly":
            out[mid] = {
                "available": True,
                "version": meta["version"],
                "dataset": meta["dataset"],
                "protocol": meta["protocol"],
                "results": meta["results"],
                "contributing_measurements": meta.get("contributing_measurements_on_detected_episode_days"),
                "share_from_planted_measurements": meta.get("share_of_contributions_from_planted_measurements"),
            }
            continue
        comparison = []
        for name, spec in meta.get("models", {}).items():
            test = spec.get("test", {})
            comparison.append(
                {
                    "model": name,
                    "algorithm": spec.get("algorithm"),
                    "validation_score": spec.get("validation_macro_f1", spec.get("validation_f1")),
                    "test": {k: v for k, v in test.items() if not isinstance(v, (dict, list))},
                    "stream": spec.get("stream"),
                    "train_seconds": spec.get("train_seconds"),
                }
            )
        out[mid] = {
            "available": True,
            "version": meta["version"],
            "served": meta.get("primary_model", meta.get("served_classifier")),
            "selection": meta.get("selection"),
            "dataset": meta.get("data", meta.get("dataset")),
            "comparison": comparison,
            "cross_dataset": meta.get("cross_dataset"),
        }
    return out
