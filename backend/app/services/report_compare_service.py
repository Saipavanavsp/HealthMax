"""Lab report vs device comparison.

Flow: a private ``medical_report`` finishes processing -> values and the sample collection time are read from its
pages (rules, no language model; only with the patient's AI-analysis consent, the same rule that allowed indexing)
-> the patient (or a professional with write access) confirms or corrects them -> each confirmed value is compared
with the closest reading of the same metric for the SAME patient_id, within the configured window:

* real reports use only ``source = device`` readings; reports marked as demo use only ``source = simulated``;
  manual entries and model estimates are never used, and demo and real data are never mixed;
* the lab report is the primary value; device readings are never changed or deleted;
* the comparison is always shown; an in-app notification is sent only when a difference reaches the configured
  display setting, once per distinct set of differences;
* readings that arrive after confirmation are checked too (``on_new_readings``).

Health values never go into logs or audit details.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.core.security import utcnow
from app.models.documents import Document, DocumentCategory, DocumentPage, DocumentStatus, Visibility
from app.models.health import Measurement, MeasurementSource
from app.models.lab import ReportLabValue, ReportReview, ReviewStatus
from app.models.notifications import NotificationKind, NotificationSeverity
from app.models.user import User
from app.monitoring.catalog import METRICS, MetricType, PlausibilityError, UnitError, normalize, to_canonical
from app.reports_compare.catalog import TESTS, ReportTest
from app.reports_compare.extract import extract
from app.services import audit_service
from app.services.access_control import Access, get_accessible_patient
from app.services.context import RequestContext
from app.services.measurement_service import BadRequestError

log = get_logger(__name__)

DISCLAIMER = "The lab report is used as the primary value. Ask your doctor if you are unsure."
NO_MATCH = "No device reading found near this time"
SETTINGS_NOTE = "These are display settings that decide when a difference is pointed out. They are not medical limits."


# ------------------------------------------------------------------ settings


@dataclass(frozen=True)
class Rule:
    kind: str  # "percent" | "absolute"
    limit: float
    same_day: bool = False


def rules() -> dict[MetricType, Rule]:
    s = get_settings()
    return {
        MetricType.BLOOD_GLUCOSE: Rule("percent", s.report_compare_glucose_percent),
        MetricType.HEART_RATE: Rule("absolute", s.report_compare_heart_rate_bpm),
        MetricType.SYSTOLIC_BP: Rule("absolute", s.report_compare_blood_pressure_mmhg),
        MetricType.DIASTOLIC_BP: Rule("absolute", s.report_compare_blood_pressure_mmhg),
        MetricType.SPO2: Rule("absolute", s.report_compare_spo2_points),  # percentage points
        MetricType.BODY_TEMPERATURE: Rule("absolute", s.report_compare_temperature_c),  # always in °C
        MetricType.RESPIRATORY_RATE: Rule("absolute", s.report_compare_respiratory_rate),
        MetricType.WEIGHT: Rule("percent", s.report_compare_weight_percent, same_day=True),
    }
    # Steps, active minutes and sleep are never compared.


def settings_view() -> dict[str, Any]:
    s = get_settings()
    return {
        "window_minutes": s.report_compare_window_minutes,
        "rules": {m.value: {"kind": r.kind, "limit": r.limit, "same_day": r.same_day} for m, r in rules().items()},
        "note": SETTINGS_NOTE,
    }


# ------------------------------------------------------------------ extraction


def _is_report(doc: Document) -> bool:
    return (
        doc.visibility is Visibility.PRIVATE
        and doc.category is DocumentCategory.MEDICAL_REPORT
        and doc.patient_id is not None
    )


def extract_for_document(db: Session, doc: Document) -> ReportReview | None:
    """Read values from a processed report into a review waiting for confirmation. A confirmed review is never
    overwritten (reindexing keeps what the person confirmed). Does not commit."""
    from app.services.activity_service import has_ai_consent
    from app.services.measurement_service import patient_tz

    if not _is_report(doc):
        return None
    patient = db.get(User, doc.patient_id)
    if patient is None or not has_ai_consent(patient):
        return None
    review = db.get(ReportReview, doc.id)
    if review is not None and review.status is ReviewStatus.CONFIRMED:
        return review
    pages = [
        (p.page_number, p.text)
        for p in db.scalars(
            select(DocumentPage).where(DocumentPage.document_id == doc.id).order_by(DocumentPage.page_number)
        )
    ]
    result = extract(pages, patient_tz(patient))
    if review is None:
        review = ReportReview(document_id=doc.id, patient_id=patient.id, status=ReviewStatus.NEEDS_REVIEW)
        db.add(review)
    review.collected_at_extracted = result.collected_at
    review.collected_at_text = result.collected_at_text
    review.extraction_note = result.note
    db.flush()
    db.execute(delete(ReportLabValue).where(ReportLabValue.document_id == doc.id))
    for v in result.values:
        db.add(
            ReportLabValue(
                document_id=doc.id,
                patient_id=patient.id,
                test_key=v.test_key,
                extracted_value=v.value,
                extracted_unit=v.unit,
                reference_range=v.reference_range,
                source_page=v.page,
                note=v.note,
            )
        )
    db.flush()
    log.info("lab_review.extracted", document_id=str(doc.id), values=len(result.values))
    return review


def on_document_completed(db: Session, doc: Document) -> None:
    """Called inside the processing transaction. Never fails processing."""
    try:
        with db.begin_nested():
            extract_for_document(db, doc)
    except Exception as exc:  # noqa: BLE001 - reading lab values must never fail document processing
        log.warning("lab_review.extract_failed", document_id=str(doc.id), error_type=type(exc).__name__)


# ------------------------------------------------------------------ access


def _report_for(db: Session, actor: User, document_id: uuid.UUID, access: Access) -> tuple[Document, User]:
    from app.services.document_service import get_visible

    doc = get_visible(db, actor, document_id)  # 404 for admins and anyone without access
    if not _is_report(doc) or doc.patient_id is None:
        raise NotFoundError("This document is not a private medical report.")
    patient = get_accessible_patient(db, actor, doc.patient_id, access)
    return doc, patient


# ------------------------------------------------------------------ comparison


@dataclass
class Comparison:
    test_key: str
    metric: MetricType
    unit: str
    report_value: float  # canonical unit
    measured_at: datetime | None
    device_value: float | None = None
    device_measured_at: datetime | None = None
    device_source: str | None = None
    measurement_id: uuid.UUID | None = None
    difference: float | None = None
    percent: float | None = None
    notify: bool = False
    status: str = "no_match"  # matched | no_match | no_time


def _window() -> timedelta:
    return timedelta(minutes=get_settings().report_compare_window_minutes)


def find_closest(
    db: Session, patient: User, metric: MetricType, at: datetime, demo: bool, same_day: bool = False
) -> Measurement | None:
    """Closest reading of ``metric`` for this patient only, from device (real) or simulated (demo) data only."""
    source = MeasurementSource.SIMULATED if demo else MeasurementSource.DEVICE
    if same_day:
        from app.services.measurement_service import patient_tz

        tz = patient_tz(patient)
        local = at.astimezone(tz)
        start = local.replace(hour=0, minute=0, second=0, microsecond=0)
        lo, hi = start, start + timedelta(days=1) - timedelta(microseconds=1)
    else:
        lo, hi = at - _window(), at + _window()
    rows = db.scalars(
        select(Measurement).where(
            Measurement.patient_id == patient.id,
            Measurement.metric_type == metric,
            Measurement.source == source,
            Measurement.measured_at >= lo,
            Measurement.measured_at <= hi,
        )
    ).all()
    if not rows:
        return None
    return min(rows, key=lambda r: (abs((r.measured_at - at).total_seconds()), r.measured_at))


def _exceeds(rule: Rule, diff: float, percent: float | None) -> bool:
    if rule.kind == "percent":
        return percent is not None and round(percent, 6) >= rule.limit
    return round(abs(diff), 6) >= rule.limit


def compare(db: Session, review: ReportReview, patient: User) -> list[Comparison]:
    if review.status is not ReviewStatus.CONFIRMED:
        return []  # nothing is compared before a person confirms the values
    out: list[Comparison] = []
    rule_map = rules()
    values = db.scalars(select(ReportLabValue).where(ReportLabValue.document_id == review.document_id)).all()
    order = list(TESTS)
    for v in sorted(values, key=lambda x: order.index(x.test_key) if x.test_key in TESTS else len(order)):
        test = TESTS.get(v.test_key)
        if test is None or test.metric is None or v.value is None or v.test_key not in _comparable_keys(rule_map):
            continue
        metric = test.metric
        rule = rule_map[metric]
        canon = to_canonical(metric, v.value, v.unit)
        at = v.measured_at or review.collected_at
        c = Comparison(v.test_key, metric, METRICS[metric].unit, round(canon, 4), at)
        if at is None:
            c.status = "no_time"
            out.append(c)
            continue
        m = find_closest(db, patient, metric, at, review.is_demo, rule.same_day)
        if m is not None:
            c.status = "matched"
            c.device_value, c.device_measured_at, c.device_source = m.value, m.measured_at, m.source.value
            c.measurement_id = m.id
            c.difference = round(m.value - canon, 4)  # device - report
            # SpO2 is itself a percentage: its difference is shown in percentage points only, never as a % of a %.
            relative = bool(canon) and metric is not MetricType.SPO2
            c.percent = round(abs(m.value - canon) / canon * 100, 4) if relative else None
            c.notify = _exceeds(rule, c.difference, c.percent)
        out.append(c)
    return out


def _comparable_keys(rule_map: dict[MetricType, Rule]) -> set[str]:
    return {k for k, t in TESTS.items() if t.metric is not None and t.metric in rule_map}


def _fmt(v: float, decimals: int) -> str:
    return f"{round(v, decimals):.{decimals}f}" if decimals else f"{round(v):d}"


def _pct(p: float) -> str:
    r = round(p, 1)
    return f"{r:g}%"


def describe(c: Comparison, demo: bool) -> str:
    m = METRICS[c.metric]
    d = m.decimals
    dev = "Device (simulated)" if demo else "Device"
    if c.device_value is None or c.difference is None:
        raise ValueError("describe() needs a matched comparison")
    pct = f" ({_pct(c.percent)})" if c.percent is not None else ""

    def u(v: float) -> str:
        return f"{_fmt(v, d)}%" if m.unit == "%" else f"{_fmt(v, d)} {m.unit}"

    diff = (
        f"{_fmt(abs(c.difference), d)} percentage point{'' if abs(c.difference) == 1 else 's'}"
        if c.metric is MetricType.SPO2
        else u(abs(c.difference))
    )
    label = TESTS[c.test_key].label
    prefix = "" if c.metric is MetricType.BLOOD_GLUCOSE else f"{label}. "
    return f"{prefix}Lab report: {u(c.report_value)}. {dev}: {u(c.device_value)}. Difference: {diff}{pct}."


def _signature(items: list[Comparison]) -> str:
    raw = "|".join(f"{c.test_key}:{c.measurement_id}:{c.report_value}" for c in sorted(items, key=lambda x: x.test_key))
    return hashlib.sha256(raw.encode()).hexdigest()


def notify_differences(db: Session, review: ReportReview, patient: User, items: list[Comparison]) -> int:
    """One in-app notification per report (to the patient and their active care team), only for differences at or
    above the display settings, and only once for the same differences. Does not commit."""
    from app.services.notification_service import notify, patient_audience

    flagged = [c for c in items if c.notify]
    if not flagged:
        return 0
    sig = _signature(flagged)
    if review.notified_signature == sig:
        return 0
    doc = db.get(Document, review.document_id)
    title_doc = (doc.title[:80] if doc else "your lab report").strip()
    lines = [describe(c, review.is_demo) for c in flagged]
    body = ("Demo data. " if review.is_demo else "") + " ".join(lines) + " " + DISCLAIMER
    audience = patient_audience(db, patient.id)
    sent = 0
    for u in audience:
        own = u.id == patient.id
        sent += notify(
            db,
            [u],
            kind=NotificationKind.REPORT_COMPARISON,
            severity=NotificationSeverity.ATTENTION,
            title=(
                f"Lab report and device differ: {title_doc}"
                if own
                else f"Lab report and device differ for {patient.full_name}"
            ),
            body=body,
            dedupe_key=f"report-compare:{review.document_id}",
            patient_id=patient.id,
            link=f"/documents/{review.document_id}/view" + ("" if own else f"?patient={patient.id}"),
            source=("document", str(review.document_id)),
            data={"tests": [c.test_key for c in flagged], "demo": review.is_demo},
            renotify=True,
        )
    review.notified_signature = sig
    return sent


def run(db: Session, review: ReportReview, patient: User) -> list[Comparison]:
    items = compare(db, review, patient)
    notify_differences(db, review, patient, items)
    return items


def on_new_readings(db: Session, patient: User, rows: list[dict[str, Any]]) -> None:
    """Readings that arrive after a report was confirmed: re-check confirmed reports of THIS patient near them."""
    comparable = {t.metric for t in TESTS.values() if t.metric is not None and t.metric in rules()}
    times = [
        r["measured_at"]
        for r in rows
        if r["metric_type"] in comparable
        and str(r["source"]) in (MeasurementSource.DEVICE, MeasurementSource.SIMULATED)
    ]
    if not times:
        return
    pad = max(_window(), timedelta(days=1))  # weight is matched by day
    reviews = db.scalars(
        select(ReportReview).where(
            ReportReview.patient_id == patient.id,
            ReportReview.status == ReviewStatus.CONFIRMED,
        )
    ).all()
    lo, hi = min(times) - pad, max(times) + pad
    for review in reviews:
        stamps = [review.collected_at] + [
            v.measured_at
            for v in db.scalars(select(ReportLabValue).where(ReportLabValue.document_id == review.document_id))
            if v.measured_at is not None
        ]
        if any(s is not None and lo <= s <= hi for s in stamps):
            try:
                with db.begin_nested():
                    run(db, review, patient)
            except Exception as exc:  # noqa: BLE001 - a comparison must never block saving readings
                log.warning(
                    "lab_review.recheck_failed", document_id=str(review.document_id), error_type=type(exc).__name__
                )


# ------------------------------------------------------------------ API operations


def get_review(db: Session, actor: User, document_id: uuid.UUID) -> dict[str, Any]:
    from app.services.access_control import can_access_patient
    from app.services.measurement_service import patient_tz

    doc, patient = _report_for(db, actor, document_id, Access.READ)
    review = db.get(ReportReview, doc.id)
    can_confirm = can_access_patient(db, actor, patient.id, Access.WRITE)
    tz = patient_tz(patient)
    if review is None:
        return {
            "document_id": doc.id,
            "available": False,
            "can_confirm": can_confirm,
            "processing": doc.status is not DocumentStatus.COMPLETED,
            "settings": settings_view(),
            "timezone": tz.key,
        }
    values = db.scalars(select(ReportLabValue).where(ReportLabValue.document_id == doc.id)).all()
    items = compare(db, review, patient)
    return {
        "document_id": doc.id,
        "available": True,
        "processing": False,
        "can_confirm": can_confirm,
        "review": review,
        "values": list(values),
        "comparisons": items,
        "settings": settings_view(),
        "timezone": tz.key,
    }


def re_extract(db: Session, actor: User, document_id: uuid.UUID, ctx: RequestContext) -> dict[str, Any]:
    """Read values again from the stored page text (e.g. for a report processed before this feature existed).
    Refused once confirmed; a person's confirmation is never overwritten."""
    from app.core.exceptions import ConflictError, PermissionDeniedError
    from app.services.activity_service import has_ai_consent

    doc, patient = _report_for(db, actor, document_id, Access.WRITE)
    if doc.status is not DocumentStatus.COMPLETED:
        raise ConflictError("The report is still being processed.")
    if not has_ai_consent(patient):
        raise PermissionDeniedError("AI analysis consent is off, so values are not read from this report.")
    review = db.get(ReportReview, doc.id)
    if review is not None and review.status is ReviewStatus.CONFIRMED:
        raise ConflictError("The values were already confirmed. Correct them instead.")
    extract_for_document(db, doc)
    audit_service.record(
        db, "lab_review.extract", ctx=ctx, actor_id=actor.id, resource_type="document", resource_id=doc.id
    )
    db.commit()
    return get_review(db, actor, document_id)


