from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.deps import Ctx, CurrentUser, DbSession
from app.core.config import get_settings
from app.models.user import User
from app.schemas.common import ErrorResponse, Message
from app.schemas.user import (
    AccountDeleteRequest,
    CareRelationshipRead,
    CareTeamInvite,
    PasswordChange,
    UserBrief,
    UserRead,
    UserUpdate,
)
from app.services import access_control, audit_service, user_service

router = APIRouter(tags=["users"])


@router.get("/users/me", response_model=UserRead)
def read_me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)


@router.patch("/users/me", response_model=UserRead, responses={403: {"model": ErrorResponse}})
def update_me(data: UserUpdate, user: CurrentUser, db: DbSession, ctx: Ctx) -> UserRead:
    return UserRead.model_validate(user_service.update_me(db, user, data, ctx))


@router.post("/users/me/password", response_model=Message, responses={400: {"model": ErrorResponse}})
def change_password(data: PasswordChange, request: Request, user: CurrentUser, db: DbSession, ctx: Ctx) -> Message:
    """Change password. All *other* sessions are signed out."""
    user_service.change_password(db, user, data.current_password, data.new_password, request.state.session_id, ctx)
    return Message(message="Password updated. Other sessions were signed out.")


@router.get("/users/me/export", response_class=JSONResponse)
def export_my_data(user: CurrentUser, db: DbSession, ctx: Ctx) -> JSONResponse:
    """Download a JSON export of all personal data held for the current user."""
    data = user_service.export_user_data(db, user, ctx)
    return JSONResponse(
        data,
        headers={
            "Content-Disposition": 'attachment; filename="healthmax-export.json"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/users/me", response_model=Message, responses={400: {"model": ErrorResponse}})
def delete_me(data: AccountDeleteRequest, response: Response, user: CurrentUser, db: DbSession, ctx: Ctx) -> Message:
    """Permanently erase personal data and disable the account. Requires password confirmation."""
    user_service.delete_account(db, user, data.password, ctx)
    s = get_settings()
    response.delete_cookie(s.refresh_cookie_name, path=f"{s.api_v1_prefix}/auth")
    return Message(message="Your account and personal data have been deleted.")


# ------------------------------------------------------------------ care team


@router.get("/users/me/care-team", response_model=list[CareRelationshipRead])
def list_care_team(user: CurrentUser, db: DbSession) -> list[CareRelationshipRead]:
    """Patients see who can access their data; caregivers/professionals see the patients they support."""
    return [CareRelationshipRead.model_validate(r) for r in user_service.list_care_team(db, user)]


@router.post(
    "/users/me/care-team",
    response_model=CareRelationshipRead,
    status_code=status.HTTP_201_CREATED,
    responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def add_care_team_member(data: CareTeamInvite, user: CurrentUser, db: DbSession, ctx: Ctx) -> CareRelationshipRead:
    """Patient grants a caregiver or healthcare professional access to their data."""
    return CareRelationshipRead.model_validate(user_service.add_care_team_member(db, user, data, ctx))


@router.delete(
    "/users/me/care-team/{relationship_id}", response_model=Message, responses={404: {"model": ErrorResponse}}
)
def revoke_care_relationship(relationship_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> Message:
    user_service.revoke_care_relationship(db, user, relationship_id, ctx)
    return Message(message="Access revoked.")


@router.get("/patients", response_model=list[UserBrief])
def list_accessible_patients(user: CurrentUser, db: DbSession) -> list[UserBrief]:
    """Patients whose data the current user may view: themselves (patients) or patients who granted access."""
    ids = access_control.accessible_patient_ids(db, user)
    if not ids:
        return []
    patients = db.scalars(select(User).where(User.id.in_(ids), User.deleted_at.is_(None)).order_by(User.full_name))
    return [UserBrief.model_validate(p) for p in patients]


@router.get(
    "/patients/{patient_id}",
    response_model=UserBrief,
    responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def get_patient(patient_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> UserBrief:
    """Basic patient record, subject to the care-relationship access policy."""
    patient = access_control.get_accessible_patient(db, user, patient_id)
    if user.id != patient.id:
        audit_service.record(
            db, "patient.view", ctx=ctx, actor_id=user.id, resource_type="patient", resource_id=patient.id
        )
        db.commit()
    return UserBrief.model_validate(patient)
