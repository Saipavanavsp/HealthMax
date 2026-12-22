"""E-mail change - security tests (synthetic accounts only).

A signed-in user asks for a new address with the current password; a single-use link goes to the new address; opening
it changes the address, marks it verified, signs out every device and notifies the previous address. Covers
re-authentication, enumeration (an address already in use gets the same answer), expiry, replay, superseded links,
purpose separation, races for the address, throttling, links issued for the old address, account deletion and the
absence of tokens and addresses from audit records and logs.
"""

from __future__ import annotations

import logging
import re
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

WRONG_PASSWORD = "Wrong-Horse-11-staple"  # gitleaks:allow - synthetic test-user password
NEW_PASSWORD = "Another-Horse-77-staple"  # gitleaks:allow - synthetic test-user password
TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_\-]+)")
REQUEST = "/api/v1/auth/email-change/request"
CONFIRM = "/api/v1/auth/email-change/confirm"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[mailer.OutgoingMail]]:
    monkeypatch.setattr(get_settings(), "mail_backend", "memory")
    mailer.clear_outbox()
    yield mailer.OUTBOX
    mailer.clear_outbox()


def _token(mail: mailer.OutgoingMail) -> str:
    m = TOKEN_RE.search(mail.text)
    assert m, "the link carries the token in the URL fragment"
    return m.group(1)


def _signed_in(api: Api, email: str) -> dict[str, str]:
    api.register(email)
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}


def _request(client: TestClient, headers: dict[str, str], new_email: str, password: str = DEFAULT_PASSWORD) -> Any:
    return client.post(REQUEST, json={"new_email": new_email, "current_password": password}, headers=headers)


def _confirm(client: TestClient, token: str) -> Any:
    return client.post(CONFIRM, json={"token": token})


def test_change_requires_the_link_and_then_signs_out_every_device(
    client: TestClient, api: Api, make_client: Any, outbox: list[mailer.OutgoingMail]
) -> None:
    headers = _signed_in(api, "old@example.org")
    other_device = make_client()
    other = other_device.post("/api/v1/auth/login", json={"email": "old@example.org", "password": DEFAULT_PASSWORD})
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    outbox.clear()

    r = _request(client, headers, "New@Example.org")
    assert r.status_code == 202
    assert len(outbox) == 1 and outbox[0].to == "new@example.org"  # normalised, sent to the NEW address
    link = next(line for line in outbox[0].text.splitlines() if "#token=" in line)
    assert link.startswith("http://localhost:3000/confirm-email-change#token="), "token in the fragment"
    # Nothing changes until the link is opened.
    assert client.get("/api/v1/users/me", headers=headers).json()["email"] == "old@example.org"

    r = _confirm(client, _token(outbox[0]))
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401  # this session ended...
    assert other_device.get("/api/v1/users/me", headers=other_headers).status_code == 401  # ...and the other one
    assert other_device.post("/api/v1/auth/refresh").status_code == 401

    notice = outbox[-1]
    assert notice.to == "old@example.org" and "#token=" not in notice.text  # the old inbox is told, no link
    assert (
        client.post("/api/v1/auth/login", json={"email": "old@example.org", "password": DEFAULT_PASSWORD}).status_code
        == 401
    )
    me = api.login("new@example.org")["user"]
    assert me["email"] == "new@example.org" and me["email_verified"] is True


def test_wrong_password_is_refused_and_sends_nothing(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    headers = _signed_in(api, "reauth@example.org")
    outbox.clear()
    r = _request(client, headers, "elsewhere@example.org", password=WRONG_PASSWORD)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_password"
    assert outbox == []


def test_same_address_is_refused(client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]) -> None:
    headers = _signed_in(api, "same@example.org")
    assert _request(client, headers, "SAME@example.org").status_code == 409


def test_requires_a_signed_in_user(client: TestClient) -> None:
    r = client.post(REQUEST, json={"new_email": "x@example.org", "current_password": DEFAULT_PASSWORD})
    assert r.status_code == 401


def test_address_in_use_gets_the_same_answer_and_no_mail(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    api.register("taken@example.org")
    headers = _signed_in(api, "asker@example.org")
    outbox.clear()
    taken = _request(client, headers, "taken@example.org")
    free = _request(client, headers, "free@example.org")
    assert (taken.status_code, taken.text) == (free.status_code, free.text) == (202, free.text)
    assert [m.to for m in outbox] == ["free@example.org"]  # nothing went to the owner of the taken address
    api.login("taken@example.org")  # that account is untouched


def test_link_is_single_use_and_newest_only(client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]) -> None:
    headers = _signed_in(api, "multi@example.org")
    outbox.clear()
    _request(client, headers, "first@example.org")
    first = _token(outbox[-1])
    _request(client, headers, "second@example.org")
    second = _token(outbox[-1])
    assert _confirm(client, first).status_code == 400  # superseded
    assert _confirm(client, second).status_code == 200
    assert _confirm(client, second).status_code == 400  # replay
    api.login("second@example.org")


