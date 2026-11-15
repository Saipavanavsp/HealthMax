"""Role-based access control and patient data access policy."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api


def _admin_headers(api: Api, db: Session) -> dict[str, str]:
    create_admin(db, email="admin@example.org", password=DEFAULT_PASSWORD, full_name="Admin")
    return {"Authorization": f"Bearer {api.login('admin@example.org')['access_token']}"}


def test_non_admin_roles_cannot_use_admin_api(api: Api, client: TestClient) -> None:
    for i, role in enumerate(["patient", "caregiver", "healthcare_professional"]):
        h = api.headers(f"user{i}@example.org", role)
        for path in ("/api/v1/admin/users", "/api/v1/admin/audit-logs", "/api/v1/admin/stats"):
            r = client.get(path, headers=h)
            assert r.status_code == 403, (role, path)
            assert r.json()["error"]["code"] == "forbidden"


def test_admin_can_list_users_and_audit_logs(api: Api, client: TestClient, db: Session) -> None:
    api.register("p1@example.org")
    api.register("c1@example.org", "caregiver")
    h = _admin_headers(api, db)
    users = client.get("/api/v1/admin/users", headers=h, params={"role": "caregiver"}).json()
    assert users["total"] == 1 and users["items"][0]["email"] == "c1@example.org"
    page = client.get("/api/v1/admin/users", headers=h, params={"page_size": 1, "page": 2}).json()
    assert page["page"] == 2 and len(page["items"]) == 1 and page["total"] == 3
    logs = client.get("/api/v1/admin/audit-logs", headers=h, params={"action": "auth.register"}).json()
    assert logs["total"] == 2
    stats = client.get("/api/v1/admin/stats", headers=h).json()
    assert stats["users_by_role"]["patient"] == 1 and stats["users_by_role"]["admin"] == 1


def test_admin_verifies_professional(api: Api, client: TestClient, db: Session) -> None:
    pro = api.register("pro@example.org", "healthcare_professional")
    h = _admin_headers(api, db)
    r = client.patch(f"/api/v1/admin/users/{pro['id']}", headers=h, json={"verification_status": "verified"})
    assert r.status_code == 200
    assert r.json()["professional_profile"]["verification_status"] == "verified"
    assert r.json()["professional_profile"]["verified_at"] is not None


def test_admin_deactivation_revokes_sessions(api: Api, client: TestClient, make_client, db: Session) -> None:  # type: ignore[no-untyped-def]
    victim_client = make_client()
    v = Api(victim_client)
    user = v.register("bad@example.org")
    vh = {"Authorization": f"Bearer {v.login('bad@example.org')['access_token']}"}
    h = _admin_headers(api, db)
    assert client.patch(f"/api/v1/admin/users/{user['id']}", headers=h, json={"is_active": False}).status_code == 200
    assert victim_client.get("/api/v1/users/me", headers=vh).status_code == 401
    assert victim_client.post("/api/v1/auth/refresh").status_code == 401


def test_admin_cannot_deactivate_self(api: Api, client: TestClient, db: Session) -> None:
    h = _admin_headers(api, db)
    me = client.get("/api/v1/users/me", headers=h).json()
    assert client.patch(f"/api/v1/admin/users/{me['id']}", headers=h, json={"is_active": False}).status_code == 409


# ----------------------------------------------------------------- care relationships


def _setup_patient_and_members(make_client):  # type: ignore[no-untyped-def]
    pc, cc, oc = make_client(), make_client(), make_client()
    patient = Api(pc).register("pat@example.org")
    Api(cc).register("cg@example.org", "caregiver")
    Api(oc).register("other@example.org", "caregiver")
    ph = {"Authorization": f"Bearer {Api(pc).login('pat@example.org')['access_token']}"}
    ch = {"Authorization": f"Bearer {Api(cc).login('cg@example.org')['access_token']}"}
    oh = {"Authorization": f"Bearer {Api(oc).login('other@example.org')['access_token']}"}
    return pc, patient, ph, cc, ch, oc, oh


def test_caregiver_access_requires_patient_grant(make_client) -> None:  # type: ignore[no-untyped-def]
    pc, patient, ph, cc, ch, oc, oh = _setup_patient_and_members(make_client)
    url = f"/api/v1/patients/{patient['id']}"

    assert cc.get(url, headers=ch).status_code == 404  # no grant yet: existence not leaked

    r = pc.post(
        "/api/v1/users/me/care-team", headers=ph, json={"email": "cg@example.org", "relationship_type": "caregiver"}
    )
    assert r.status_code == 201, r.text
    rel_id = r.json()["id"]

    assert cc.get(url, headers=ch).status_code == 200
    assert oc.get(url, headers=oh).status_code == 404  # unrelated caregiver still blocked
    assert pc.get(url, headers=ph).status_code == 200  # patient sees self

    # Caregiver sees the patient in their care team list.
    team = cc.get("/api/v1/users/me/care-team", headers=ch).json()
    assert team[0]["patient"]["id"] == patient["id"]

    assert pc.delete(f"/api/v1/users/me/care-team/{rel_id}", headers=ph).status_code == 200
    assert cc.get(url, headers=ch).status_code == 404


def test_relationship_type_must_match_role(make_client) -> None:  # type: ignore[no-untyped-def]
    pc, _, ph, *_ = _setup_patient_and_members(make_client)
    r = pc.post(
        "/api/v1/users/me/care-team",
        headers=ph,
        json={"email": "cg@example.org", "relationship_type": "healthcare_professional"},
    )
    assert r.status_code == 404


def test_only_patients_can_grant_access(make_client) -> None:  # type: ignore[no-untyped-def]
    _, _, _, cc, ch, _, _ = _setup_patient_and_members(make_client)
    r = cc.post(
        "/api/v1/users/me/care-team", headers=ch, json={"email": "other@example.org", "relationship_type": "caregiver"}
    )
    assert r.status_code == 403


def test_patient_cannot_view_other_patient(api: Api, make_client) -> None:  # type: ignore[no-untyped-def]
    a, b = make_client(), make_client()
    pa = Api(a).register("pa@example.org")
    Api(b).register("pb@example.org")
    hb = {"Authorization": f"Bearer {Api(b).login('pb@example.org')['access_token']}"}
    assert b.get(f"/api/v1/patients/{pa['id']}", headers=hb).status_code == 403


def test_duplicate_grant_conflicts(make_client) -> None:  # type: ignore[no-untyped-def]
    pc, _, ph, *_ = _setup_patient_and_members(make_client)
    body = {"email": "cg@example.org", "relationship_type": "caregiver"}
    assert pc.post("/api/v1/users/me/care-team", headers=ph, json=body).status_code == 201
    assert pc.post("/api/v1/users/me/care-team", headers=ph, json=body).status_code == 409
