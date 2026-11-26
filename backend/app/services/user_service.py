"""Profile management, care-team management, data export and account deletion."""

from __future__ import annotations

import secrets
import uuid
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, InvalidPasswordError, NotFoundError, PermissionDeniedError
from app.core.security import hash_password, utcnow, verify_password
from app.models.audit import AuditLog
from app.models.user import (
    CareRelationship,
    RelationshipStatus,
    RelationshipType,
    Role,
    User,
    VerificationStatus,
)
from app.schemas.user import CareTeamInvite, UserUpdate
from app.services import audit_service, auth_service, measurement_service
from app.services.context import RequestContext


def update_me(db: Session, user: User, data: UserUpdate, ctx: RequestContext) -> User:
    changed: list[str] = []
    if data.full_name is not None:
        user.full_name = data.full_name
        changed.append("full_name")

    if data.patient_profile is not None:
        if user.role is not Role.PATIENT or user.patient_profile is None:
            raise PermissionDeniedError("Only patients have a patient profile.")
        for field, value in data.patient_profile.model_dump(exclude_unset=True).items():
            if field == "timezone" and value is None:
                continue
            setattr(user.patient_profile, field, value)
            changed.append(f"patient_profile.{field}")

    if data.professional_profile is not None:
        if user.role is not Role.PROFESSIONAL or user.professional_profile is None:
            raise PermissionDeniedError("Only healthcare professionals have a professional profile.")
        prof = user.professional_profile
        updates = data.professional_profile.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(prof, field, value or None)
            changed.append(f"professional_profile.{field}")
        # Any change to credentials invalidates a previous verification.
        if updates and prof.license_number:
            prof.verification_status = VerificationStatus.PENDING
            prof.verified_at = None
            prof.verified_by_id = None
        elif updates and not prof.license_number:
            prof.verification_status = VerificationStatus.UNVERIFIED

    # Field names only - never values (may be health information).
    audit_service.record(
        db,
        "user.update",
        ctx=ctx,
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        details={"fields": changed},
    )
    db.commit()
    db.refresh(user)
    return user


def change_password(
    db: Session, user: User, current: str, new: str, current_session: uuid.UUID | None, ctx: RequestContext
) -> None:
    if not verify_password(current, user.hashed_password):
        audit_service.record(db, "user.password_change", ctx=ctx, actor_id=user.id, status="failure")
        db.commit()
        raise InvalidPasswordError("Current password is incorrect.")
    if verify_password(new, user.hashed_password):
        raise ConflictError("New password must be different from the current password.")
    user.hashed_password = hash_password(new)
    user.password_changed_at = utcnow()
    auth_service.revoke_all_user_sessions(db, user.id, "password_change", except_family=current_session)
    audit_service.record(db, "user.password_change", ctx=ctx, actor_id=user.id)
    db.commit()


# ---------------------------------------------------------------- care team


def list_care_team(db: Session, user: User) -> list[CareRelationship]:
    return list(
        db.scalars(
            select(CareRelationship)
            .where(or_(CareRelationship.patient_id == user.id, CareRelationship.member_id == user.id))
            .order_by(CareRelationship.created_at.desc())
        ).unique()
    )


def add_care_team_member(db: Session, patient: User, data: CareTeamInvite, ctx: RequestContext) -> CareRelationship:
    if patient.role is not Role.PATIENT:
        raise PermissionDeniedError("Only patients can grant access to their data.")
    member = auth_service.get_user_by_email(db, data.email)
    expected_role = Role.CAREGIVER if data.relationship_type is RelationshipType.CAREGIVER else Role.PROFESSIONAL
    # Same message for "no such user" and "wrong role" to avoid account enumeration.
    if member is None or member.role is not expected_role or not member.is_active or member.deleted_at:
        raise NotFoundError(f"No active {data.relationship_type.value.replace('_', ' ')} account with that email.")

    existing = db.scalar(
        select(CareRelationship).where(
            CareRelationship.patient_id == patient.id, CareRelationship.member_id == member.id
        )
    )
    if existing is not None:
        if existing.status is RelationshipStatus.ACTIVE:
            raise ConflictError("This person already has access.")
        existing.status = RelationshipStatus.ACTIVE
        existing.relationship_type = data.relationship_type
        existing.revoked_at = None
        existing.created_at = utcnow()
        rel = existing
    else:
        rel = CareRelationship(patient_id=patient.id, member_id=member.id, relationship_type=data.relationship_type)
        db.add(rel)
    db.flush()
    audit_service.record(
        db,
        "care_team.grant",
        ctx=ctx,
        actor_id=patient.id,
        resource_type="care_relationship",
        resource_id=rel.id,
        details={"relationship_type": data.relationship_type.value},
    )
    _care_team_changed(db, rel)
    db.commit()
    db.refresh(rel)
    return rel


