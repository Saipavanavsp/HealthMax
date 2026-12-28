"""Lab report review (values read from a private medical report) and the lab report vs device comparison.

Every endpoint resolves the report's patient through services/access_control.py: the patient and their active care
team may read; only people with WRITE access (the patient, or a verified professional) may confirm; administrators
get 404 like for any private document.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core.rate_limit import rate_limit
from app.monitoring.catalog import METRICS
from app.reports_compare.catalog import TESTS
from app.schemas.common import ErrorResponse
from app.schemas.lab import ComparisonRead, LabReviewConfirm, LabReviewResponse, LabValueRead, ReviewRead
from app.services import report_compare_service as svc

router = APIRouter(
    prefix="/documents",
    tags=["lab report comparison"],
    responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)


def _local(at: Any, tz: str) -> str | None:
    from zoneinfo import ZoneInfo

    return at.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%dT%H:%M") if at else None


def _value(v: Any, tz: str) -> LabValueRead:
    from app.reports_compare.descriptions import DESCRIPTIONS

    t = TESTS[v.test_key]
    d = DESCRIPTIONS.get(v.test_key)
    return LabValueRead(
        test_key=v.test_key,
        label=t.label,
        kind="compare" if t.metric is not None else "lab_only",
        extracted_value=v.extracted_value,
        extracted_unit=v.extracted_unit,
        reference_range=v.reference_range,
        source_page=v.source_page,
        note=v.note,
        value=v.value,
        unit=v.unit,
        measured_at=v.measured_at,
        measured_local=_local(v.measured_at, tz),
        accepted_units=list(dict.fromkeys(t.units.values())),
        description=d.text if d else None,
        description_source=d.url if d else None,
        description_checked_on=d.checked_on if d else None,
    )


def _comparison(c: svc.Comparison, demo: bool) -> ComparisonRead:
    return ComparisonRead(
        test_key=c.test_key,
        label=TESTS[c.test_key].label,
        unit=c.unit,
        status=c.status,  # type: ignore[arg-type]
        message=svc.NO_MATCH
        if c.status == "no_match"
        else ("Enter the time this value was measured to compare it." if c.status == "no_time" else None),
        report_value=c.report_value,
        measured_at=c.measured_at,
        device_value=c.device_value,
        device_measured_at=c.device_measured_at,
        device_source=c.device_source,
        difference=c.difference,
        percent=c.percent,
        at_or_above_setting=c.notify,
        summary=svc.describe(c, demo) if c.status == "matched" else None,
    )


def _response(data: dict[str, Any]) -> LabReviewResponse:
    review = data.get("review")
    demo = bool(review and review.is_demo)
    tz = data["timezone"]
    at = (review.collected_at or review.collected_at_extracted) if review else None
    return LabReviewResponse(
        timezone=tz,
        collected_local=_local(at, tz),
        document_id=data["document_id"],
        available=data["available"],
        processing=data["processing"],
        can_confirm=data["can_confirm"],
        review=ReviewRead.model_validate(review) if review else None,
        values=[_value(v, tz) for v in sorted(data.get("values", []), key=lambda x: list(TESTS).index(x.test_key))],
        comparisons=[_comparison(c, demo) for c in data.get("comparisons", [])],
        settings=data["settings"],
    )


@router.get("/{document_id}/lab-review", response_model=LabReviewResponse)
def get_lab_review(document_id: uuid.UUID, user: CurrentUser, db: DbSession) -> LabReviewResponse:
    """Values read from the report (waiting for confirmation, or confirmed) and, once confirmed, the comparison
    with the patient's own device readings. Nothing is compared before confirmation."""
    return _response(svc.get_review(db, user, document_id))


@router.put(
    "/{document_id}/lab-review",
    response_model=LabReviewResponse,
    dependencies=[Depends(rate_limit("lab-review:confirm", 30, 60))],
)
def confirm_lab_review(
    document_id: uuid.UUID, body: LabReviewConfirm, user: CurrentUser, db: DbSession, ctx: Ctx
) -> LabReviewResponse:
    """Confirm or correct the values and the sample collection time. Mark the report as demo to compare it only
    with simulated readings."""
    data = svc.confirm(
        db,
        user,
        document_id,
        body.collected_at,
        body.is_demo,
        [v.model_dump() for v in body.values],
        ctx,
    )
    return _response(data)


@router.post(
    "/{document_id}/lab-review/extract",
    response_model=LabReviewResponse,
    dependencies=[Depends(rate_limit("lab-review:extract", 10, 60))],
)
def extract_lab_review(document_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> LabReviewResponse:
    """Read the values again from the stored page text (not allowed once confirmed)."""
    return _response(svc.re_extract(db, user, document_id, ctx))


@router.get("/lab-review/tests")
def lab_tests(_: CurrentUser) -> list[dict[str, Any]]:
    """Tests that can be read from a report, their accepted units, and whether a device can measure them."""
    return [
        {
            "test_key": t.key,
            "label": t.label,
            "kind": "compare" if t.metric is not None else "lab_only",
            "units": list(dict.fromkeys(t.units.values())),
            "device_unit": METRICS[t.metric].unit if t.metric is not None else None,
        }
        for t in TESTS.values()
    ]
