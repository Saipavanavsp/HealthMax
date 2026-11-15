"""Health monitoring endpoints.

``patient_id`` is optional for patients (defaults to themselves) and required
for caregivers, professionals and administrators. Access is decided by the
central care-relationship policy.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import PlainTextResponse

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core.rate_limit import rate_limit
from app.models.health import MeasurementSource
from app.monitoring.catalog import MetricType
from app.monitoring.csv_import import TEMPLATE
from app.schemas.common import ErrorResponse, Message, Page, PageParams
from app.schemas.health import (
    BatchResult,
    ImportRead,
    MeasurementBatchCreate,
    MeasurementCreate,
    MeasurementRead,
    MetricInfo,
    OverviewResponse,
    SimulateRequest,
    SimulateResult,
    ThresholdRead,
    ThresholdUpdate,
    TrendResponse,
)
from app.services import measurement_service as svc
from app.services.measurement_service import BadRequestError

router = APIRouter(
    prefix="/health",
    tags=["health monitoring"],
    responses={
        400: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
)

PatientParam = Annotated[
    uuid.UUID | None, Query(description="Patient to act on. Optional for patients (defaults to self).")
]
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@router.get("/metrics", response_model=list[MetricInfo])
def metrics(_: CurrentUser) -> list[MetricInfo]:
    """Supported metrics with canonical units, accepted input units and default display thresholds."""
    return svc.catalog()


@router.get("/measurements", response_model=Page[MeasurementRead])
def list_measurements(
    user: CurrentUser,
    db: DbSession,
    ctx: Ctx,
    params: Annotated[PageParams, Depends()],
    patient_id: PatientParam = None,
    metric_type: MetricType | None = None,
    source: MeasurementSource | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> Page[MeasurementRead]:
    """Readings, newest first. Every item carries its ``source`` and a human-readable ``source_label``."""
    items, total = svc.list_measurements(db, user, patient_id, params, metric_type, source, start, end, ctx)
    return Page(
        items=[MeasurementRead.model_validate(i) for i in items],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.post(
    "/measurements",
    response_model=MeasurementRead,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
def create_measurement(
    data: MeasurementCreate, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> MeasurementRead:
    """Record one reading. Values are converted to the canonical unit and checked for plausibility."""
    return MeasurementRead.model_validate(svc.create_measurement(db, user, patient_id, data, ctx))


@router.post("/measurements/batch", response_model=BatchResult, status_code=status.HTTP_201_CREATED)
def create_batch(
    data: MeasurementBatchCreate, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> BatchResult:
    """Device / wearable ingestion (up to 1000 readings). Use ``source=simulated_device`` for simulated IoT feeds;
    those readings are stored and labelled as simulated. Duplicates are skipped, invalid items reported by index."""
    return svc.create_batch(db, user, patient_id, data, ctx)


@router.delete("/measurements/{measurement_id}", response_model=Message)
def delete_measurement(measurement_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> Message:
    svc.delete_measurement(db, user, measurement_id, ctx)
    return Message(message="Reading deleted.")


@router.get("/measurements/import/template", response_class=PlainTextResponse)
def import_template(_: CurrentUser) -> PlainTextResponse:
    """Example CSV with the expected columns."""
    return PlainTextResponse(
        TEMPLATE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="healthmax-measurements-template.csv"'},
    )


@router.post(
    "/measurements/import",
    response_model=ImportRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("health:import", 20, 60))],
)
async def import_csv(
    user: CurrentUser,
    db: DbSession,
    ctx: Ctx,
    file: Annotated[UploadFile, File(description="CSV file, UTF-8, max 5 MB")],
    source: Annotated[
        Literal["device", "manual"], Form(description="Device export or hand-recorded values")
    ] = "device",
    patient_id: PatientParam = None,
) -> ImportRead:
    """Import a CSV. Valid rows are imported, invalid rows are reported with row numbers, duplicates skipped."""
    name = file.filename or "upload.csv"
    if not name.lower().endswith(".csv"):
        raise BadRequestError("Upload a .csv file.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise BadRequestError("The file is larger than 5 MB. Split it into smaller files.")
    record = svc.import_csv(db, user, patient_id, name, content, MeasurementSource(source), ctx)
    return ImportRead.model_validate(record)


@router.get("/imports", response_model=list[ImportRead])
def list_imports(user: CurrentUser, db: DbSession, patient_id: PatientParam = None) -> list[ImportRead]:
    return [ImportRead.model_validate(i) for i in svc.list_imports(db, user, patient_id)]


@router.get("/trends", response_model=TrendResponse)
def trends(
    user: CurrentUser,
    db: DbSession,
    ctx: Ctx,
    metric_type: MetricType,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    patient_id: PatientParam = None,
) -> TrendResponse:
    """Daily aggregates in the patient's time zone, period summary, comparison with the previous period of the same
    length, readings outside the display thresholds, and a breakdown by data source."""
    return svc.trend(db, user, patient_id, metric_type, days, ctx)


@router.get("/overview", response_model=OverviewResponse)
def overview(user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None) -> OverviewResponse:
    """Latest reading, 7-day mean and 7-day sparkline for every metric."""
    return svc.overview(db, user, patient_id, ctx)


@router.get("/thresholds", response_model=list[ThresholdRead])
def list_thresholds(user: CurrentUser, db: DbSession, patient_id: PatientParam = None) -> list[ThresholdRead]:
    return svc.list_thresholds(db, user, patient_id)


@router.put("/thresholds", response_model=ThresholdRead)
def set_threshold(
    data: ThresholdUpdate, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> ThresholdRead:
    """Set display thresholds for one metric (patients for themselves; professionals with access)."""
    return svc.set_threshold(db, user, patient_id, data, ctx)


@router.delete("/thresholds/{metric_type}", response_model=ThresholdRead)
def reset_threshold(
    metric_type: MetricType, user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None
) -> ThresholdRead:
    """Revert a metric to the default thresholds."""
    return svc.reset_threshold(db, user, patient_id, metric_type, ctx)


@router.post(
    "/simulate",
    response_model=SimulateResult,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("health:simulate", 10, 60))],
)
def simulate(data: SimulateRequest, user: CurrentUser, db: DbSession, ctx: Ctx) -> SimulateResult:
    """Generate synthetic demonstration data for your own account (replaces earlier simulated data).
    All generated readings are stored with ``source=simulated``."""
    return svc.simulate(db, user, data.days, data.seed, ctx)


@router.delete("/simulate", response_model=Message)
def delete_simulated(user: CurrentUser, db: DbSession, ctx: Ctx) -> Message:
    n = svc.delete_simulated(db, user, ctx)
    return Message(message=f"Deleted {n} simulated readings.")
