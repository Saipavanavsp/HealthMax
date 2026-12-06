"""P7-10: e-mail verification and password reset - security tests (synthetic accounts only).

Covers expiry, replay, concurrent redemption, superseded links, rate limits, account enumeration, session
invalidation, SMTP failure, enforcement of verification on every authenticated path and the absence of tokens,
passwords and addresses from audit records and logs.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import mailer
from app.core.config import get_settings
from app.core.security import utcnow
from app.models.audit import AuditLog
from app.models.auth import AccountToken, AccountTokenPurpose
from app.models.user import User
from app.tests.conftest import DEFAULT_PASSWORD, Api

NEW_PASSWORD = "Another-Horse-77-staple"  # gitleaks:allow - synthetic test-user password
TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_\-]+)")


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[mailer.OutgoingMail]]:
    monkeypatch.setattr(get_settings(), "mail_backend", "memory")
    mailer.clear_outbox()
    yield mailer.OUTBOX
    mailer.clear_outbox()


@pytest.fixture
def required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "require_email_verification", True)


def _token(mail: mailer.OutgoingMail) -> str:
    m = TOKEN_RE.search(mail.text)
    assert m, "the link carries the token in the URL fragment"
    return m.group(1)


def _request_reset(client: TestClient, email: str) -> Any:
    return client.post("/api/v1/auth/password-reset/request", json={"email": email})


def _confirm_reset(client: TestClient, token: str, password: str = NEW_PASSWORD) -> Any:
    return client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": password})


# ----------------------------------------------------------------------------------------------- verification


def test_registration_sends_a_verification_link_and_login_waits_for_it(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail], required: None
) -> None:
    user = api.register("verify@example.org")
    assert user["email_verified"] is False
    assert len(outbox) == 1 and outbox[0].to == "verify@example.org"
    link_line = next(line for line in outbox[0].text.splitlines() if "#token=" in line)
    assert link_line.startswith("http://localhost:3000/verify-email#token="), "token in the fragment, not the query"

    r = client.post("/api/v1/auth/login", json={"email": "verify@example.org", "password": DEFAULT_PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "email_not_verified"

    r = client.post("/api/v1/auth/verify-email/confirm", json={"token": _token(outbox[0])})
    assert r.status_code == 200, r.text
    me = api.login("verify@example.org")
    assert me["user"]["email_verified"] is True


def test_wrong_password_does_not_reveal_verification_state(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail], required: None
) -> None:
    api.register("hidden@example.org")
    r = client.post("/api/v1/auth/login", json={"email": "hidden@example.org", "password": "wrong-password-12"})
    assert r.status_code == 401  # same as any wrong password; only the right password learns "not verified"


def test_verification_link_is_single_use(client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]) -> None:
    api.register("once@example.org")
    token = _token(outbox[0])
    assert client.post("/api/v1/auth/verify-email/confirm", json={"token": token}).status_code == 200
    r = client.post("/api/v1/auth/verify-email/confirm", json={"token": token})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_or_expired_link"


def test_expired_verification_link_is_refused(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("late@example.org")
    db.execute(update(AccountToken).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    r = client.post("/api/v1/auth/verify-email/confirm", json={"token": _token(outbox[0])})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_or_expired_link"


def test_resend_supersedes_the_previous_link(client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]) -> None:
    api.register("resend@example.org")
    first = _token(outbox[0])
    r = client.post("/api/v1/auth/verify-email/request", json={"email": "resend@example.org"})
    assert r.status_code == 202 and len(outbox) == 2
    second = _token(outbox[1])
    assert client.post("/api/v1/auth/verify-email/confirm", json={"token": first}).status_code == 400
    assert client.post("/api/v1/auth/verify-email/confirm", json={"token": second}).status_code == 200


def test_verification_token_cannot_verify_a_changed_address(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("old-address@example.org")
    token = _token(outbox[0])
    db.execute(update(User).values(email="new-address@example.org"))
    db.commit()
    assert client.post("/api/v1/auth/verify-email/confirm", json={"token": token}).status_code == 400


def test_reset_token_cannot_verify_an_address(client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]) -> None:
    """Purposes are separate: a password-reset token is not accepted by the verification endpoint."""
    api.register("purpose@example.org")
    outbox.clear()
    _request_reset(client, "purpose@example.org")
    r = client.post("/api/v1/auth/verify-email/confirm", json={"token": _token(outbox[0])})
    assert r.status_code == 400


def test_unverified_sessions_are_blocked_on_every_authenticated_path(
    client: TestClient, api: Api, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A session that began before verification was required is cut off by the same rule (API and live stream)."""
    api.register("legacy@example.org")
    headers = {"Authorization": f"Bearer {api.login('legacy@example.org')['access_token']}"}
    assert client.get("/api/v1/users/me", headers=headers).status_code == 200
    monkeypatch.setattr(get_settings(), "require_email_verification", True)
    r = client.get("/api/v1/users/me", headers=headers)
    assert r.status_code == 403 and r.json()["error"]["code"] == "email_not_verified"
    assert client.get("/api/v1/stream", headers=headers, params={"max_seconds": 1}).status_code == 403
    db.execute(update(User).values(email_verified_at=utcnow()))
    db.commit()
    assert client.get("/api/v1/users/me", headers=headers).status_code == 200


