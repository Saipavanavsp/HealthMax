from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import AdminUser, Ctx, DbSession
from app.models.user import Role
from app.schemas.admin import AuditLogRead, PlatformStats
from app.schemas.common import ErrorResponse, Page, PageParams
from app.schemas.user import AdminUserUpdate, UserRead
from app.services import admin_service

router = APIRouter(prefix="/admin", tags=["admin"], responses={403: {"model": ErrorResponse}})


@router.get("/stats", response_model=PlatformStats)
def stats(_: AdminUser, db: DbSession) -> PlatformStats:
    return admin_service.platform_stats(db)


@router.get("/users", response_model=Page[UserRead])
def list_users(
    _: AdminUser,
    db: DbSession,
    params: Annotated[PageParams, Depends()],
    role: Role | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[UserRead]:
    items, total = admin_service.list_users(db, params, role, q)
    return Page(
        items=[UserRead.model_validate(u) for u in items], total=total, page=params.page, page_size=params.page_size
    )


@router.patch(
    "/users/{user_id}",
    response_model=UserRead,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def update_user(user_id: uuid.UUID, data: AdminUserUpdate, admin: AdminUser, db: DbSession, ctx: Ctx) -> UserRead:
    return UserRead.model_validate(admin_service.update_user(db, admin, user_id, data, ctx))


@router.get("/audit-logs", response_model=Page[AuditLogRead])
def audit_logs(
    _: AdminUser,
    db: DbSession,
    params: Annotated[PageParams, Depends()],
    action: Annotated[str | None, Query(max_length=64, pattern=r"^[a-z_.]*$")] = None,
    actor_id: uuid.UUID | None = None,
) -> Page[AuditLogRead]:
    items, total = admin_service.list_audit_logs(db, params, action, actor_id)
    return Page(
        items=[AuditLogRead.model_validate(a) for a in items], total=total, page=params.page, page_size=params.page_size
    )
