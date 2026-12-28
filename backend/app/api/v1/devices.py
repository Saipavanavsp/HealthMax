"""My Devices: import a device file (CSV or Apple Health export).

The request body is the raw file (``Content-Type: application/octet-stream``) and the file name is a query
parameter. The body is streamed to a temporary file with a size cap - it is never held in memory as a whole - and
that file is deleted when the request ends, whatever happens. Only a signed-in patient may upload, to their own
account; the role is checked before the upload is read.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from starlette.concurrency import run_in_threadpool

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.schemas.common import ErrorResponse
from app.schemas.devices import (
    DeletedReadings,
    DeviceIngest,
    ImportPreview,
    ImportResult,
    LinkDeviceRequest,
    LinkedDeviceCreated,
    LinkedDeviceRead,
)
from app.schemas.health import BatchResult, MeasurementBatchCreate
from app.services import device_import_service as svc
from app.services import device_link_service as links

router = APIRouter(
    prefix="/devices",
    tags=["my devices"],
    responses={
        400: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
)

FileName = Annotated[str, Query(min_length=1, max_length=255, description="Original file name (.csv, .zip or .xml)")]
_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}
TEMP_DIR: str | None = None  # tests point this at a temporary folder to check the upload is deleted


async def _receive(request: Request, filename: str) -> Path:
    limit = get_settings().device_import_max_mb * svc.MB
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise svc.FileTooLargeError(f"The file is larger than {limit // svc.MB} MB.")
    svc.detect_kind(filename, b"PK\x03\x04" if filename.lower().endswith(".zip") else b"<")  # extension only
    fd, name = tempfile.mkstemp(prefix="hm-device-import-", suffix=".upload", dir=TEMP_DIR)
    path = Path(name)
    size = 0
    try:
        with os.fdopen(fd, "wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise svc.FileTooLargeError(f"The file is larger than {limit // svc.MB} MB.")
                fh.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


@router.post(
    "/import/preview",
    response_model=ImportPreview,
    openapi_extra=_BODY,
    dependencies=[Depends(rate_limit("devices:preview", 20, 60))],
)
async def preview_import(request: Request, filename: FileName, user: CurrentUser, db: DbSession) -> ImportPreview:
    """Read the file and show what would be imported. Nothing is saved."""
    await run_in_threadpool(svc.owner, db, user)
    path = await _receive(request, filename)
    try:
        return ImportPreview(**await run_in_threadpool(svc.preview, db, user, path, filename))
    finally:
        path.unlink(missing_ok=True)


@router.post(
    "/import",
    response_model=ImportResult,
    status_code=201,
    openapi_extra=_BODY,
    dependencies=[Depends(rate_limit("devices:import", 10, 60))],
)
async def run_import(request: Request, filename: FileName, user: CurrentUser, db: DbSession, ctx: Ctx) -> ImportResult:
    """Import the file into the signed-in patient's own account. Readings already saved are skipped."""
    await run_in_threadpool(svc.owner, db, user)
    path = await _receive(request, filename)
    try:
        return ImportResult(**await run_in_threadpool(svc.run, db, user, path, filename, ctx))
    finally:
        path.unlink(missing_ok=True)


# ---------------------------------------------------------------- linked devices (per-device keys)


@router.get("/linked", response_model=list[LinkedDeviceRead])
def list_linked(user: CurrentUser, db: DbSession) -> list[LinkedDeviceRead]:
    """Your linked devices: name, last sync and whether the key still works."""
    return [LinkedDeviceRead(**d) for d in links.list_devices(db, user)]


@router.post(
    "/linked",
    response_model=LinkedDeviceCreated,
    status_code=201,
    dependencies=[Depends(rate_limit("devices:link", 10, 60))],
)
def link_device(body: LinkDeviceRequest, user: CurrentUser, db: DbSession, ctx: Ctx) -> LinkedDeviceCreated:
    """Create a key for one device. The key is in this response only; it can only add readings to your account."""
    dev, key = links.link(db, user, body.name, ctx)
    return LinkedDeviceCreated(device=LinkedDeviceRead(**links.describe(db, dev)), key=key)


@router.post("/linked/{device_id}/unlink", response_model=LinkedDeviceRead)
def unlink_device(device_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> LinkedDeviceRead:
    """Stop the key at once. The readings it sent are kept unless you delete them separately."""
    return LinkedDeviceRead(**links.describe(db, links.unlink(db, user, device_id, ctx)))


@router.delete("/linked/{device_id}/readings", response_model=DeletedReadings)
def delete_device_readings(device_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> DeletedReadings:
    """Delete every reading an unlinked device sent."""
    return DeletedReadings(deleted=links.delete_readings(db, user, device_id, ctx))


@router.post(
    "/ingest",
    response_model=BatchResult,
    status_code=201,
    responses={401: {"model": ErrorResponse}},
    dependencies=[Depends(rate_limit("devices:ingest", 120, 60))],
)
def ingest(
    body: DeviceIngest,
    db: DbSession,
    ctx: Ctx,
    x_device_key: Annotated[str | None, Header(description="The device key from My Devices")] = None,
) -> BatchResult:
    """Add readings with a device key (no sign-in). The account is the one that created the key. Readings already
    saved (same metric, time and source) are skipped, so a device can safely retry."""
    data = MeasurementBatchCreate(device_id="linked", source=body.source, measurements=body.measurements)
    return links.ingest(db, x_device_key, data, ctx)
