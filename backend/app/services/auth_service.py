"""Registration, login, refresh-token rotation (with reuse detection) and sessions."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    AccountLockedError,
    AuthenticationError,
    ConflictError,
    EmailNotVerifiedError,
    NotFoundError,
    PermissionDeniedError,
)
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    utcnow,
    verify_password,
)
from app.models.auth import RefreshToken
from app.models.user import (
    PatientProfile,
    ProfessionalProfile,
    Role,
    User,
    VerificationStatus,
)
from app.schemas.auth import RegisterRequest
from app.services import audit_service
from app.services.context import RequestContext

log = get_logger(__name__)

INVALID_CREDENTIALS = "Invalid email or password."


@dataclass(slots=True)
class IssuedTokens:
    user: User
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_in: int
    session_id: uuid.UUID


def normalize_email(email: str) -> str:
    return email.strip().lower()


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def register_user(db: Session, data: RegisterRequest, ctx: RequestContext) -> User:
    settings = get_settings()
    role = Role(data.role)
    if role is Role.PROFESSIONAL and not settings.allow_professional_self_registration:
        raise PermissionDeniedError("Healthcare professional accounts are created by an administrator.")
    if get_user_by_email(db, data.email) is not None:
        raise ConflictError("An account with this email already exists.")

    user = User(
        email=normalize_email(data.email),
        hashed_password=hash_password(data.password),
        full_name=data.full_name,
        role=role,
        password_changed_at=utcnow(),
    )
    if role is Role.PATIENT:
        user.patient_profile = PatientProfile()
    elif role is Role.PROFESSIONAL:
        user.professional_profile = ProfessionalProfile(verification_status=VerificationStatus.UNVERIFIED)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # a concurrent registration (another request or replica) won the unique e-mail
        db.rollback()
        raise ConflictError("An account with this email already exists.") from None
    audit_service.record(
        db,
        "auth.register",
        ctx=ctx,
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        details={"role": role.value},
    )
    db.commit()
    log.info("auth.registered", user_id=str(user.id), role=role.value)
    return user


def create_admin(db: Session, *, email: str, password: str, full_name: str) -> User:
    if get_user_by_email(db, email) is not None:
        raise ConflictError("An account with this email already exists.")
    user = User(
        email=normalize_email(email),
        hashed_password=hash_password(password),
        full_name=full_name,
        role=Role.ADMIN,
        password_changed_at=utcnow(),
        # Created by an operator on the server (CLI), not self-registered: the operator vouches for the address.
        email_verified_at=utcnow(),
    )
    db.add(user)
    db.flush()
    audit_service.record(db, "admin.create", actor_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()
    return user


def _issue_refresh_token(
    db: Session,
    user: User,
    ctx: RequestContext,
    *,
    family_id: uuid.UUID | None = None,
    session_started_at: datetime | None = None,
) -> tuple[str, RefreshToken]:
    settings = get_settings()
    now = utcnow()
    started = session_started_at or now
    expires = min(
        now + timedelta(days=settings.refresh_token_expire_days),
        started + timedelta(days=settings.session_absolute_max_days),
    )
    raw = generate_refresh_token()
    token = RefreshToken(
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        token_hash=hash_token(raw),
        session_started_at=started,
        expires_at=expires,
        ip_address=ctx.ip_address,
        user_agent=ctx.user_agent,
    )
    db.add(token)
    return raw, token


def _tokens_for(user: User, raw_refresh: str, token: RefreshToken) -> IssuedTokens:
    access, ttl = create_access_token(user_id=user.id, role=user.role.value, session_id=token.family_id)
    return IssuedTokens(
        user=user,
        access_token=access,
        expires_in=ttl,
        refresh_token=raw_refresh,
        refresh_expires_in=int((token.expires_at - utcnow()).total_seconds()),
        session_id=token.family_id,
    )


def login(db: Session, email: str, password: str, ctx: RequestContext) -> IssuedTokens:
    settings = get_settings()
    user = get_user_by_email(db, email)
    now = utcnow()

    if user is None or user.deleted_at is not None:
        verify_password(password, None)  # equalise timing
        audit_service.record(db, "auth.login", ctx=ctx, status="failure", details={"reason": "unknown_account"})
        db.commit()
        raise AuthenticationError(INVALID_CREDENTIALS)

    if user.locked_until and user.locked_until > now:
        audit_service.record(
            db, "auth.login", ctx=ctx, actor_id=user.id, status="failure", details={"reason": "locked"}
        )
        db.commit()
        raise AccountLockedError(
            "This account is temporarily locked after repeated failed sign-in attempts. Try again later."
        )

    if not verify_password(password, user.hashed_password):
        user.failed_login_attempts += 1
        reason = "bad_password"
        if user.failed_login_attempts >= settings.max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_attempts = 0
            reason = "bad_password_locked"
        audit_service.record(db, "auth.login", ctx=ctx, actor_id=user.id, status="failure", details={"reason": reason})
        db.commit()
        raise AuthenticationError(INVALID_CREDENTIALS)

    if not user.is_active:
        audit_service.record(
            db, "auth.login", ctx=ctx, actor_id=user.id, status="failure", details={"reason": "inactive"}
        )
        db.commit()
        raise AuthenticationError("This account is disabled. Contact an administrator.")

    # P7-10: checked only after the password, so it reveals nothing to someone who does not know the password.
    if settings.require_email_verification and user.email_verified_at is None:
        audit_service.record(
            db, "auth.login", ctx=ctx, actor_id=user.id, status="failure", details={"reason": "email_not_verified"}
        )
        user.failed_login_attempts = 0
        db.commit()
        raise EmailNotVerifiedError()

    if password_needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(password)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    raw, token = _issue_refresh_token(db, user, ctx)
    audit_service.record(
        db, "auth.login", ctx=ctx, actor_id=user.id, resource_type="session", resource_id=token.family_id
    )
    db.commit()
    return _tokens_for(user, raw, token)


def revoke_family(db: Session, family_id: uuid.UUID, reason: str) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoked_reason=reason)
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def revoke_all_user_sessions(
    db: Session, user_id: uuid.UUID, reason: str, except_family: uuid.UUID | None = None
) -> int:
    stmt = update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    if except_family is not None:
        stmt = stmt.where(RefreshToken.family_id != except_family)
    result = db.execute(stmt.values(revoked_at=utcnow(), revoked_reason=reason))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def refresh(db: Session, raw_token: str | None, ctx: RequestContext) -> IssuedTokens:
    """Rotate a refresh token. Presenting an already-rotated token revokes the whole session."""
    if not raw_token:
        raise AuthenticationError("Refresh token missing.")
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    if token is None:
        raise AuthenticationError("Invalid refresh token.")

    now = utcnow()
    if token.used_at is not None and token.revoked_at is None:
        # A rotated token was replayed: assume theft and kill the session.
        revoke_family(db, token.family_id, "reuse_detected")
        audit_service.record(
            db,
            "auth.refresh_reuse_detected",
            ctx=ctx,
            actor_id=token.user_id,
            resource_type="session",
            resource_id=token.family_id,
            status="failure",
        )
        db.commit()
        log.warning("auth.refresh_reuse_detected", user_id=str(token.user_id))
        raise AuthenticationError("Refresh token is no longer valid. Please sign in again.")
    if token.revoked_at is not None or token.used_at is not None:
        raise AuthenticationError("Refresh token is no longer valid. Please sign in again.")
    if token.expires_at <= now:
        raise AuthenticationError("Session expired. Please sign in again.")

    user = token.user
    if not user.is_active or user.deleted_at is not None:
        revoke_family(db, token.family_id, "user_inactive")
        db.commit()
        raise AuthenticationError("This account is disabled.")

    token.used_at = now
    raw, new_token = _issue_refresh_token(
        db, user, ctx, family_id=token.family_id, session_started_at=token.session_started_at
    )
    db.commit()
    return _tokens_for(user, raw, new_token)


def logout(
    db: Session,
    raw_token: str | None,
    ctx: RequestContext,
    session_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> None:
    family_id = session_id
    if raw_token:
        token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
        if token is not None:
            family_id = token.family_id
            user_id = token.user_id
    if family_id is None:
        return
    revoke_family(db, family_id, "logout")
    audit_service.record(db, "auth.logout", ctx=ctx, actor_id=user_id, resource_type="session", resource_id=family_id)
    db.commit()


def session_is_active(db: Session, family_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(RefreshToken.id)
            .where(
                RefreshToken.family_id == family_id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > utcnow(),
            )
            .limit(1)
        )
        is not None
    )


def list_active_sessions(db: Session, user_id: uuid.UUID) -> list[RefreshToken]:
    """The current (un-rotated, un-revoked, unexpired) token of each live session."""
    return list(
        db.scalars(
            select(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.used_at.is_(None),
                RefreshToken.expires_at > utcnow(),
            )
            .order_by(RefreshToken.created_at.desc())
        )
    )


def revoke_session(db: Session, user: User, family_id: uuid.UUID, ctx: RequestContext) -> None:
    owned = db.scalar(
        select(RefreshToken.id).where(RefreshToken.family_id == family_id, RefreshToken.user_id == user.id).limit(1)
    )
    if owned is None:
        raise NotFoundError("Session not found.")
    revoke_family(db, family_id, "user_revoked")
    audit_service.record(
        db, "auth.session_revoke", ctx=ctx, actor_id=user.id, resource_type="session", resource_id=family_id
    )
    db.commit()
