from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.core.security import utcnow
from app.models.audit import AuditLog
from app.models.auth import RefreshToken
from app.models.user import ProfessionalProfile, Role, User, VerificationStatus
from app.schemas.admin import PlatformStats
from app.schemas.common import PageParams
from app.schemas.user import AdminUserUpdate
from app.services import audit_service, auth_service
from app.services.context import RequestContext


def list_users(db: Session, params: PageParams, role: Role | None, q: str | None) -> tuple[list[User], int]:
    stmt = select(User).where(User.deleted_at.is_(None))
    if role is not None:
        stmt = stmt.where(User.role == role)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.full_name).like(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(User.created_at.desc()).offset(params.offset).limit(params.page_size)).all()
    return list(items), total


def update_user(db: Session, admin: User, user_id: uuid.UUID, data: AdminUserUpdate, ctx: RequestContext) -> User:
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise NotFoundError("User not found.")
    details: dict[str, object] = {}
    if data.is_active is not None and data.is_active != user.is_active:
        if user.id == admin.id and not data.is_active:
            raise ConflictError("Administrators cannot deactivate their own account.")
        user.is_active = data.is_active
        details["is_active"] = data.is_active
        if not data.is_active:
            auth_service.revoke_all_user_sessions(db, user.id, "deactivated_by_admin")
    if data.verification_status is not None:
        prof = user.professional_profile
        if user.role is not Role.PROFESSIONAL or prof is None:
            raise ConflictError("Verification status applies only to healthcare professionals.")
        prof.verification_status = data.verification_status
        verified = data.verification_status is VerificationStatus.VERIFIED
        prof.verified_at = utcnow() if verified else None
        prof.verified_by_id = admin.id if verified else None
        details["verification_status"] = data.verification_status.value
    audit_service.record(
        db, "admin.user_update", ctx=ctx, actor_id=admin.id, resource_type="user", resource_id=user.id, details=details
    )
    db.commit()
    db.refresh(user)
    return user


def list_audit_logs(
    db: Session, params: PageParams, action: str | None, actor_id: uuid.UUID | None
) -> tuple[list[AuditLog], int]:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(AuditLog.created_at.desc()).offset(params.offset).limit(params.page_size)).all()
    return list(items), total


def platform_stats(db: Session) -> PlatformStats:
    now = utcnow()
    rows = db.execute(select(User.role, func.count()).where(User.deleted_at.is_(None)).group_by(User.role)).all()
    by_role: dict[Role, int] = {role: count for role, count in rows}
    return PlatformStats(
        users_by_role={r.value: int(by_role.get(r, 0)) for r in Role},
        active_users=db.scalar(
            select(func.count()).select_from(User).where(User.is_active.is_(True), User.deleted_at.is_(None))
        )
        or 0,
        active_sessions=db.scalar(
            select(func.count())
            .select_from(RefreshToken)
            .where(RefreshToken.revoked_at.is_(None), RefreshToken.used_at.is_(None), RefreshToken.expires_at > now)
        )
        or 0,
        pending_professional_verifications=db.scalar(
            select(func.count())
            .select_from(ProfessionalProfile)
            .where(ProfessionalProfile.verification_status == VerificationStatus.PENDING)
        )
        or 0,
        audit_events_last_24h=db.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.created_at >= now - timedelta(hours=24))
        )
        or 0,
    )
