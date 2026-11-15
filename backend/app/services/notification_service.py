"""In-app notifications: creation (with access checks, preferences and de-duplication), reading, preferences.

Triggers (called by the services that own the data, inside their transaction):
* readings outside the patient's thresholds, measured in the last 24 hours: one notification per metric, direction
  and local day, updated as more readings arrive (historical imports do not raise alerts);
* a fall-like event recorded for review (urgent; it is never described as a confirmed fall);
* an unusual-change analysis that flagged days;
* agent approvals requested, decided or expired; reports shared with someone;
* a document finished processing or failed.

Recipients for patient events: the patient and active care-team members (caregivers, professionals). Access is
checked when the notification is created and again whenever notifications are listed, so revoking access hides
them. Administrators do not receive patient notifications. Nothing is sent outside the app.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.core.security import utcnow
from app.models.notifications import (
    Notification,
    NotificationKind,
    NotificationPreference,
    NotificationSeverity,
)
from app.models.user import CareRelationship, RelationshipStatus, Role, User
from app.realtime.broker import queue_event
from app.schemas.common import PageParams
from app.services.access_control import Access, can_access_patient

LIVE_WINDOW = timedelta(hours=24)


# ------------------------------------------------------------------ preferences


def preferences(db: Session, user_id: uuid.UUID) -> NotificationPreference:
    pref = db.get(NotificationPreference, user_id)
    return pref or NotificationPreference(user_id=user_id, disabled_kinds=[], live_updates=True)


def set_preferences(db: Session, user: User, disabled_kinds: list[str], live_updates: bool) -> NotificationPreference:
    pref = db.get(NotificationPreference, user.id)
    if pref is None:
        pref = NotificationPreference(user_id=user.id)
        db.add(pref)
    pref.disabled_kinds = sorted({NotificationKind(k).value for k in disabled_kinds})
    pref.live_updates = live_updates
    db.commit()
    return pref


# ------------------------------------------------------------------ creation


def patient_audience(db: Session, patient_id: uuid.UUID) -> list[User]:
    members = db.scalars(
        select(User)
        .join(CareRelationship, CareRelationship.member_id == User.id)
        .where(CareRelationship.patient_id == patient_id, CareRelationship.status == RelationshipStatus.ACTIVE)
    ).all()
    patient = db.get(User, patient_id)
    return [u for u in [patient, *members] if u is not None and u.is_active and u.deleted_at is None]


def notify(
    db: Session,
    users: list[User],
    *,
    kind: NotificationKind,
    title: str | dict[uuid.UUID, str],
    body: str | None,
    dedupe_key: str,
    patient_id: uuid.UUID | None = None,
    severity: NotificationSeverity = NotificationSeverity.INFO,
    link: str | None = None,
    source: tuple[str, str] | None = None,
    data: dict[str, Any] | None = None,
    renotify: bool = True,
) -> int:
    """Create or update one notification per recipient. Does not commit; live events go out after the commit."""
    n = 0
    for user in users:
        if user.role is Role.ADMIN and patient_id is not None:
            continue
        if kind.value in preferences(db, user.id).disabled_kinds:
            continue
        if patient_id is not None and not can_access_patient(db, user, patient_id, Access.READ):
            continue
        t = title[user.id] if isinstance(title, dict) else title
        row = db.scalar(
            select(Notification).where(Notification.user_id == user.id, Notification.dedupe_key == dedupe_key)
        )
        if row is None:
            row = Notification(user_id=user.id, patient_id=patient_id, kind=kind, dedupe_key=dedupe_key)
            db.add(row)
        elif renotify:
            row.read_at = None
        row.severity, row.title, row.body, row.link = severity, t[:200], body, link
        row.source_type, row.source_id = source or (None, None)
        row.data = data or {}
        row.updated_at = utcnow()
        db.flush()
        queue_event(
            db,
            {
                "type": "notification",
                "users": [user.id],
                "id": str(row.id),
                "kind": kind.value,
                "severity": severity.value,
            },
        )
        n += 1
    return n


def _titles(users: list[User], patient: User, own: str, other: str) -> dict[uuid.UUID, str]:
    return {u.id: own if u.id == patient.id else other.format(name=patient.full_name) for u in users}


def _link(user_patient: bool, path: str, patient_id: uuid.UUID) -> str:
    return path if user_patient else f"{path}?patient={patient_id}"


def on_new_readings(
    db: Session, patient: User, readings: list[tuple[Any, float, datetime, Any]], additive: bool = True
) -> None:
    """``readings``: (metric_type, value in canonical unit, measured_at, source) just written for ``patient``.
    ``additive=False`` (a replaced series, e.g. regenerated demonstration data) sets the day's count instead of
    adding to it."""
    from app.monitoring.catalog import METRICS
    from app.services.measurement_service import get_thresholds, patient_tz

    if not readings:
        return
    queue_event(
        db,
        {
            "type": "measurements",
            "patient_id": patient.id,
            "metrics": sorted({str(getattr(r[0], "value", r[0])) for r in readings})[:20],
            "count": len(readings),
        },
    )
    now = utcnow()
    recent = [r for r in readings if r[2].replace(tzinfo=r[2].tzinfo or now.tzinfo) >= now - LIVE_WINDOW]
    if not recent:
        return
    thresholds = get_thresholds(db, patient.id)
    tz = patient_tz(patient)
    groups: dict[tuple[Any, str, str], dict[str, Any]] = defaultdict(lambda: {"count": 0, "simulated": False})
    for metric, value, at, source in recent:
        th = thresholds.get(metric)
        if th is None:
            continue
        direction = (
            "above"
            if th.high is not None and value > th.high
            else ("below" if th.low is not None and value < th.low else None)
        )
        if direction is None:
            continue
        day = at.astimezone(tz).date().isoformat()
        g = groups[(metric, day, direction)]
        g["count"] += 1
        g["simulated"] |= str(getattr(source, "value", source)) == "simulated"
        g["limit"] = th.high if direction == "above" else th.low
    if not groups:
        return
    audience = patient_audience(db, patient.id)
    for (metric, day, direction), g in groups.items():
        m = METRICS[metric]
        key = f"threshold:{patient.id}:{metric.value}:{day}:{direction}"
        prev = db.scalar(select(Notification.data).where(Notification.dedupe_key == key).limit(1)) or {}
        count = (int(prev.get("count", 0)) if additive else 0) + g["count"]
        sim = " These are simulated demonstration readings." if g["simulated"] else ""
        body = (
            f"{count} {m.label.lower()} reading{'s' if count != 1 else ''} on {day} "
            f"{'were' if count != 1 else 'was'} {direction} the {'upper' if direction == 'above' else 'lower'} "
            f"threshold of {g['limit']:g} {m.unit}.{sim} This is a highlight, not a diagnosis."
        )
        for u in audience:
            notify(
                db,
                [u],
                kind=NotificationKind.THRESHOLD,
                severity=NotificationSeverity.ATTENTION,
                title=f"{m.label} {direction} threshold" + ("" if u.id == patient.id else f" for {patient.full_name}"),
                body=body,
                dedupe_key=key,
                patient_id=patient.id,
                link=_link(u.id == patient.id, "/monitoring", patient.id),
                source=("metric", metric.value),
                data={
                    "count": count,
                    "metric": metric.value,
                    "day": day,
                    "direction": direction,
                    "simulated": g["simulated"],
                },
            )


def on_fall_events(db: Session, patient: User, events: list[Any]) -> None:
    if not events:
        return
    audience = patient_audience(db, patient.id)
    for ev in events:
        for u in audience:
            notify(
                db,
                [u],
                kind=NotificationKind.FALL_LIKE_EVENT,
                severity=NotificationSeverity.URGENT,
                title="Fall-like event waiting for review" + ("" if u.id == patient.id else f" ({patient.full_name})"),
                body=(
                    "A fall-like movement pattern was detected. It is not a confirmed fall: a person needs to "
                    "review it. If someone may be hurt, call your local emergency number."
                ),
                dedupe_key=f"fall:{ev.id}",
                patient_id=patient.id,
                link=_link(u.id == patient.id, "/fall-detection", patient.id),
                source=("fall_event", str(ev.id)),
                data={"confidence": round(float(ev.confidence), 2)},
                renotify=False,
            )


def on_anomaly_run(db: Session, patient: User, run: Any) -> None:
    if not run.flagged_days:
        return
    audience = patient_audience(db, patient.id)
    notify(
        db,
        audience,
        kind=NotificationKind.UNUSUAL_CHANGE,
        severity=NotificationSeverity.ATTENTION,
        title=_titles(audience, patient, "Unusual days found", "Unusual days found for {name}"),
        body=(
            f"{run.flagged_days} day{'s' if run.flagged_days != 1 else ''} between {run.analysis_start} and "
            f"{run.analysis_end} stood out from the personal baseline. Unusual is not the same as unhealthy."
        ),
        dedupe_key=f"anomaly:{run.id}",
        patient_id=patient.id,
        link="/anomalies",
        source=("anomaly_run", str(run.id)),
        data={"flagged_days": run.flagged_days},
        renotify=False,
    )


def on_approval_requested(db: Session, approval: Any, requester_id: uuid.UUID) -> None:
    approver = db.get(User, approval.approver_user_id) if approval.approver_user_id else None
    if approver is None or approver.id == requester_id:
        return
    notify(
        db,
        [approver],
        kind=NotificationKind.APPROVAL_REQUESTED,
        severity=NotificationSeverity.ATTENTION,
        title="Your approval is needed",
        body=approval.reason,
        dedupe_key=f"approval:{approval.id}",
        patient_id=approval.patient_id,
        link="/agents/approvals",
        source=("approval", str(approval.id)),
        data={"action": approval.action.value},
        renotify=False,
    )


def on_approval_decided(db: Session, approval: Any, requester_id: uuid.UUID, outcome: str) -> None:
    if approval.decided_by_id == requester_id and outcome != "expired":
        return
    requester = db.get(User, requester_id)
    if requester is None:
        return
    text = {"approved": "was approved", "rejected": "was not approved", "expired": "expired without a decision"}
    notify(
        db,
        [requester],
        kind=NotificationKind.APPROVAL_DECIDED,
        title=f"Your request {text.get(outcome, outcome)}",
        body=None,
        dedupe_key=f"approval-decided:{approval.id}",
        patient_id=approval.patient_id,
        link=f"/agents/runs/{approval.run_id}",
        source=("approval", str(approval.id)),
        data={"outcome": outcome, "action": approval.action.value},
    )


def on_report_shared(db: Session, report: Any, recipient_id: uuid.UUID) -> None:
    recipient = db.get(User, recipient_id)
    patient = db.get(User, report.patient_id) if report.patient_id else None
    if recipient is None or patient is None:
        return
    notify(
        db,
        [recipient],
        kind=NotificationKind.REPORT_SHARED,
        title=f"{patient.full_name} shared a report with you",
        body=report.title,
        dedupe_key=f"share:{report.id}:{recipient_id}",
        patient_id=patient.id,
        link=f"/reports?report={report.id}",
        source=("report", str(report.id)),
    )


def on_document_processed(db: Session, doc: Any) -> None:
    uploader = db.get(User, doc.uploaded_by_id) if doc.uploaded_by_id else None
    if uploader is None:
        return
    ok = str(doc.status.value) == "completed"
    notify(
        db,
        [uploader],
        kind=NotificationKind.DOCUMENT_PROCESSED,
        severity=NotificationSeverity.INFO if ok else NotificationSeverity.ATTENTION,
        title=f"“{doc.title[:120]}” is ready" if ok else f"“{doc.title[:120]}” could not be processed",
        body=None if ok else doc.error,
        dedupe_key=f"document:{doc.id}:{doc.status.value}:{doc.attempts}",
        link=f"/documents/{doc.id}/view" if ok else "/documents",
        source=("document", str(doc.id)),
    )


# ------------------------------------------------------------------ reading


def _visible(db: Session, user: User, rows: list[Notification]) -> list[Notification]:
    allowed: dict[uuid.UUID, bool] = {}
    out = []
    for r in rows:
        if r.patient_id is not None:
            if r.patient_id not in allowed:
                allowed[r.patient_id] = (
                    can_access_patient(db, user, r.patient_id, Access.READ) and user.role is not Role.ADMIN
                )
            if not allowed[r.patient_id]:
                continue
        out.append(r)
    return out


def list_for(
    db: Session, user: User, params: PageParams, unread_only: bool = False, patient_id: uuid.UUID | None = None
) -> tuple[list[Notification], int, int]:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    if patient_id is not None:
        stmt = stmt.where(Notification.patient_id == patient_id)
    rows = _visible(db, user, list(db.scalars(stmt.order_by(Notification.updated_at.desc()).limit(500))))
    unread = sum(1 for r in rows if r.read_at is None) if not unread_only else len(rows)
    return rows[params.offset : params.offset + params.page_size], len(rows), unread


def unread_count(db: Session, user: User) -> int:
    rows = db.scalars(
        select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)).limit(500)
    ).all()
    return len(_visible(db, user, list(rows)))


def mark_read(db: Session, user: User, notification_id: uuid.UUID, read: bool = True) -> Notification:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user.id or not _visible(db, user, [row]):
        raise NotFoundError("Notification not found.")
    row.read_at = utcnow() if read else None
    queue_event(db, {"type": "notification_read", "users": [user.id], "id": str(row.id)})
    db.commit()
    return row


def mark_all_read(db: Session, user: User) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    n = result.rowcount or 0  # type: ignore[attr-defined]
    queue_event(db, {"type": "notification_read", "users": [user.id], "all": True})
    db.commit()
    return int(n)


def purge_user(db: Session, user_id: uuid.UUID) -> None:
    """Account erasure (caller commits)."""
    from sqlalchemy import delete

    db.execute(delete(Notification).where((Notification.user_id == user_id) | (Notification.patient_id == user_id)))
    db.execute(delete(NotificationPreference).where(NotificationPreference.user_id == user_id))


def purge_old(db: Session, days: int = 90) -> int:
    from sqlalchemy import delete

    result = db.execute(
        delete(Notification).where(
            Notification.read_at.is_not(None), Notification.updated_at < utcnow() - timedelta(days=days)
        )
    )
    n = result.rowcount or 0  # type: ignore[attr-defined]
    db.commit()
    return int(n)
