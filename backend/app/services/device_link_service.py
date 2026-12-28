"""Linked devices: create a per-device key, list, unlink, and accept readings sent with a key.

* Only a signed-in **patient** links, lists or unlinks devices, and only their own (another patient's device is
  "not found", so its existence is not revealed). Caregivers, professionals and admins get 403.
* The key (``hmd_`` + 43 random URL-safe characters, 256 bits) is returned once. Only its SHA-256 hash is stored;
  a database leak does not reveal working keys. Lookup is by hash, then compared in constant time.
* A key can only ADD readings, only to the account that created it, through ``ingest``. It is not a login token:
  every other endpoint rejects it. The patient comes from the key, never from the request body or query.
* Unlinking sets ``revoked_at``; the next request with that key gets 401. Deleting the readings it sent is a
  separate, explicit step.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
)
from app.core.rate_limit import get_limiter
from app.core.security import utcnow
from app.models.devices import LinkedDevice
from app.models.health import Measurement
from app.models.user import Role, User
from app.schemas.health import BatchResult, MeasurementBatchCreate
from app.services import audit_service
from app.services import measurement_service as ms
from app.services.access_control import Access, get_accessible_patient
from app.services.context import RequestContext

KEY_PREFIX = "hmd_"
MAX_ACTIVE = 10
INGEST_PER_MINUTE = 60  # per device key
BAD_KEY = "This device key is not valid or the device was unlinked. Link the device again from My Devices."


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _patient(db: Session, actor: User) -> User:
    if actor.role is not Role.PATIENT:
        raise PermissionDeniedError("Only a patient can link devices, and only to their own account.")
    return get_accessible_patient(db, actor, actor.id, Access.WRITE)


def _own(db: Session, actor: User, device_id: uuid.UUID) -> LinkedDevice:
    patient = _patient(db, actor)
    dev = db.get(LinkedDevice, device_id)
    if dev is None or dev.patient_id != patient.id:
        raise NotFoundError("Device not found.")
    return dev


def _reading_count(db: Session, dev: LinkedDevice) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Measurement)
            .where(Measurement.patient_id == dev.patient_id, Measurement.device_id == dev.reading_tag)
        )
        or 0
    )


def describe(db: Session, dev: LinkedDevice) -> dict[str, Any]:
    return {
        "id": dev.id,
        "name": dev.name,
        "key_prefix": dev.key_prefix,
        "created_at": dev.created_at,
        "last_sync_at": dev.last_sync_at,
        "last_sync_count": dev.last_sync_count,
        "revoked_at": dev.revoked_at,
        "active": dev.revoked_at is None,
        "readings": _reading_count(db, dev),
    }


def list_devices(db: Session, actor: User) -> list[dict[str, Any]]:
    patient = _patient(db, actor)
    devs = db.scalars(
        select(LinkedDevice).where(LinkedDevice.patient_id == patient.id).order_by(LinkedDevice.created_at.desc())
    )
    return [describe(db, d) for d in devs]


def link(db: Session, actor: User, name: str, ctx: RequestContext) -> tuple[LinkedDevice, str]:
    patient = _patient(db, actor)
    active = db.scalar(
        select(func.count())
        .select_from(LinkedDevice)
        .where(LinkedDevice.patient_id == patient.id, LinkedDevice.revoked_at.is_(None))
    )
    if (active or 0) >= MAX_ACTIVE:
        raise ConflictError(f"You can link up to {MAX_ACTIVE} devices. Unlink one first.")
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    dev = LinkedDevice(patient_id=patient.id, name=name.strip()[:80], key_prefix=key[:10], key_hash=hash_key(key))
    db.add(dev)
    db.flush()
    audit_service.record(
        db, "device.link", ctx=ctx, actor_id=actor.id, resource_type="linked_device", resource_id=dev.id
    )
    db.commit()
    db.refresh(dev)
    return dev, key


def unlink(db: Session, actor: User, device_id: uuid.UUID, ctx: RequestContext) -> LinkedDevice:
    dev = _own(db, actor, device_id)
    if dev.revoked_at is None:
        dev.revoked_at = utcnow()
        audit_service.record(
            db, "device.unlink", ctx=ctx, actor_id=actor.id, resource_type="linked_device", resource_id=dev.id
        )
        db.commit()
        db.refresh(dev)
    return dev


def delete_readings(db: Session, actor: User, device_id: uuid.UUID, ctx: RequestContext) -> int:
    """Delete every reading this device sent. Asked for separately after unlinking (never automatic)."""
    dev = _own(db, actor, device_id)
    if dev.revoked_at is None:
        raise ConflictError("Unlink the device first, then choose whether to delete its readings.")
    result = db.execute(
        delete(Measurement).where(Measurement.patient_id == dev.patient_id, Measurement.device_id == dev.reading_tag)
    )
    count = int(getattr(result, "rowcount", 0) or 0)
    audit_service.record(
        db,
        "device.readings_delete",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="linked_device",
        resource_id=dev.id,
        details={"deleted": count},
    )
    db.commit()
    return count


# ---------------------------------------------------------------- key use


def device_for_key(db: Session, key: str | None) -> LinkedDevice:
    if not key or not key.startswith(KEY_PREFIX) or len(key) > 100:
        raise AuthenticationError(BAD_KEY)
    digest = hash_key(key)
    dev = db.scalar(select(LinkedDevice).where(LinkedDevice.key_hash == digest))
    if dev is None or not hmac.compare_digest(dev.key_hash, digest) or dev.revoked_at is not None:
        raise AuthenticationError(BAD_KEY)
    return dev


def ingest(db: Session, key: str | None, data: MeasurementBatchCreate, ctx: RequestContext) -> BatchResult:
    dev = device_for_key(db, key)
    decision = get_limiter().check(f"device-ingest:{dev.id}", INGEST_PER_MINUTE, 60)
    if not decision.allowed:
        raise RateLimitedError(
            "This device is sending too often. Wait a minute and try again.",
            headers={"Retry-After": str(decision.retry_after)},
        )
    owner = db.get(User, dev.patient_id)
    if owner is None or not owner.is_active or owner.deleted_at is not None or owner.role is not Role.PATIENT:
        raise AuthenticationError(BAD_KEY)
    result = ms.write_batch(db, owner, owner, data, dev.reading_tag, ctx, action="device.ingest", commit=False)
    dev.last_sync_at = utcnow()
    dev.last_sync_count = result.created
    db.commit()
    return result


def export_patient(db: Session, patient_id: uuid.UUID) -> list[dict[str, Any]]:
    """For the account export: devices (no key or hash)."""
    return [
        {
            "name": d.name,
            "key_prefix": d.key_prefix,
            "created_at": d.created_at.isoformat(),
            "last_sync_at": d.last_sync_at.isoformat() if d.last_sync_at else None,
            "revoked_at": d.revoked_at.isoformat() if d.revoked_at else None,
        }
        for d in db.scalars(select(LinkedDevice).where(LinkedDevice.patient_id == patient_id))
    ]
