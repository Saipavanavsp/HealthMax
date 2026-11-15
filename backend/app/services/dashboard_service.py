from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models.audit import AuditLog
from app.models.user import Role, User
from app.schemas.dashboard import DashboardSummary, SecurityEvent
from app.schemas.user import CareRelationshipRead, UserRead
from app.services import auth_service, user_service

_PATIENT_FIELDS = ("date_of_birth", "sex_at_birth", "height_cm")
_PRO_FIELDS = ("specialty", "organization", "license_number")


def _profile_completion(user: User) -> tuple[int, list[str]]:
    if user.role is Role.PATIENT and user.patient_profile is not None:
        missing = [f for f in _PATIENT_FIELDS if getattr(user.patient_profile, f) in (None, "")]
        return round(100 * (len(_PATIENT_FIELDS) - len(missing)) / len(_PATIENT_FIELDS)), missing
    if user.role is Role.PROFESSIONAL and user.professional_profile is not None:
        missing = [f for f in _PRO_FIELDS if getattr(user.professional_profile, f) in (None, "")]
        return round(100 * (len(_PRO_FIELDS) - len(missing)) / len(_PRO_FIELDS)), missing
    return 100, []


def summary(db: Session, user: User) -> DashboardSummary:
    completion, missing = _profile_completion(user)
    events = db.scalars(
        select(AuditLog)
        .where(AuditLog.actor_id == user.id, AuditLog.action.like("auth.%"))
        .order_by(AuditLog.created_at.desc())
        .limit(5)
    ).all()
    return DashboardSummary(
        user=UserRead.model_validate(user),
        profile_completion=completion,
        missing_profile_fields=missing,
        active_sessions=len(auth_service.list_active_sessions(db, user.id)),
        care_team=[CareRelationshipRead.model_validate(r) for r in user_service.list_care_team(db, user)],
        recent_security_events=[
            SecurityEvent(action=e.action, status=e.status, created_at=e.created_at, ip_address=e.ip_address)
            for e in events
        ],
        generated_at=utcnow(),
    )