def test_expired_link_is_refused(client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]) -> None:
    headers = _signed_in(api, "late@example.org")
    outbox.clear()
    _request(client, headers, "late-new@example.org")
    db.execute(
        update(AccountToken)
        .where(AccountToken.purpose == AccountTokenPurpose.CHANGE_EMAIL)
        .values(expires_at=utcnow() - timedelta(seconds=1))
    )
    db.commit()
    r = _confirm(client, _token(outbox[-1]))
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_or_expired_link"
    api.login("late@example.org")  # unchanged


def test_address_taken_after_the_request_is_refused(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    headers = _signed_in(api, "slow@example.org")
    outbox.clear()
    _request(client, headers, "contested@example.org")
    token = _token(outbox[-1])
    api.register("contested@example.org")  # someone else registers it first
    assert _confirm(client, token).status_code == 400
    api.login("slow@example.org")
    api.login("contested@example.org")


def test_purposes_are_separate(client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]) -> None:
    headers = _signed_in(api, "sep@example.org")
    outbox.clear()
    _request(client, headers, "sep-new@example.org")
    change = _token(outbox[-1])
    assert client.post("/api/v1/auth/verify-email/confirm", json={"token": change}).status_code == 400
    assert (
        client.post(
            "/api/v1/auth/password-reset/confirm", json={"token": change, "new_password": NEW_PASSWORD}
        ).status_code
        == 400
    )
    client.post("/api/v1/auth/password-reset/request", json={"email": "sep@example.org"})
    assert _confirm(client, _token(outbox[-1])).status_code == 400  # a reset link cannot change the address
    assert _confirm(client, change).status_code == 200  # the change link was not spent by those attempts


def test_links_issued_for_the_old_address_stop_working(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail]
) -> None:
    headers = _signed_in(api, "before@example.org")
    outbox.clear()
    client.post("/api/v1/auth/password-reset/request", json={"email": "before@example.org"})
    reset = _token(outbox[-1])
    _request(client, headers, "after@example.org")
    assert _confirm(client, _token(outbox[-1])).status_code == 200
    r = client.post("/api/v1/auth/password-reset/confirm", json={"token": reset, "new_password": NEW_PASSWORD})
    assert r.status_code == 400


def test_disabled_account_cannot_complete_a_change(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    headers = _signed_in(api, "off-change@example.org")
    outbox.clear()
    _request(client, headers, "off-new@example.org")
    db.execute(update(User).values(is_active=False))
    db.commit()
    assert _confirm(client, _token(outbox[-1])).status_code == 400


def test_per_account_throttle_drops_extra_mail_silently(
    client: TestClient, api: Api, outbox: list[mailer.OutgoingMail], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_email_requests", 100)  # isolate the per-account cap
    headers = _signed_in(api, "flood-change@example.org")
    outbox.clear()
    answers = {(r.status_code, r.text) for r in (_request(client, headers, f"n{i}@example.org") for i in range(6))}
    assert len(answers) == 1 and len(outbox) == 3


def test_pending_address_is_cleared_once_used_or_superseded(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    headers = _signed_in(api, "tidy@example.org")
    outbox.clear()
    _request(client, headers, "tidy-1@example.org")
    _request(client, headers, "tidy-2@example.org")
    assert _confirm(client, _token(outbox[-1])).status_code == 200
    db.expire_all()
    pending = db.scalars(select(AccountToken.new_email).where(AccountToken.new_email.is_not(None))).all()
    assert pending == []


def test_account_deletion_removes_pending_links(
    client: TestClient, api: Api, db: Session, outbox: list[mailer.OutgoingMail]
) -> None:
    headers = _signed_in(api, "gone@example.org")
    outbox.clear()
    _request(client, headers, "gone-new@example.org")
    token = _token(outbox[-1])
    r = client.request(
        "DELETE", "/api/v1/users/me", json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"}, headers=headers
    )
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.scalars(select(AccountToken)).all() == []
    assert _confirm(client, token).status_code == 400


def test_audit_and_logs_carry_no_address_or_token(
    client: TestClient,
    api: Api,
    db: Session,
    outbox: list[mailer.OutgoingMail],
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.INFO)
    headers = _signed_in(api, "private@example.org")
    api.register("occupied@example.org")
    outbox.clear()
    _request(client, headers, "occupied@example.org")
    _request(client, headers, "private-new@example.org", password=WRONG_PASSWORD)
    _request(client, headers, "private-new@example.org")
    token = _token(outbox[-1])
    assert _confirm(client, token).status_code == 200

    db.expire_all()
    records = db.scalars(select(AuditLog).where(AuditLog.action.like("auth.email_change%"))).all()
    records += db.scalars(select(AuditLog).where(AuditLog.action == "auth.email_changed")).all()
    actions = {(a.action, a.status) for a in records}
    assert ("auth.email_change_requested", "ignored") in actions  # address in use, recorded without the address
    assert ("auth.email_change_requested", "failure") in actions
    assert ("auth.email_changed", "success") in actions
    dumped = repr([(a.action, a.status, a.details, a.resource_id) for a in records])
    out, err = capfd.readouterr()
    for text in (dumped, caplog.text + out + err):
        for secret in ("private@example.org", "private-new@example.org", "occupied@example.org", token):
            assert secret not in text
