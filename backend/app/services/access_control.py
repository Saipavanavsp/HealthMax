"""Central authorization policy for patient-scoped data.

Every service that reads or writes patient data (measurements, documents,
alerts, reports, ...) must go through :func:`assert_can_access_patient` so the
rules live in one place:

* a patient can access their own data;
* a caregiver / healthcare professional can access a patient's data only while
  the patient has granted them an *active* care relationship;
* administrators cannot access patients' health data (they manage accounts and the
  shared library; support access to health data would need a separate, audited break-glass process).
"""

from __future__ import annotations

import enum
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.user import CareRelationship, RelationshipStatus, Role, User, VerificationStatus


class Access(enum.StrEnum):
    READ = "read"
    WRITE = "write"


def has_active_relationship(db: Session, patient_id: uuid.UUID, member_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(CareRelationship.id).where(
                CareRelationship.patient_id == patient_id,
                CareRelationship.member_id == member_id,
                CareRelationship.status == RelationshipStatus.ACTIVE,
            )
        )
        is not None
    )


def professional_is_verified(actor: User) -> bool:
    prof = actor.professional_profile
    return prof is not None and prof.verification_status is VerificationStatus.VERIFIED


def can_access_patient(db: Session, actor: User, patient_id: uuid.UUID, access: Access = Access.READ) -> bool:
    if actor.id == patient_id:
        return actor.role is Role.PATIENT
    if actor.role is Role.ADMIN:
        # Administrators manage accounts, not health data (Phase 7: previously they could read any patient's
        # measurements; documents, answers, agents and notifications already excluded them).
        return False
    if actor.role in (Role.CAREGIVER, Role.PROFESSIONAL):
        # Members may read; write access (e.g. annotating data) is limited to professionals - and, where
        # REQUIRE_VERIFIED_PROFESSIONALS is on (mandatory in staging/production), to verified professionals.
        if access is Access.WRITE:
            if actor.role is not Role.PROFESSIONAL:
                return False
            if get_settings().require_verified_professionals and not professional_is_verified(actor):
                return False
        return has_active_relationship(db, patient_id, actor.id)
    return False


def get_accessible_patient(db: Session, actor: User, patient_id: uuid.UUID, access: Access = Access.READ) -> User:
    """Return the patient or raise. Unauthorized and missing patients look identical (404)
    to members so patient existence is not leaked; patients get 403 for others' IDs."""
    patient = db.get(User, patient_id)
    if patient is None or patient.role is not Role.PATIENT or patient.deleted_at is not None:
        raise NotFoundError("Patient not found.")
    if not can_access_patient(db, actor, patient_id, access):
        if actor.role in (Role.CAREGIVER, Role.PROFESSIONAL):
            raise NotFoundError("Patient not found.")
        raise PermissionDeniedError()
    return patient


def accessible_patient_ids(db: Session, actor: User) -> list[uuid.UUID]:
    if actor.role is Role.PATIENT:
        return [actor.id]
    if actor.role in (Role.CAREGIVER, Role.PROFESSIONAL):
        return list(
            db.scalars(
                select(CareRelationship.patient_id).where(
                    CareRelationship.member_id == actor.id,
                    CareRelationship.status == RelationshipStatus.ACTIVE,
                )
            )
        )
    return []
