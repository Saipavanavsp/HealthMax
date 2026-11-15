from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import AuditLog, RefreshToken, User
from app.tests.conftest import DEFAULT_PASSWORD, Api

COOKIE = "hm_refresh"


def test_register_creates_patient_with_profile(api: Api) -> None:
    user = api.register("Alice@Example.org", full_name="  Alice  ")
    assert user["email"] == "alice@example.org"
    assert user["full_name"] == "Alice"
    assert user["role"] == "patient"
    assert user["patient_profile"]["timezone"] == "UTC"
    assert "hashed_password" not in user


def test_register_professional_is_unverified(api: Api) -> None:
    user = api.register("doc@example.org", role="healthcare_professional")
    assert user["professional_profile"]["verification_status"] == "unverified"


def test_register_rejects_admin_role(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "x@example.org", "password": DEFAULT_PASSWORD, "full_name": "X", "role": "admin"},
    )
    assert r.status_code == 422


def test_register_duplicate_email_conflict(api: Api, client: TestClient) -> None:
    api.register("dup@example.org")
    r = client.post(
        "/api/v1/auth/register", json={"email": "DUP@example.org", "password": DEFAULT_PASSWORD, "full_name": "Again"}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "conflict"


def test_register_weak_password_rejected_without_echo(client: TestClient) -> None:
    r = client.post("/api/v1/auth/register", json={"email": "w@example.org", "password": "short1", "full_name": "W"})
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "validation_error"
    assert "short1" not in r.text  # submitted values are never echoed


def test_login_sets_httponly_refresh_cookie(api: Api, client: TestClient) -> None:
    api.register("bob@example.org")
    r = client.post("/api/v1/auth/login", json={"email": "bob@example.org", "password": DEFAULT_PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"]
    assert "refresh_token" not in body
    set_cookie = r.headers["set-cookie"]
    assert f"{COOKIE}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie
    assert "samesite=strict" in set_cookie.lower()


def test_login_wrong_password_and_unknown_user_same_message(api: Api, client: TestClient) -> None:
    api.register("carol@example.org")
    r1 = client.post("/api/v1/auth/login", json={"email": "carol@example.org", "password": "Wrong-password-1"})
    r2 = client.post("/api/v1/auth/login", json={"email": "nobody@example.org", "password": "Wrong-password-1"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["error"]["message"] == r2.json()["error"]["message"]


def test_account_locks_after_repeated_failures(api: Api, client: TestClient, db: Session) -> None:
    api.register("dave@example.org")
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": "dave@example.org", "password": "Wrong-password-1"})
    r = client.post("/api/v1/auth/login", json={"email": "dave@example.org", "password": DEFAULT_PASSWORD})
    assert r.status_code == 423
    # After the lock expires the correct password works again.
    user = db.scalar(select(User).where(User.email == "dave@example.org"))
    assert user is not None
    user.locked_until = utcnow() - timedelta(seconds=1)
    db.commit()
    assert (
        client.post("/api/v1/auth/login", json={"email": "dave@example.org", "password": DEFAULT_PASSWORD}).status_code
        == 200
    )


def test_protected_route_requires_token(client: TestClient) -> None:
    r = client.get("/api/v1/users/me")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"
    r = client.get("/api/v1/users/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_refresh_rotates_token(api: Api, client: TestClient) -> None:
    api.register("erin@example.org")
    api.login("erin@example.org")
    old = client.cookies.get(COOKIE)
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text
    new = client.cookies.get(COOKIE)
    assert new and new != old
    me = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200


def test_refresh_token_reuse_revokes_session(api: Api, client: TestClient, make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    api.register("frank@example.org")
    access = api.login("frank@example.org")["access_token"]
    stolen = client.cookies.get(COOKIE)
    assert client.post("/api/v1/auth/refresh").status_code == 200  # legitimate rotation

    attacker = make_client()
    attacker.cookies.set(COOKIE, stolen, path="/api/v1/auth")
    r = attacker.post("/api/v1/auth/refresh")
    assert r.status_code == 401

    # The whole session family is now revoked: legitimate refresh and access token both fail.
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {access}"}).status_code == 401
    assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.refresh_reuse_detected")) is not None


def test_refresh_without_cookie_fails(client: TestClient) -> None:
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 401


def test_expired_refresh_token_rejected(api: Api, client: TestClient, db: Session) -> None:
    api.register("gina@example.org")
    api.login("gina@example.org")
    for t in db.scalars(select(RefreshToken)):
        t.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_invalidates_access_and_refresh(api: Api, client: TestClient) -> None:
    api.register("hank@example.org")
    access = api.login("hank@example.org")["access_token"]
    h = {"Authorization": f"Bearer {access}"}
    assert client.get("/api/v1/users/me", headers=h).status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/users/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_sessions_list_and_revoke_other_device(api: Api, make_client) -> None:  # type: ignore[no-untyped-def]
    api.register("ivy@example.org")
    laptop, phone = make_client(), make_client()
    t1 = laptop.post("/api/v1/auth/login", json={"email": "ivy@example.org", "password": DEFAULT_PASSWORD}).json()
    t2 = phone.post("/api/v1/auth/login", json={"email": "ivy@example.org", "password": DEFAULT_PASSWORD}).json()
    h1 = {"Authorization": f"Bearer {t1['access_token']}"}
    h2 = {"Authorization": f"Bearer {t2['access_token']}"}

    sessions = laptop.get("/api/v1/auth/sessions", headers=h1).json()
    assert len(sessions) == 2
    assert sum(s["current"] for s in sessions) == 1
    other = next(s for s in sessions if not s["current"])

    assert laptop.delete(f"/api/v1/auth/sessions/{other['id']}", headers=h1).status_code == 200
    assert phone.get("/api/v1/users/me", headers=h2).status_code == 401
    assert laptop.get("/api/v1/users/me", headers=h1).status_code == 200


def test_cannot_revoke_someone_elses_session(api: Api, make_client) -> None:  # type: ignore[no-untyped-def]
    a, b = make_client(), make_client()
    Api(a).register("j1@example.org")
    Api(a).register("j2@example.org")
    ta = Api(a).login("j1@example.org")["access_token"]
    tb = Api(b).login("j2@example.org")["access_token"]
    b_sessions = b.get("/api/v1/auth/sessions", headers={"Authorization": f"Bearer {tb}"}).json()
    r = a.delete(f"/api/v1/auth/sessions/{b_sessions[0]['id']}", headers={"Authorization": f"Bearer {ta}"})
    assert r.status_code == 404


def test_deactivated_user_loses_access(api: Api, client: TestClient, db: Session) -> None:
    h = api.headers("kim@example.org")
    user = db.scalar(select(User).where(User.email == "kim@example.org"))
    assert user is not None
    user.is_active = False
    db.commit()
    assert client.get("/api/v1/users/me", headers=h).status_code == 401


def test_auth_events_are_audited_without_secrets(api: Api, db: Session) -> None:
    api.register("leo@example.org")
    api.login("leo@example.org")
    logs = db.scalars(select(AuditLog)).all()
    actions = {a.action for a in logs}
    assert {"auth.register", "auth.login"} <= actions
    for a in logs:
        assert DEFAULT_PASSWORD not in str(a.details)