def test_cli_created_administrators_are_verified(db: Session) -> None:
    from app.services.auth_service import create_admin

    admin = create_admin(db, email="ops-admin@example.org", password=DEFAULT_PASSWORD, full_name="Ops")
    assert admin.email_verified_at is not None


# ----------------------------------------------------------------------------------------------- password reset


def test_password_reset_changes_password_and_revokes_every_session(
    client: TestClient, api: Api, make_client: Any, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("reset@example.org")
    other_device = make_client()
    access = other_device.post(
        "/api/v1/auth/login", json={"email": "reset@example.org", "password": DEFAULT_PASSWORD}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {access}"}
    assert other_device.get("/api/v1/users/me", headers=headers).status_code == 200

    assert _request_reset(client, "reset@example.org").status_code == 202
    assert _confirm_reset(client, _token(outbox[-1])).status_code == 200

    assert other_device.get("/api/v1/users/me", headers=headers).status_code == 401  # access token dead at once
    assert other_device.post("/api/v1/auth/refresh").status_code == 401  # refresh cookie dead too
    old = client.post("/api/v1/auth/login", json={"email": "reset@example.org", "password": DEFAULT_PASSWORD})
    assert old.status_code == 401
    api.login("reset@example.org", NEW_PASSWORD)


def test_password_reset_link_is_single_use_and_newest_only(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("replay@example.org")
    _request_reset(client, "replay@example.org")
    first = _token(outbox[-1])
    _request_reset(client, "replay@example.org")
    second = _token(outbox[-1])
    assert _confirm_reset(client, first).status_code == 400  # superseded
    assert _confirm_reset(client, second).status_code == 200
    assert _confirm_reset(client, second, "Yet-Another-Horse-99").status_code == 400  # replay


def test_expired_reset_link_is_refused(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("expired@example.org")
    _request_reset(client, "expired@example.org")
    db.execute(
        update(AccountToken)
        .where(AccountToken.purpose == AccountTokenPurpose.RESET_PASSWORD)
        .values(expires_at=utcnow() - timedelta(seconds=1))
    )
    db.commit()
    assert _confirm_reset(client, _token(outbox[-1])).status_code == 400
    api.login("expired@example.org")  # unchanged


@pytest.mark.parametrize("token", ["", "x", "A" * 43, "A" * 129, "../../etc/passwd", "' OR 1=1 --"])
def test_invalid_tokens_are_refused_uniformly(client: TestClient, token: str) -> None:
    r = _confirm_reset(client, token)
    assert r.status_code in (400, 422)
    if r.status_code == 400:
        assert r.json()["error"]["code"] == "invalid_or_expired_link"


def test_weak_new_password_is_refused_without_spending_the_link(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("weak@example.org")
    _request_reset(client, "weak@example.org")
    token = _token(outbox[-1])
    assert _confirm_reset(client, token, "short").status_code == 422
    assert _confirm_reset(client, token).status_code == 200


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="row-level concurrency needs PostgreSQL (SQLite tests share one connection); runs in CI's PostgreSQL step",
)
def test_concurrent_redemption_succeeds_exactly_once(
    client: TestClient, api: Api, make_client: Any, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("race@example.org")
    _request_reset(client, "race@example.org")
    token = _token(outbox[-1])
    clients = [make_client() for _ in range(4)]
    barrier = threading.Barrier(len(clients))
    codes: list[int] = []
    lock = threading.Lock()

    def redeem(c: TestClient, i: int) -> None:
        barrier.wait()
        code = _confirm_reset(c, token, f"Racing-Horse-{i}0-staple").status_code
        with lock:
            codes.append(code)

    threads = [threading.Thread(target=redeem, args=(c, i)) for i, c in enumerate(clients)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert sorted(codes) == [200, 400, 400, 400], codes


def test_reset_of_a_disabled_account_is_refused(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("disabled@example.org")
    _request_reset(client, "disabled@example.org")
    db.execute(update(User).values(is_active=False))
    db.commit()
    assert _confirm_reset(client, _token(outbox[-1])).status_code == 400


def test_reset_clears_lockout_and_confirms_the_address(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail], required: None
) -> None:
    api.register("locked@example.org")
    db.execute(update(User).values(locked_until=utcnow() + timedelta(minutes=10), failed_login_attempts=0))
    db.commit()
    outbox.clear()
    _request_reset(client, "locked@example.org")
    assert _confirm_reset(client, _token(outbox[-1])).status_code == 200
    api.login("locked@example.org", NEW_PASSWORD)  # unlocked, and the inbox link proved the address


# ----------------------------------------------------------------------------------------------- enumeration


@pytest.mark.parametrize("path", ["/api/v1/auth/password-reset/request", "/api/v1/auth/verify-email/request"])
def test_request_answers_are_identical_for_every_address(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail], path: str
) -> None:
    api.register("exists@example.org")
    api.register("verified@example.org")
    api.register("off@example.org")
    db.execute(update(User).where(User.email == "verified@example.org").values(email_verified_at=utcnow()))
    db.execute(update(User).where(User.email == "off@example.org").values(is_active=False))
    db.commit()
    answers = {
        (r.status_code, r.text)
        for r in (
            client.post(path, json={"email": e})
            for e in ("exists@example.org", "verified@example.org", "off@example.org", "nobody@example.org")
        )
    }
    assert len(answers) == 1, answers


def test_mail_failure_is_invisible_to_the_requester(
    client: TestClient,
    api: Api,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    api.register("smtp-down@example.org")
    monkeypatch.setattr(get_settings(), "mail_backend", "smtp")
    monkeypatch.setattr(get_settings(), "smtp_host", "127.0.0.1")
    monkeypatch.setattr(get_settings(), "smtp_port", 9)  # discard port: connection refused
    monkeypatch.setattr(get_settings(), "smtp_timeout_seconds", 2.0)
    caplog.set_level(logging.WARNING)
    down = _request_reset(client, "smtp-down@example.org")
    absent = _request_reset(client, "absent@example.org")
    assert down.status_code == absent.status_code == 202 and down.text == absent.text
    out, err = capfd.readouterr()
    logs = caplog.text + out + err
    assert "mail.unavailable" in logs  # the failure is visible to operators...
    assert "smtp-down@example.org" not in logs and "#token=" not in logs  # ...without the address or the link


def test_mail_backend_none_accepts_requests(client: TestClient, api: Api) -> None:
    api.register("nomail@example.org")
    assert _request_reset(client, "nomail@example.org").status_code == 202


# ----------------------------------------------------------------------------------------------- rate limits


def test_per_address_throttle_drops_extra_mail_silently(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("flood@example.org")
    outbox.clear()
    answers = {(r.status_code, r.text) for r in (_request_reset(client, "flood@example.org") for _ in range(6))}
    assert len(answers) == 1 and len(outbox) == 3  # EMAILS_PER_ADDRESS per window; the answer never changes


def test_per_ip_limit_on_request_endpoints(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, pinned_rate_limit_clock: None
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_email_requests", 2)
    codes = [_request_reset(client, f"ip{i}@example.org").status_code for i in range(4)]
    assert codes == [202, 202, 429, 429]
    r = _request_reset(client, "ip9@example.org")
    assert int(r.headers["retry-after"]) >= 1


def test_per_ip_limit_on_token_guessing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, pinned_rate_limit_clock: None
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth_requests", 3)
    codes = [_confirm_reset(client, f"guess-{i:040d}").status_code for i in range(5)]
    assert codes == [400, 400, 400, 429, 429]


# ----------------------------------------------------------------------------------------------- data hygiene


def test_tokens_are_stored_hashed_and_never_audited(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("hygiene@example.org")
    _request_reset(client, "hygiene@example.org")
    raw = _token(outbox[-1])
    _confirm_reset(client, raw)
    stored = list(db.scalars(select(AccountToken.token_hash)))
    assert stored and raw not in stored and all(len(h) == 64 for h in stored)
    audit = " ".join(
        f"{a.action} {a.details} {a.resource_id}" for a in db.scalars(select(AuditLog)) if a.action.startswith("auth.")
    )
    for secret in (raw, NEW_PASSWORD, DEFAULT_PASSWORD, "hygiene@example.org"):
        assert secret not in audit
    assert "auth.password_reset_requested" in audit and "auth.password_reset " in audit + " "


def test_mail_never_contains_health_data_or_the_password(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("content@example.org")
    _request_reset(client, "content@example.org")
    for mail in outbox:
        assert DEFAULT_PASSWORD not in mail.text
        assert not re.search(r"(heart|glucose|blood|oxygen|weight|diagnos)", mail.text, re.I)


def test_file_sink_writes_private_eml(
    client: TestClient, api: Api, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setattr(get_settings(), "mail_backend", "file")
    monkeypatch.setattr(get_settings(), "mail_file_dir", str(tmp_path / "sink"))
    api.register("sink@example.org")
    files = list((tmp_path / "sink").glob("*.eml"))
    assert len(files) == 1
    body = files[0].read_text()
    assert "To: sink@example.org" in body and "#token=" in body


# ----------------------------------------------------------------------------------------------- configuration


def test_deployed_configuration_requires_verification_and_tls_mail() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    base: dict[str, Any] = {
        "cookie_secure": True,
        "cors_origins": "https://app.example.org",
        "require_verified_professionals": True,
        "redis_url": "rediss://:synthetic-redis-pw-7Tz@redis.internal:6380/0",  # gitleaks:allow - synthetic
        "database_url": "postgresql+psycopg://healthmax_app:synthetic-db-pw-3Kd@db.internal/hm",  # gitleaks:allow
        "allowed_hosts": "api.healthmax.internal",
        "metrics_token": "t" * 32,
        "jwt_secret_key": "k" * 48,
    }
    with pytest.raises(ValidationError) as e:
        Settings(environment="staging", **base)
    msg = str(e.value).split("[type=")[0]
    assert "REQUIRE_EMAIL_VERIFICATION must be true" in msg
    assert "MAIL_BACKEND must be smtp" in msg and "APP_PUBLIC_URL must be an https://" in msg
    with pytest.raises(ValidationError) as e:
        Settings(
            environment="staging",
            require_email_verification=True,
            mail_backend="file",
            app_public_url="https://app.example.org",
            **base,
        )
    assert "MAIL_BACKEND must be smtp" in str(e.value)
    with pytest.raises(ValidationError) as e:
        Settings(
            environment="staging",
            require_email_verification=True,
            mail_backend="smtp",
            smtp_host="smtp.provider.invalid",
            smtp_password="change-this-smtp-password",
            app_public_url="https://app.example.org",
            **base,
        )
    msg = str(e.value).split("[type=")[0]
    assert "SMTP_PASSWORD" in msg and "change-this" not in msg
    ok = Settings(
        environment="staging",
        require_email_verification=True,
        mail_backend="smtp",
        smtp_host="smtp.provider.invalid",
        app_public_url="https://app.example.org",
        **base,
    )
    assert ok.smtp_security in ("starttls", "tls")
