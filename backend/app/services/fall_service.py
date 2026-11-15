"""Fall-like event detection, event history, human review and per-patient settings."""

from __future__ import annotations

import uuid
from datetime import timedelta

from healthmax_ml.preprocessing.signals import SignalError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from app.core.security import utcnow
from app.ml import runtime
from app.models.ml import FallDetectionSettings, FallEvent, FallEventStatus, InputSource
from app.models.user import Role, User
from app.schemas.common import PageParams
from app.schemas.ml import (
    FallCandidateRead,
    FallPredictRequest,
    FallPredictResponse,
    FallReviewRequest,
    FallSettingsRead,
    FallSettingsUpdate,
    ModelInfo,
)
from app.services import audit_service
from app.services.access_control import Access
from app.services.activity_service import SignalValidationError, has_ai_consent
from app.services.context import RequestContext
from app.services.measurement_service import resolve_patient

DEFAULT_SENSITIVITY = 0.5
NOTICE = (
    "A fall-like event is a movement pattern that resembles a fall. It is not a confirmed fall: a person must review "
    "it. HealthMax AI does not contact emergency services. If someone may be hurt, check on them or call your local "
    "emergency number."
)


def get_settings_for(db: Session, patient_id: uuid.UUID) -> FallSettingsRead:
    s = db.get(FallDetectionSettings, patient_id)
    if s is None:
        return FallSettingsRead(enabled=True, sensitivity=DEFAULT_SENSITIVITY, is_default=True)
    return FallSettingsRead(enabled=s.enabled, sensitivity=s.sensitivity, is_default=False)


def read_settings(db: Session, actor: User, patient_id: uuid.UUID | None) -> FallSettingsRead:
    patient = resolve_patient(db, actor, patient_id, Access.READ)
    return get_settings_for(db, patient.id)


def update_settings(
    db: Session, actor: User, patient_id: uuid.UUID | None, data: FallSettingsUpdate, ctx: RequestContext
) -> FallSettingsRead:
    patient = resolve_patient(db, actor, patient_id, Access.WRITE)
    s = db.get(FallDetectionSettings, patient.id)
    if s is None:
        s = FallDetectionSettings(patient_id=patient.id)
        db.add(s)
    s.enabled, s.sensitivity, s.updated_by_id = data.enabled, data.sensitivity, actor.id
    audit_service.record(
        db,
        "fall.settings_update",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="patient",
        resource_id=patient.id,
        details={"enabled": data.enabled, "sensitivity": data.sensitivity},
    )
    db.commit()
    return FallSettingsRead(enabled=s.enabled, sensitivity=s.sensitivity, is_default=False)


def _model_info(meta: dict | None, use_model: bool) -> ModelInfo:
    if not meta or not use_model:
        return ModelInfo(name="fall-rules", version="rules-v1", variant="rules", trained_on=None)
    ds = meta["dataset"]
    served = meta.get("served_classifier")
    ev = meta.get("models", {}).get(served, {}).get("test", {}) if served else {}
    return ModelInfo(
        name="fall",
        version=meta["version"],
        variant=f"rules+{served}" if served else "rules+classifier",
        trained_on=ds["name"],
        synthetic_training_data=bool(ds.get("synthetic")),
        test_metrics={k: ev.get(k) for k in ("precision", "recall_sensitivity", "specificity", "f1", "n")},
    )


