"""In-app notifications and the caregiver / professional centre."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import Ctx, CurrentUser, DbSession
from app.schemas.care import CareOverview
from app.schemas.common import ErrorResponse, PageParams
from app.schemas.notifications import (
    NotificationPage,
    NotificationPreferences,
    NotificationPreferencesUpdate,
    NotificationRead,
    UnreadCount,
)
from app.services import care_service, notification_service

_errors: dict[int | str, dict[str, Any]] = {404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}
router = APIRouter(prefix="/notifications", tags=["notifications"], responses=_errors)
care = APIRouter(prefix="/care", tags=["care"], responses=_errors)


@router.get("", response_model=NotificationPage)
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    params: Annotated[PageParams, Depends()],
    unread_only: bool = False,
    patient_id: Annotated[uuid.UUID | None, Query()] = None,
) -> NotificationPage:
    """Your notifications, newest first. Notifications about a patient you no longer have access to are hidden."""
    items, total, unread = notification_service.list_for(db, user, params, unread_only, patient_id)
    return NotificationPage(
        items=[NotificationRead.model_validate(n) for n in items],
        total=total,
        unread=unread,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/unread-count", response_model=UnreadCount)
def unread(user: CurrentUser, db: DbSession) -> UnreadCount:
    return UnreadCount(unread=notification_service.unread_count(db, user))


@router.post("/{notification_id}/read", response_model=NotificationRead)
def mark_read(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> NotificationRead:
    return NotificationRead.model_validate(notification_service.mark_read(db, user, notification_id, True))


@router.post("/{notification_id}/unread", response_model=NotificationRead)
def mark_unread(notification_id: uuid.UUID, user: CurrentUser, db: DbSession) -> NotificationRead:
    return NotificationRead.model_validate(notification_service.mark_read(db, user, notification_id, False))


@router.post("/read-all", response_model=UnreadCount)
def mark_all(user: CurrentUser, db: DbSession) -> UnreadCount:
    notification_service.mark_all_read(db, user)
    return UnreadCount(unread=0)


@router.get("/preferences", response_model=NotificationPreferences)
def get_preferences(user: CurrentUser, db: DbSession) -> NotificationPreferences:
    p = notification_service.preferences(db, user.id)
    return NotificationPreferences(disabled_kinds=p.disabled_kinds, live_updates=p.live_updates)  # type: ignore[arg-type]


@router.put("/preferences", response_model=NotificationPreferences)
def put_preferences(data: NotificationPreferencesUpdate, user: CurrentUser, db: DbSession) -> NotificationPreferences:
    p = notification_service.set_preferences(db, user, [k.value for k in data.disabled_kinds], data.live_updates)
    return NotificationPreferences(disabled_kinds=p.disabled_kinds, live_updates=p.live_updates)  # type: ignore[arg-type]


@care.get("/overview", response_model=CareOverview)
def care_overview(user: CurrentUser, db: DbSession, ctx: Ctx) -> CareOverview:
    """One row per patient who shares data with you, with what may need attention. Patients see themselves."""
    return care_service.overview(db, user, ctx)