def confirm(
    db: Session,
    actor: User,
    document_id: uuid.UUID,
    collected_at: datetime | None,
    is_demo: bool,
    values: list[dict[str, Any]],
    ctx: RequestContext,
) -> dict[str, Any]:
    """Confirm or correct the values. Only people with WRITE access to the patient (the patient, or a verified
    professional with an active care relationship) can do this; caregivers and administrators cannot."""
    from app.services.measurement_service import patient_tz

    doc, patient = _report_for(db, actor, document_id, Access.WRITE)
    review = db.get(ReportReview, doc.id)
    if review is None:
        review = ReportReview(document_id=doc.id, patient_id=patient.id, status=ReviewStatus.NEEDS_REVIEW)
        db.add(review)
        db.flush()
    if collected_at is not None and collected_at.tzinfo is None:
        collected_at = collected_at.replace(tzinfo=patient_tz(patient))
    if collected_at is not None:
        collected_at = collected_at.astimezone(UTC)
    existing = {v.test_key: v for v in db.scalars(select(ReportLabValue).where(ReportLabValue.document_id == doc.id))}
    seen: set[str] = set()
    for item in values:
        key = str(item.get("test_key"))
        test = TESTS.get(key)
        if test is None:
            raise BadRequestError(f"Unknown test '{key}'.")
        if key in seen:
            raise BadRequestError(f"'{test.label}' is listed twice.")
        seen.add(key)
        value, unit = item.get("value"), item.get("unit")
        measured_at = item.get("measured_at")
        if measured_at is not None and measured_at.tzinfo is None:
            measured_at = measured_at.replace(tzinfo=patient_tz(patient))
        if measured_at is not None:
            measured_at = measured_at.astimezone(UTC)
        unit = _check_value(test, value, unit)
        row = existing.get(key)
        if row is None:
            row = ReportLabValue(document_id=doc.id, patient_id=patient.id, test_key=key)
            db.add(row)
        row.value, row.unit, row.measured_at = value, unit, measured_at  # reference ranges are never entered by hand
    needs_time = any(
        v.get("value") is not None and v.get("measured_at") is None and TESTS[str(v["test_key"])].metric is not None
        for v in values
    )
    if needs_time and collected_at is None:
        raise BadRequestError("Enter the sample collection date and time before confirming.")
    review.collected_at = collected_at
    review.is_demo = bool(is_demo)
    review.status = ReviewStatus.CONFIRMED
    review.confirmed_by_id, review.confirmed_at = actor.id, utcnow()
    db.flush()
    audit_service.record(
        db,
        "lab_review.confirm",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="document",
        resource_id=doc.id,
        details={"values": len(values), "demo": bool(is_demo)},  # counts only, never values
    )
    run(db, review, patient)
    db.commit()
    return get_review(db, actor, document_id)