def _care_team_changed(db: Session, rel: CareRelationship) -> None:
    """Both people's open live streams refresh which patients they may follow (access changes apply at once)."""
    from app.realtime.broker import queue_event

    queue_event(
        db,
        {
            "type": "care_team",
            "users": [rel.patient_id, rel.member_id],
            "status": rel.status.value,
            # Server-side routing data for the broker (applied before later events are filtered); not sent to clients.
            "access": {
                "member": str(rel.member_id),
                "patient": str(rel.patient_id),
                "granted": rel.status is RelationshipStatus.ACTIVE,
            },
        },
    )


def revoke_care_relationship(db: Session, user: User, relationship_id: uuid.UUID, ctx: RequestContext) -> None:
    rel = db.get(CareRelationship, relationship_id)
    if rel is None or user.id not in (rel.patient_id, rel.member_id):
        raise NotFoundError("Care relationship not found.")
    if rel.status is RelationshipStatus.REVOKED:
        return
    rel.status = RelationshipStatus.REVOKED
    rel.revoked_at = utcnow()
    audit_service.record(
        db, "care_team.revoke", ctx=ctx, actor_id=user.id, resource_type="care_relationship", resource_id=rel.id
    )
    _care_team_changed(db, rel)
    db.commit()


# ---------------------------------------------------------------- privacy


def export_user_data(db: Session, user: User, ctx: RequestContext) -> dict[str, Any]:
    """Machine-readable export of everything stored about the user (extended by later modules)."""
    from app.schemas.user import CareRelationshipRead, UserRead

    sessions = auth_service.list_active_sessions(db, user.id)
    audit = db.scalars(select(AuditLog).where(AuditLog.actor_id == user.id).order_by(AuditLog.created_at)).all()
    health = measurement_service.export_patient_data(db, user.id) if user.role is Role.PATIENT else {}
    audit_service.record(db, "user.export", ctx=ctx, actor_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()
    return {
        **health,
        "export_generated_at": utcnow().isoformat(),
        "user": UserRead.model_validate(user).model_dump(mode="json"),
        "care_relationships": [
            CareRelationshipRead.model_validate(r).model_dump(mode="json") for r in list_care_team(db, user)
        ],
        "active_sessions": [
            {"started_at": s.session_started_at.isoformat(), "ip_address": s.ip_address, "user_agent": s.user_agent}
            for s in sessions
        ],
        "audit_events": [
            {"action": a.action, "status": a.status, "created_at": a.created_at.isoformat(), "ip_address": a.ip_address}
            for a in audit
        ],
    }


def delete_account(db: Session, user: User, password: str, ctx: RequestContext) -> None:
    """Erase personal data and disable the account.

    The user row is kept (anonymised) so audit-log foreign keys stay intact;
    profiles and care relationships are deleted outright.
    """
    if not verify_password(password, user.hashed_password):
        raise InvalidPasswordError("Password is incorrect.")
    if user.role is Role.ADMIN:
        remaining = db.scalar(
            select(User.id)
            .where(User.role == Role.ADMIN, User.id != user.id, User.is_active.is_(True), User.deleted_at.is_(None))
            .limit(1)
        )
        if remaining is None:
            raise ConflictError("Cannot delete the last active administrator.")

    for rel in db.scalars(
        select(CareRelationship).where(
            or_(CareRelationship.patient_id == user.id, CareRelationship.member_id == user.id)
        )
    ).unique():
        db.delete(rel)
    measurement_service.purge_patient_data(db, user.id)
    from app.services import notification_service

    notification_service.purge_user(db, user.id)
    from app.models.auth import AccountToken

    # Outstanding links (and a pending new address for an e-mail change) go with the personal data.
    db.execute(delete(AccountToken).where(AccountToken.user_id == user.id))
    user.patient_profile = None
    user.professional_profile = None
    user.email = f"deleted-{user.id.hex}@deleted.invalid"
    user.full_name = "Deleted user"
    user.hashed_password = hash_password(secrets.token_urlsafe(32))
    user.is_active = False
    user.deleted_at = utcnow()
    auth_service.revoke_all_user_sessions(db, user.id, "account_deleted")
    audit_service.record(db, "user.delete", ctx=ctx, actor_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()