def predict(
    db: Session, actor: User, patient_id: uuid.UUID | None, data: FallPredictRequest, ctx: RequestContext
) -> FallPredictResponse:
    patient = resolve_patient(db, actor, patient_id, Access.WRITE)
    if len(data.acc) > get_settings().ml_max_samples:
        raise SignalValidationError(f"At most {get_settings().ml_max_samples} samples per request.")
    settings = get_settings_for(db, patient.id)
    detector = runtime.fall_detector()
    # Without AI consent only the transparent rule detector runs.
    use_model = has_ai_consent(patient) and detector.meta is not None
    try:
        cands = runtime.with_timeout(
            detector.detect,
            data.acc,
            data.gyro,
            data.sample_rate_hz,
            data.acc_unit,
            settings.sensitivity,
            use_classifier=use_model,
        )
    except SignalError as exc:
        raise SignalValidationError(str(exc)) from exc
    info = _model_info(detector.meta, use_model)
    out: list[FallCandidateRead] = []
    created = 0
    recorded: list[FallEvent] = []
    for c in cands:
        occurred = data.recorded_at + timedelta(seconds=c.peak_time_s)
        event_id = None
        if c.fall_like and settings.enabled and data.record:
            ev = FallEvent(
                patient_id=patient.id,
                occurred_at=occurred,
                confidence=c.confidence,
                rule_score=c.rule_score,
                model_probability=c.model_probability,
                model_version=info.version,
                sensitivity=settings.sensitivity,
                source=InputSource(data.source),
                explanation={
                    "criteria": c.criteria,
                    "phases": c.phases,
                    "method": info.variant,
                    "synthetic_training_data": info.synthetic_training_data,
                },
                created_by_id=actor.id,
            )
            db.add(ev)
            db.flush()
            event_id = ev.id
            created += 1
            recorded.append(ev)
        out.append(
            FallCandidateRead(
                peak_time_s=c.peak_time_s,
                occurred_at=occurred,
                fall_like=c.fall_like,
                confidence=c.confidence,
                rule_score=c.rule_score,
                rule_fall_like=c.rule_fall_like,
                model_probability=c.model_probability,
                criteria=c.criteria,
                phases=c.phases,
                event_id=event_id,
                verification_status="pending_review" if event_id else "not_recorded",
            )
        )
    audit_service.record(
        db,
        "ml.fall_predict",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="patient",
        resource_id=patient.id,
        details={"candidates": len(out), "events_created": created, "method": info.variant},
    )
    from app.services import notification_service

    notification_service.on_fall_events(db, patient, recorded)  # every event still needs a person to review it
    db.commit()
    notice = NOTICE
    if info.synthetic_training_data:
        notice += " The classifier was trained on synthetic signals only; its real-world accuracy is unknown."
    if not use_model and detector.meta is not None:
        notice += " Only the rule-based detector ran because AI analysis consent is off."
    return FallPredictResponse(
        model=info,
        method="rules+classifier" if use_model else "rules",
        sensitivity=settings.sensitivity,
        detection_enabled=settings.enabled,
        candidates=out,
        events_created=created,
        notice=notice,
    )


def list_events(
    db: Session, actor: User, patient_id: uuid.UUID | None, params: PageParams, status: FallEventStatus | None
) -> tuple[list[FallEvent], int]:
    patient = resolve_patient(db, actor, patient_id, Access.READ)
    stmt = select(FallEvent).where(FallEvent.patient_id == patient.id)
    if status:
        stmt = stmt.where(FallEvent.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(FallEvent.occurred_at.desc()).offset(params.offset).limit(params.page_size))
    return list(items), total


def review(db: Session, actor: User, event_id: uuid.UUID, data: FallReviewRequest, ctx: RequestContext) -> FallEvent:
    ev = db.get(FallEvent, event_id)
    if ev is None:
        raise NotFoundError("Event not found.")
    # Verification is the caregiver workflow, so readers with a care relationship may review (not admins).
    resolve_patient(db, actor, ev.patient_id, Access.READ)
    if actor.role is Role.ADMIN:
        raise PermissionDeniedError("Administrators cannot review patient events.")
    if ev.status is not FallEventStatus.PENDING_REVIEW:
        raise ConflictError("This event has already been reviewed.")
    ev.status = FallEventStatus(data.status)
    ev.reviewed_by_id, ev.reviewed_at, ev.review_note = actor.id, utcnow(), data.note
    audit_service.record(
        db,
        "fall.review",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="fall_event",
        resource_id=ev.id,
        details={"status": data.status},
    )
    db.commit()
    db.refresh(ev)
    return ev