def _check_value(test: ReportTest, value: Any, unit: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or value != value or value < 0:
        raise BadRequestError(f"{test.label}: enter a number.")
    if not unit:
        raise BadRequestError(f"{test.label}: choose the unit printed on the report.")
    canonical = test.units.get(str(unit).strip().lower())
    if canonical is None:
        raise BadRequestError(f"{test.label}: unit '{unit}' is not supported. Use {', '.join(test.units.values())}.")
    if test.metric is not None:
        try:
            normalize(test.metric, float(value), canonical)
        except (UnitError, PlausibilityError) as exc:
            raise BadRequestError(f"{test.label}: {exc}") from exc
    return canonical


# ------------------------------------------------------------------ deletion / export


def purge_document(db: Session, document_id: uuid.UUID) -> None:
    db.execute(delete(ReportLabValue).where(ReportLabValue.document_id == document_id))
    db.execute(delete(ReportReview).where(ReportReview.document_id == document_id))


def purge_patient(db: Session, patient_id: uuid.UUID) -> None:
    db.execute(delete(ReportLabValue).where(ReportLabValue.patient_id == patient_id))
    db.execute(delete(ReportReview).where(ReportReview.patient_id == patient_id))


def export_patient(db: Session, patient_id: uuid.UUID) -> list[dict[str, Any]]:
    out = []
    for r in db.scalars(select(ReportReview).where(ReportReview.patient_id == patient_id)):
        values = db.scalars(select(ReportLabValue).where(ReportLabValue.document_id == r.document_id)).all()
        out.append(
            {
                "document_id": str(r.document_id),
                "status": r.status.value,
                "is_demo": r.is_demo,
                "collected_at": r.collected_at.isoformat() if r.collected_at else None,
                "collected_at_read_from_report": r.collected_at_extracted.isoformat()
                if r.collected_at_extracted
                else None,
                "confirmed_at": r.confirmed_at.isoformat() if r.confirmed_at else None,
                "values": [
                    {
                        "test": v.test_key,
                        "value": v.value,
                        "unit": v.unit,
                        "value_read_from_report": v.extracted_value,
                        "unit_read_from_report": v.extracted_unit,
                        "reference_range_printed": v.reference_range,
                        "measured_at": v.measured_at.isoformat() if v.measured_at else None,
                    }
                    for v in values
                ],
            }
        )
    return out
