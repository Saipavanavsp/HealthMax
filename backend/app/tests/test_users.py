from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, User
from app.tests.conftest import DEFAULT_PASSWORD, Api


def test_get_and_update_patient_profile(api: Api, client: TestClient) -> None:
    h = api.headers("p@example.org")
    r = client.patch(
        "/api/v1/users/me",
        headers=h,
        json={
            "full_name": "Pat Example",
            "patient_profile": {
                "date_of_birth": "1990-05-01",
                "height_cm": 172.5,
                "timezone": "Asia/Kolkata",
                "consent_ai_processing": True,
            },
        },
    )
    assert r.status_code == 200, r.text
    prof = r.json()["patient_profile"]
    assert r.json()["full_name"] == "Pat Example"
    assert prof["height_cm"] == 172.5 and prof["timezone"] == "Asia/Kolkata" and prof["consent_ai_processing"]


def test_profile_validation(api: Api, client: TestClient) -> None:
    h = api.headers("p@example.org")
    for bad in ({"date_of_birth": "2999-01-01"}, {"height_cm": 5}, {"timezone": "Mars/Base"}):
        r = client.patch("/api/v1/users/me", headers=h, json={"patient_profile": bad})
        assert r.status_code == 422, bad


def test_caregiver_cannot_set_patient_profile(api: Api, client: TestClient) -> None:
    h = api.headers("c@example.org", "caregiver")
    r = client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"height_cm": 170}})
    assert r.status_code == 403


def test_professional_license_change_sets_pending(api: Api, client: TestClient) -> None:
    h = api.headers("d@example.org", "healthcare_professional")
    r = client.patch(
        "/api/v1/users/me",
        headers=h,
        json={"professional_profile": {"specialty": "Cardiology", "license_number": "AB-1234"}},
    )
    assert r.status_code == 200
    assert r.json()["professional_profile"]["verification_status"] == "pending"


def test_profile_audit_records_field_names_not_values(api: Api, client: TestClient, db: Session) -> None:
    h = api.headers("p@example.org")
    client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"date_of_birth": "1980-02-03"}})
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "user.update"))
    assert entry is not None
    assert entry.details == {"fields": ["patient_profile.date_of_birth"]}
    assert "1980" not in str(entry.details)


def test_change_password_signs_out_other_sessions(api: Api, make_client) -> None:  # type: ignore[no-untyped-def]
    api.register("q@example.org")
    a, b = make_client(), make_client()
    ha = {"Authorization": f"Bearer {Api(a).login('q@example.org')['access_token']}"}
    hb = {"Authorization": f"Bearer {Api(b).login('q@example.org')['access_token']}"}
    new_pw = "Another-good-pass-99"

    bad = a.post(
        "/api/v1/users/me/password", headers=ha, json={"current_password": "Wrong-password-1", "new_password": new_pw}
    )
    assert bad.status_code == 400

    r = a.post(
        "/api/v1/users/me/password", headers=ha, json={"current_password": DEFAULT_PASSWORD, "new_password": new_pw}
    )
    assert r.status_code == 200
    assert a.get("/api/v1/users/me", headers=ha).status_code == 200  # current session kept
    assert b.get("/api/v1/users/me", headers=hb).status_code == 401  # other session revoked
    assert Api(b).login("q@example.org", new_pw)


def test_export_contains_user_data(api: Api, client: TestClient) -> None:
    h = api.headers("e@example.org")
    r = client.get("/api/v1/users/me/export", headers=h)
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["user"]["email"] == "e@example.org"
    assert any(e["action"] == "auth.login" for e in data["audit_events"])
    assert "hashed_password" not in r.text


def test_delete_account_erases_pii(api: Api, client: TestClient, db: Session) -> None:
    h = api.headers("gone@example.org")
    r = client.request("DELETE", "/api/v1/users/me", headers=h, json={"password": "nope-nope-123", "confirm": "DELETE"})
    assert r.status_code == 400
    r = client.request(
        "DELETE", "/api/v1/users/me", headers=h, json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"}
    )
    assert r.status_code == 200
    assert client.get("/api/v1/users/me", headers=h).status_code == 401
    assert db.scalar(select(User).where(User.email == "gone@example.org")) is None
    # Email can be reused for a new account.
    api.register("gone@example.org")


def test_dashboard_summary_reflects_db(api: Api, client: TestClient) -> None:
    h = api.headers("dash@example.org")
    s = client.get("/api/v1/dashboard/summary", headers=h).json()
    assert s["user"]["email"] == "dash@example.org"
    assert s["profile_completion"] == 0
    assert set(s["missing_profile_fields"]) == {"date_of_birth", "sex_at_birth", "height_cm"}
    assert s["active_sessions"] == 1
    assert s["recent_security_events"][0]["action"] == "auth.login"

    client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"height_cm": 160}})
    s = client.get("/api/v1/dashboard/summary", headers=h).json()
    assert s["profile_completion"] == 33
