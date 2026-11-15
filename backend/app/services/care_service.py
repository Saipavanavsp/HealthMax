"""Caregiver and professional centre: one status row per patient who shares data with the user.

Built from the same tables the other services use, limited to the patients ``accessible_patient_ids`` returns (an
active care relationship). Each row counts what may need a person's attention; it does not rank how ill anyone is.
Every view is audited per patient, like the other reads by someone other than the patient.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models.agents import AgentReport, AgentReportShare
from app.models.health import Measurement, MeasurementSource
from app.models.ml import AnomalyRun, FallEvent, FallEventStatus
from app.models.notifications import Notification
from app.models.user import CareRelationship, RelationshipStatus, Role, User
from app.monitoring.catalog import METRICS, Aggregation
from app.schemas.care import CareOverview, CarePatient
from app.services import audit_service
from app.services.access_control import Access, can_access_patient
from app.services.context import RequestContext
from app.services.measurement_service import get_thresholds


def _row(db: Session, actor: User, patient: User, relationship: str | None) -> CarePatient:
    now = utcnow()
    since = now - timedelta(hours=24)
    thresholds = get_thresholds(db, patient.id)
    rows = db.execute(
        select(Measurement.metric_type, Measurement.value, Measurement.source).where(
            Measurement.patient_id == patient.id, Measurement.measured_at >= since
        )
    ).all()
    out_of_range: dict[str, int] = {}
    simulated = False
    for mt, v, src in rows:
        simulated |= src == MeasurementSource.SIMULATED
        m = METRICS[mt]
        th = thresholds[mt]
        if m.aggregation is Aggregation.MEAN and (
            (th.low is not None and v < th.low) or (th.high is not None and v > th.high)
        ):
            out_of_range[m.label] = out_of_range.get(m.label, 0) + 1
    last_reading = db.scalar(select(func.max(Measurement.measured_at)).where(Measurement.patient_id == patient.id))
    pending_falls = (
        db.scalar(
            select(func.count())
            .select_from(FallEvent)
            .where(FallEvent.patient_id == patient.id, FallEvent.status == FallEventStatus.PENDING_REVIEW)
        )
        or 0
    )
    anomaly = db.scalar(
        select(AnomalyRun)
        .where(AnomalyRun.patient_id == patient.id, AnomalyRun.created_at >= now - timedelta(days=14))
        .order_by(AnomalyRun.created_at.desc())
        .limit(1)
    )
    unread = (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == actor.id, Notification.patient_id == patient.id, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    shared_ids = select(AgentReportShare.report_id).where(
        AgentReportShare.recipient_id == actor.id, AgentReportShare.revoked_at.is_(None)
    )
    report = db.scalar(
        select(AgentReport)
        .where(
            AgentReport.patient_id == patient.id,
            (AgentReport.status == "recorded")
            | AgentReport.id.in_(shared_ids)
            | (AgentReport.created_by_id == actor.id),
        )
        .order_by(AgentReport.created_at.desc())
        .limit(1)
    )

    reasons: list[str] = []
    if pending_falls:
        reasons.append(f"{pending_falls} fall-like event{'s' if pending_falls != 1 else ''} waiting for review")
    if out_of_range:
        n = sum(out_of_range.values())
        reasons.append(f"{n} reading{'s' if n != 1 else ''} outside thresholds in the last 24 hours")
    if anomaly is not None and anomaly.flagged_days:
        reasons.append(
            f"{anomaly.flagged_days} unusual day{'s' if anomaly.flagged_days != 1 else ''} in the last analysis"
        )
    stale = last_reading is None or (
        last_reading if last_reading.tzinfo else last_reading.replace(tzinfo=now.tzinfo)
    ) < now - timedelta(hours=48)
    if stale:
        reasons.append("No readings in the last 48 hours" if last_reading else "No readings yet")
    priority = 3 if pending_falls else 2 if out_of_range or (anomaly and anomaly.flagged_days) else 1 if stale else 0
    profile = patient.patient_profile
    return CarePatient(
        patient_id=patient.id,
        full_name=patient.full_name,
        relationship=relationship,
        last_reading_at=last_reading,
        readings_24h=len(rows),
        out_of_range_24h=out_of_range,
        pending_fall_reviews=int(pending_falls),
        last_anomaly_flagged_days=anomaly.flagged_days if anomaly else None,
        last_anomaly_at=anomaly.created_at if anomaly else None,
        unread_notifications=int(unread),
        latest_report_id=report.id if report else None,
        latest_report_title=report.title if report else None,
        latest_report_at=report.created_at if report else None,
        includes_simulated=simulated,
        ai_consent=bool(profile and profile.consent_ai_processing),
        attention=reasons,
        priority=priority,
        can_write=can_access_patient(db, actor, patient.id, Access.WRITE),
    )


def overview(db: Session, actor: User, ctx: RequestContext) -> CareOverview:
    if actor.role is Role.PATIENT:
        rels: list[tuple[User, str | None]] = [(actor, None)]
    else:
        rels = [
            (r.patient, r.relationship_type.value)
            for r in db.scalars(
                select(CareRelationship).where(
                    CareRelationship.member_id == actor.id, CareRelationship.status == RelationshipStatus.ACTIVE
                )
            )
        ]
    out = []
    for patient, rel in rels:
        if patient.deleted_at is not None or not can_access_patient(db, actor, patient.id, Access.READ):
            continue
        out.append(_row(db, actor, patient, rel))
        if actor.id != patient.id:
            audit_service.record(
                db, "care.overview.view", ctx=ctx, actor_id=actor.id, resource_type="patient", resource_id=patient.id
            )
    db.commit()
    out.sort(key=lambda p: (-p.priority, p.full_name.lower()))
    return CareOverview(
        patients=out,
        generated_at=utcnow(),
        notice="Counts of things that may need attention, not a measure of how unwell anyone is.",
    )
