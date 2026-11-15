"""Personal-baseline anomaly analysis over a patient's measurements."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from healthmax_ml.inference.anomaly import METHODS, AnomalyReport, daily_matrix, detect
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.ml import runtime
from app.models.health import Measurement, MeasurementSource
from app.models.ml import AnomalyFinding, AnomalyRun
from app.models.user import User
from app.monitoring import trends
from app.schemas.common import PageParams
from app.schemas.ml import AnomalyDayRead, AnomalyRequest, AnomalyRunRead, DeviationRead
from app.services import audit_service
from app.services.access_control import Access
from app.services.activity_service import has_ai_consent
from app.services.context import RequestContext
from app.services.measurement_service import patient_tz, resolve_patient

FEATURE_LABELS: dict[str, tuple[str, str, int]] = {
    "heart_rate_mean": ("Average heart rate", "bpm", 0),
    "heart_rate_night": ("Overnight heart rate (00:00–06:00)", "bpm", 0),
    "spo2_mean": ("Average blood oxygen", "%", 1),
    "body_temperature_mean": ("Body temperature", "°C", 1),
    "respiratory_rate_mean": ("Respiratory rate", "breaths/min", 1),
    "systolic_bp_mean": ("Systolic blood pressure", "mmHg", 0),
    "diastolic_bp_mean": ("Diastolic blood pressure", "mmHg", 0),
    "blood_glucose_mean": ("Blood glucose", "mg/dL", 0),
    "weight_mean": ("Body weight", "kg", 1),
    "steps_total": ("Steps", "steps", 0),
    "active_minutes_total": ("Active minutes", "min", 0),
    "sleep_duration_total": ("Sleep", "h", 1),
}
NOTICE = (
    "These are statistical comparisons with your own recent data. An unusual day is not a diagnosis and a normal "
    "result does not rule anything out. Talk to a clinician about changes that concern you; for urgent symptoms "
    "contact emergency services."
)
METHOD_LABELS = {"robust_z": "robust z-score", "isolation_forest": "Isolation Forest", "autoencoder": "autoencoder"}


def _fmt(v: float, decimals: int) -> str:
    return f"{v:,.{decimals}f}"


def _deviation(d: Any) -> DeviationRead:
    label, unit, dec = FEATURE_LABELS.get(d.feature, (d.feature, "", 1))
    direction = "higher" if d.z > 0 else "lower"
    text = (
        f"{label}: {_fmt(d.value, dec)} {unit}, {direction} than your usual {_fmt(d.baseline_median, dec)} {unit} "
        f"(typical range {_fmt(d.baseline_low, dec)}–{_fmt(d.baseline_high, dec)})."
    )
    return DeviationRead(
        feature=d.feature,
        label=label,
        unit=unit,
        value=round(d.value, 3),
        baseline_median=round(d.baseline_median, 3),
        baseline_low=round(d.baseline_low, 3),
        baseline_high=round(d.baseline_high, 3),
        z=d.z,
        direction=direction,
        text=text,
    )


def _to_read(run: AnomalyRun) -> AnomalyRunRead:
    r = run.report
    return AnomalyRunRead(
        id=run.id,
        patient_id=run.patient_id,
        created_at=run.created_at,
        analysis_start=run.analysis_start,
        analysis_end=run.analysis_end,
        baseline_start=run.baseline_start,
        baseline_end=run.baseline_end,
        baseline_days=run.baseline_days,
        flagged_days=run.flagged_days,
        includes_simulated=run.includes_simulated,
        ml_consent=run.ml_consent,
        methods_run=r["methods_run"],
        methods_skipped=r["methods_skipped"],
        features_used=r["features_used"],
        features_skipped=r["features_skipped"],
        thresholds=r["thresholds"],
        days=[AnomalyDayRead(**d) for d in r["days"]],
        notice=r["notice"],
    )


def analyze(
    db: Session, actor: User, patient_id: uuid.UUID | None, data: AnomalyRequest, ctx: RequestContext
) -> AnomalyRunRead:
    patient = resolve_patient(db, actor, patient_id, Access.READ)
    tz = patient_tz(patient)
    consent = has_ai_consent(patient)
    requested = data.methods or list(METHODS)
    methods = [m for m in requested if consent or m == "robust_z"]
    skipped_consent = {
        m: "AI analysis consent is off; only statistical checks run" for m in requested if m not in methods
    }

    today = datetime.now(tz).date()
    # Only complete days by default: a partial "today" (steps so far, half a night) would look unusual.
    last_day = today if data.include_today else today - timedelta(days=1)
    first_day = last_day - timedelta(days=data.analysis_days + data.baseline_days - 1)
    start = trends.local_day_bounds(first_day, tz)[0].astimezone(UTC)
    end = trends.local_day_bounds(last_day, tz)[1].astimezone(UTC)
    rows = db.execute(
        select(Measurement.metric_type, Measurement.measured_at, Measurement.value, Measurement.source).where(
            Measurement.patient_id == patient.id,
            Measurement.measured_at >= start,
            Measurement.measured_at < end,
            Measurement.source != MeasurementSource.MODEL_ESTIMATE,  # never analyse model output as data
        )
    ).all()
    includes_sim = any(r[3] == MeasurementSource.SIMULATED for r in rows)
    local = [(str(r[0]), r[1].astimezone(tz).date(), r[1].astimezone(tz).hour, float(r[2])) for r in rows]
    dates, names, X = daily_matrix(local)
    # The analysis window is the most recent `analysis_days` days that have data; days with no readings are skipped.
    rep: AnomalyReport = (
        runtime.with_timeout(
            detect,
            dates,
            names,
            X,
            analysis_days=data.analysis_days,
            baseline_days=data.baseline_days,
            methods=methods,
        )
        if dates
        else AnomalyReport(None, None, 0, 0, [], {}, [], {}, {}, [])
    )
    if not dates:
        rep.methods_skipped = dict.fromkeys(methods, "no measurements in the selected period")
    rep.methods_skipped.update(skipped_consent)

    days = [
        AnomalyDayRead(
            date=d.date,
            flagged=d.flagged,
            methods_flagged=d.methods_flagged,
            robust_z_max=d.robust_z_max,
            if_score=d.if_score,
            ae_error=d.ae_error,
            confidence=d.confidence,
            severity=d.severity,
            deviations=[_deviation(x) for x in d.deviations],
            missing_features=d.missing_features,
        )
        for d in rep.days
    ]
    notice = NOTICE + (" This analysis includes simulated demonstration data." if includes_sim else "")
    run = AnomalyRun(
        patient_id=patient.id,
        requested_by_id=actor.id,
        analysis_start=days[0].date if days else None,
        analysis_end=days[-1].date if days else None,
        baseline_start=rep.baseline_start,
        baseline_end=rep.baseline_end,
        baseline_days=rep.baseline_days,
        flagged_days=sum(d.flagged for d in days),
        includes_simulated=includes_sim,
        ml_consent=consent,
        report={
            "methods_run": rep.methods_run,
            "methods_skipped": rep.methods_skipped,
            "features_used": rep.features_used,
            "features_skipped": rep.features_skipped,
            "thresholds": rep.thresholds,
            "days": [d.model_dump(mode="json") for d in days],
            "notice": notice,
            "params": data.model_dump(),
        },
    )
    db.add(run)
    db.flush()
    for d in days:
        if d.flagged:
            db.add(
                AnomalyFinding(
                    run_id=run.id,
                    patient_id=patient.id,
                    day=d.date,
                    confidence=d.confidence,
                    severity=d.severity,
                    methods_flagged=d.methods_flagged,
                    robust_z_max=d.robust_z_max,
                    deviations=[x.model_dump(mode="json") for x in d.deviations],
                )
            )
    audit_service.record(
        db,
        "ml.anomaly_analyze",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="patient",
        resource_id=patient.id,
        details={"flagged_days": run.flagged_days, "methods": rep.methods_run},
    )
    from app.services import notification_service

    notification_service.on_anomaly_run(db, patient, run)
    db.commit()
    db.refresh(run)
    return _to_read(run)


def history(db: Session, actor: User, patient_id: uuid.UUID | None, params: PageParams) -> tuple[list[AnomalyRun], int]:
    patient = resolve_patient(db, actor, patient_id, Access.READ)
    stmt = select(AnomalyRun).where(AnomalyRun.patient_id == patient.id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(AnomalyRun.created_at.desc()).offset(params.offset).limit(params.page_size))
    return list(items), total


def get_run(db: Session, actor: User, run_id: uuid.UUID) -> AnomalyRunRead:
    run = db.get(AnomalyRun, run_id)
    if run is None:
        raise NotFoundError("Analysis not found.")
    resolve_patient(db, actor, run.patient_id, Access.READ)
    return _to_read(run)
