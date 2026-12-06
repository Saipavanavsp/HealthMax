"""E-mail verification, password reset (P7-10) and e-mail change.

Tokens
    ``secrets.token_urlsafe(32)`` (256 bits). Only the SHA-256 hash is stored. A token is single use: redemption is
    one conditional ``UPDATE ... WHERE used_at IS NULL AND expires_at > now`` and succeeds for exactly one caller,
    even when two requests race. Issuing a new token of the same purpose supersedes the older unused ones.

Enumeration
    The request endpoints answer identically whether or not an account exists, is verified, is disabled or could not
    be e-mailed; the e-mail is sent after the response (a background task), so response time does not depend on it.

Sessions
    A password reset revokes every session of the account (refresh-token families), which also invalidates access
    tokens immediately because each request re-checks its session.

Audit
    Records carry the outcome and a reason, never the token, the password, the address or health data.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, InvalidPasswordError, InvalidTokenError
from app.core.logging import get_logger
from app.core.mailer import OutgoingMail
from app.core.security import hash_password, hash_token, utcnow, verify_password
from app.models.auth import AccountToken, AccountTokenPurpose
from app.models.user import User
from app.services import audit_service
from app.services.auth_service import get_user_by_email, normalize_email, revoke_all_user_sessions
from app.services.context import RequestContext

log = get_logger(__name__)

TOKEN_MAX_LENGTH = 128


def email_hash(email: str) -> str:
    return hashlib.sha256(normalize_email(email).encode("utf-8")).hexdigest()


def _eligible(user: User | None) -> bool:
    return user is not None and user.is_active and user.deleted_at is None


def _issue(db: Session, user: User, purpose: AccountTokenPurpose, ttl: timedelta, new_email: str | None = None) -> str:
    now = utcnow()
    db.execute(
        update(AccountToken)
        .where(AccountToken.user_id == user.id, AccountToken.purpose == purpose, AccountToken.used_at.is_(None))
        .values(used_at=now, new_email=None)
    )
    raw = secrets.token_urlsafe(32)
    db.add(
        AccountToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            email_hash=email_hash(user.email),
            new_email=new_email,
            created_at=now,
            expires_at=now + ttl,
        )
    )
    return raw


def _redeem(db: Session, raw: str, purpose: AccountTokenPurpose) -> AccountToken:
    """Mark the token used, atomically. Every failure is the same InvalidTokenError (no oracle)."""
    if not raw or len(raw) > TOKEN_MAX_LENGTH:
        raise InvalidTokenError()
    token = db.scalar(
        select(AccountToken).where(AccountToken.token_hash == hash_token(raw), AccountToken.purpose == purpose)
    )
    if token is None:
        raise InvalidTokenError()
    now = utcnow()
    result = db.execute(
        update(AccountToken)
        .where(AccountToken.id == token.id, AccountToken.used_at.is_(None), AccountToken.expires_at > now)
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if int(result.rowcount or 0) != 1:  # type: ignore[attr-defined]
        db.rollback()
        raise InvalidTokenError()
    return token


def _link(path: str, raw: str) -> str:
    # Fragment, not query string: never sent to any server, so it cannot reach proxy logs or Referer headers.
    return f"{get_settings().app_public_url.rstrip('/')}{path}#token={raw}"


def verification_mail(user: User, raw: str) -> OutgoingMail:
    hours = get_settings().email_verification_ttl_hours
    return OutgoingMail(
        to=user.email,
        subject="Confirm your HealthMax e-mail address",
        text=(
            "Someone created a HealthMax account with this e-mail address, or asked for a new confirmation link.\n\n"
            f"Confirm the address by opening this link (valid for {hours} hours, single use):\n"
            f"{_link('/verify-email', raw)}\n\n"
            "If this was not you, ignore this message; the account cannot be used until the address is confirmed.\n"
        ),
    )


def reset_mail(user: User, raw: str) -> OutgoingMail:
    minutes = get_settings().password_reset_ttl_minutes
    return OutgoingMail(
        to=user.email,
        subject="Reset your HealthMax password",
        text=(
            "Someone asked to reset the password of the HealthMax account for this e-mail address.\n\n"
            f"Choose a new password with this link (valid for {minutes} minutes, single use):\n"
            f"{_link('/reset-password', raw)}\n\n"
            "Resetting signs out every device. If this was not you, ignore this message; your password is unchanged.\n"
        ),
    )


def issue_verification(db: Session, user: User) -> OutgoingMail:
    """For a newly registered account (caller commits)."""
    raw = _issue(
        db, user, AccountTokenPurpose.VERIFY_EMAIL, timedelta(hours=get_settings().email_verification_ttl_hours)
    )
    return verification_mail(user, raw)


def request_email_verification(db: Session, email: str, ctx: RequestContext) -> OutgoingMail | None:
    """Returns the message to send, or None. The caller answers identically either way."""
    user = get_user_by_email(db, email)
    if not _eligible(user) or user is None:
        reason = "no_eligible_account"
    elif user.email_verified_at is not None:
        reason = "already_verified"
    else:
        mail = issue_verification(db, user)
        audit_service.record(
            db,
            "auth.email_verification_requested",
            ctx=ctx,
            actor_id=user.id,
            resource_type="user",
            resource_id=user.id,
        )
        db.commit()
        return mail
    audit_service.record(db, "auth.email_verification_requested", ctx=ctx, status="ignored", details={"reason": reason})
    db.commit()
    return None


def confirm_email(db: Session, raw: str, ctx: RequestContext) -> None:
    token = _redeem(db, raw, AccountTokenPurpose.VERIFY_EMAIL)
    user = db.get(User, token.user_id)
    if not _eligible(user) or user is None or email_hash(user.email) != token.email_hash:
        db.rollback()
        raise InvalidTokenError()
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
    audit_service.record(
        db, "auth.email_verified", ctx=ctx, actor_id=user.id, resource_type="user", resource_id=user.id
    )
    db.commit()


def request_password_reset(db: Session, email: str, ctx: RequestContext) -> OutgoingMail | None:
    user = get_user_by_email(db, email)
    if not _eligible(user) or user is None:
        audit_service.record(
            db, "auth.password_reset_requested", ctx=ctx, status="ignored", details={"reason": "no_eligible_account"}
        )
        db.commit()
        return None
    raw = _issue(
        db, user, AccountTokenPurpose.RESET_PASSWORD, timedelta(minutes=get_settings().password_reset_ttl_minutes)
    )
    audit_service.record(
        db, "auth.password_reset_requested", ctx=ctx, actor_id=user.id, resource_type="user", resource_id=user.id
    )
    db.commit()
    return reset_mail(user, raw)


def reset_password(db: Session, raw: str, new_password: str, ctx: RequestContext) -> None:
    token = _redeem(db, raw, AccountTokenPurpose.RESET_PASSWORD)
    user = db.get(User, token.user_id)
    if not _eligible(user) or user is None or email_hash(user.email) != token.email_hash:
        db.rollback()
        raise InvalidTokenError()
    now = utcnow()
    user.hashed_password = hash_password(new_password)  # Argon2id, as everywhere else
    user.password_changed_at = now
    user.failed_login_attempts = 0
    user.locked_until = None
    if user.email_verified_at is None:  # the link reached this inbox, which proves control of the address
        user.email_verified_at = now
    db.execute(  # any other outstanding reset link stops working too
        update(AccountToken)
        .where(
            AccountToken.user_id == user.id,
            AccountToken.purpose == AccountTokenPurpose.RESET_PASSWORD,
            AccountToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    revoked = revoke_all_user_sessions(db, user.id, "password_reset")
    audit_service.record(
        db,
        "auth.password_reset",
        ctx=ctx,
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        details={"sessions_revoked": revoked},
    )
    db.commit()
    log.info("auth.password_reset", user_id=str(user.id), sessions_revoked=revoked)


# ------------------------------------------------------------------ e-mail change


def email_change_mail(new_email: str, raw: str) -> OutgoingMail:
    minutes = get_settings().email_change_ttl_minutes
    return OutgoingMail(
        to=new_email,
        subject="Confirm your new HealthMax e-mail address",
        text=(
            "Someone signed in to a HealthMax account asked to use this e-mail address for it.\n\n"
            f"Confirm the change by opening this link (valid for {minutes} minutes, single use):\n"
            f"{_link('/confirm-email-change', raw)}\n\n"
            "Confirming signs out every device. If this was not you, ignore this message; nothing changes.\n"
        ),
    )


def email_changed_notice(old_email: str) -> OutgoingMail:
    return OutgoingMail(
        to=old_email,
        subject="Your HealthMax e-mail address was changed",
        text=(
            "The e-mail address of the HealthMax account that used this address has been changed, and every device "
            "was signed out.\n\n"
            "If you did not make this change, contact the HealthMax operator immediately.\n"
        ),
    )


def request_email_change(
    db: Session, user: User, new_email: str, current_password: str, ctx: RequestContext
) -> OutgoingMail | None:
    """Re-authenticate, then send a link to the new address. Returns the message to send, or None.

    The caller answers identically whether or not the new address already belongs to another account, so the
    endpoint cannot be used to find out which addresses are registered.
    """
    if not verify_password(current_password, user.hashed_password):
        audit_service.record(
            db,
            "auth.email_change_requested",
            ctx=ctx,
            actor_id=user.id,
            status="failure",
            details={"reason": "invalid_password"},
        )
        db.commit()
        raise InvalidPasswordError("Current password is incorrect.")
    target = normalize_email(new_email)
    if target == user.email:
        raise ConflictError("This is already your e-mail address.")
    if get_user_by_email(db, target) is not None:
        audit_service.record(
            db,
            "auth.email_change_requested",
            ctx=ctx,
            actor_id=user.id,
            status="ignored",
            details={"reason": "address_in_use"},
        )
        db.commit()
        return None
    raw = _issue(
        db,
        user,
        AccountTokenPurpose.CHANGE_EMAIL,
        timedelta(minutes=get_settings().email_change_ttl_minutes),
        new_email=target,
    )
    audit_service.record(
        db, "auth.email_change_requested", ctx=ctx, actor_id=user.id, resource_type="user", resource_id=user.id
    )
    db.commit()
    return email_change_mail(target, raw)


def confirm_email_change(db: Session, raw: str, ctx: RequestContext) -> OutgoingMail:
    """Apply the change; returns the notice for the previous address. Every failure is the same 400."""
    token = _redeem(db, raw, AccountTokenPurpose.CHANGE_EMAIL)
    user = db.get(User, token.user_id)
    target = token.new_email
    if not _eligible(user) or user is None or not target or email_hash(user.email) != token.email_hash:
        db.rollback()
        raise InvalidTokenError()
    if get_user_by_email(db, target) is not None:  # taken since the request
        db.rollback()
        raise InvalidTokenError()
    old_email = user.email
    now = utcnow()
    user.email = target
    user.email_verified_at = now  # the link reached the new inbox
    db.execute(  # the pending address is no longer needed once applied
        update(AccountToken)
        .where(AccountToken.id == token.id)
        .values(new_email=None)
        .execution_options(synchronize_session=False)
    )
    db.execute(  # every other outstanding link was issued for the old address
        update(AccountToken)
        .where(AccountToken.user_id == user.id, AccountToken.used_at.is_(None))
        .values(used_at=now, new_email=None)
        .execution_options(synchronize_session=False)
    )
    revoked = revoke_all_user_sessions(db, user.id, "email_change")
    audit_service.record(
        db,
        "auth.email_changed",
        ctx=ctx,
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        details={"sessions_revoked": revoked},
    )
    try:
        db.commit()
    except IntegrityError:  # another account took the address concurrently (unique constraint)
        db.rollback()
        raise InvalidTokenError() from None
    log.info("auth.email_changed", user_id=str(user.id), sessions_revoked=revoked)
    return email_changed_notice(old_email)
