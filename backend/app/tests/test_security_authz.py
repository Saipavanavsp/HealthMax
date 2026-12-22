"""Phase 7: server-side authorization matrix through direct API calls (never through the UI).

* Every GET endpoint that takes ``patient_id`` is discovered from the OpenAPI document and called by a stranger
  patient, a stranger caregiver, an administrator, a caregiver whose access was revoked, and (positive control)
  a caregiver with access.
* Resource-id endpoints (documents, reports, workflow runs, approvals, notifications, fall-like events) are called
  with ids that belong to someone else.
* Role escalation, professional verification, and forwarded-header spoofing.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.main import app
from app.models.user import ProfessionalProfile, VerificationStatus
from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api
from app.tests.pdf_fixtures import make_pdf

DENIED = {401, 403, 404}
DEFAULT_QUERY = {"metric": "heart_rate", "days": 7, "metric_type": "heart_rate"}


def _auth(api: Api, email: str, role: str = "patient") -> tuple[dict[str, str], dict[str, Any]]:
    u = api.register(email, role)
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}, u


def _grant(client: TestClient, patient_h: dict[str, str], email: str, role: str) -> str:
    r = client.post("/api/v1/users/me/care-team", headers=patient_h, json={"email": email, "relationship_type": role})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _patient_scoped_gets() -> list[tuple[str, dict[str, Any]]]:
    out = []
    for path, ops in app.openapi()["paths"].items():
        op = ops.get("get")
        if not op or "{" in path:
            continue
        params = {p["name"]: p for p in op.get("parameters", []) if p.get("in") == "query"}
        if "patient_id" not in params:
            continue
        query = {k: v for k, v in DEFAULT_QUERY.items() if k in params}
        out.append((path, query))
    return sorted(out)


@pytest.fixture
def world(api: Api, client: TestClient, db: Session) -> dict[str, Any]:
    ph, patient = _auth(api, "victim@example.org")
    client.patch("/api/v1/users/me", headers=ph, json={"patient_profile": {"consent_ai_processing": True}})
    assert client.post("/api/v1/health/simulate", headers=ph, json={"days": 14, "seed": 4}).status_code == 201
    cg_h, _ = _auth(api, "carer@example.org", "caregiver")
    _grant(client, ph, "carer@example.org", "caregiver")
    gone_h, _ = _auth(api, "former@example.org", "caregiver")
    rel = _grant(client, ph, "former@example.org", "caregiver")
    assert client.delete(f"/api/v1/users/me/care-team/{rel}", headers=ph).status_code == 200
    other_h, _ = _auth(api, "attacker@example.org")
    stranger_cg_h, _ = _auth(api, "stranger-carer@example.org", "caregiver")
    create_admin(db, email="admin@example.org", password=DEFAULT_PASSWORD, full_name="Admin")
    admin_h = {"Authorization": f"Bearer {api.login('admin@example.org')['access_token']}"}
    return {
        "pid": patient["id"],
        "ph": ph,
        "cg": cg_h,
        "gone": gone_h,
        "other": other_h,
        "stranger_cg": stranger_cg_h,
        "admin": admin_h,
    }


def test_every_patient_scoped_endpoint_enforces_access(client: TestClient, world: dict[str, Any]) -> None:
    endpoints = _patient_scoped_gets()
    assert len(endpoints) >= 10, endpoints  # the discovery must find the patient-scoped API
    failures = []
    for path, query in endpoints:
        q = {**query, "patient_id": world["pid"]}
        ok = client.get(path, headers=world["cg"], params=q).status_code
        if ok != 200:
            failures.append(f"positive control {path} -> {ok}")
        for who in ("other", "stranger_cg", "admin", "gone"):
            r = client.get(path, headers=world[who], params=q)
            if r.status_code in DENIED:
                continue
            # A 200 is acceptable only if it reveals nothing (an empty list), never the patient's records.
            body = r.json() if r.status_code == 200 else None
            records = body if isinstance(body, list) else (body or {}).get("items") if isinstance(body, dict) else None
            if r.status_code == 200 and records == []:
                continue
            failures.append(
                f"{who} {path} -> {r.status_code} ({len(records) if isinstance(records, list) else 'data'})"
            )
    assert not failures, "\n".join(failures)


def test_caregivers_cannot_write_and_patients_cannot_write_for_others(
    client: TestClient, world: dict[str, Any]
) -> None:
    body = {"metric_type": "heart_rate", "value": 70, "measured_at": datetime.now(UTC).isoformat()}
    for who in ("cg", "other", "admin", "gone"):
        r = client.post(
            "/api/v1/health/measurements", headers=world[who], params={"patient_id": world["pid"]}, json=body
        )
        assert r.status_code in DENIED, (who, r.status_code)
        r = client.put(
            "/api/v1/health/thresholds",
            headers=world[who],
            params={"patient_id": world["pid"]},
            json={"metric_type": "heart_rate", "low": 1, "high": 300},
        )
        assert r.status_code in DENIED, (who, r.status_code)
        r = client.delete(
            "/api/v1/health/thresholds/heart_rate", headers=world[who], params={"patient_id": world["pid"]}
        )
        assert r.status_code in DENIED, (who, r.status_code)


def test_resource_ids_belonging_to_someone_else(client: TestClient, world: dict[str, Any]) -> None:
    ph = world["ph"]
    doc = client.post(
        "/api/v1/documents/upload",
        headers=ph,
        files={"file": ("a.pdf", make_pdf(), "application/pdf")},
        data={"title": "Private letter", "category": "medical_report"},
    ).json()
    run = client.post(
        "/api/v1/agents/run", headers=ph, json={"request": "How has my heart rate been this week?"}
    ).json()
    report_run = client.post("/api/v1/agents/run", headers=ph, json={"task": "report"}).json()
    report_id = report_run["approval"]["report_id"]
    note = client.get("/api/v1/notifications", headers=ph).json()["items"][0]
    for who in ("other", "stranger_cg", "admin", "gone"):
        h = world[who]
        for method, path in (
            ("GET", f"/api/v1/documents/{doc['id']}"),
            ("GET", f"/api/v1/documents/{doc['id']}/download"),
            ("GET", f"/api/v1/documents/{doc['id']}/file"),
            ("GET", f"/api/v1/documents/{doc['id']}/pages/1"),
            ("DELETE", f"/api/v1/documents/{doc['id']}"),
            ("GET", f"/api/v1/agents/runs/{run['id']}"),
            ("GET", f"/api/v1/agents/runs/{run['id']}/trace"),
            ("GET", f"/api/v1/agents/runs/{run['id']}/status"),
            ("POST", f"/api/v1/agents/runs/{run['id']}/cancel"),
            ("GET", f"/api/v1/agents/reports/{report_id}"),
            ("GET", f"/api/v1/agents/reports/{report_id}/export"),
            ("POST", f"/api/v1/agents/runs/{report_run['id']}/reject"),
            ("POST", f"/api/v1/notifications/{note['id']}/read"),
        ):
            r = client.request(method, path, headers=h, json={} if method == "POST" else None)
            assert r.status_code in DENIED, (who, method, path, r.status_code)
        r = client.post(
            f"/api/v1/agents/runs/{report_run['id']}/approve",
            headers=h,
            json={"data_hash": report_run["approval"]["data_hash"]},
        )
        assert r.status_code in DENIED, (who, "approve", r.status_code)
    # The owner still can (the denials above were authorization, not broken endpoints).
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=ph).status_code == 200
    assert client.get(f"/api/v1/agents/reports/{report_id}", headers=ph).status_code == 200


def test_patient_filtered_lists_hide_existing_records_from_others(client: TestClient, world: dict[str, Any]) -> None:
    """Phase 9.3: list endpoints that accept ``patient_id`` and return 200 must stay empty for outsiders WHEN the
    patient really has records (the report list selects by ``patient_id`` in SQL and filters with ``can_view``)."""
    ph, pid = world["ph"], world["pid"]
    # Give the owner a notification regardless of the simulated values or the date of the run.
    reading = client.post(
        "/api/v1/health/measurements",
        headers=ph,
        json={"metric_type": "heart_rate", "value": 135, "measured_at": datetime.now(UTC).isoformat()},
    )
    assert reading.status_code == 201
    client.post("/api/v1/agents/run", headers=ph, json={"request": "How has my heart rate been this week?"})
    report_run = client.post("/api/v1/agents/run", headers=ph, json={"task": "report"}).json()
    assert report_run["approval"]["report_id"]
    owner = {
        path: client.get(path, headers=ph, params={"patient_id": pid}).json()
        for path in ("/api/v1/agents/reports", "/api/v1/agents/runs", "/api/v1/notifications")
    }
    assert all(body["total"] >= 1 for body in owner.values()), owner  # the records exist
    for who in ("other", "stranger_cg", "admin", "gone"):
        for path in owner:
            r = client.get(path, headers=world[who], params={"patient_id": pid})
            if r.status_code in DENIED:
                continue
            body = r.json()
            assert r.status_code == 200 and body["items"] == [] and body["total"] == 0, (who, path, body)


def test_documents_and_answers_never_cross_users(client: TestClient, world: dict[str, Any]) -> None:
    client.post(
        "/api/v1/documents/upload",
        headers=world["ph"],
        files={"file": ("a.pdf", make_pdf(), "application/pdf")},
        data={"title": "Victim letter", "category": "medical_report"},
    )
    other = world["other"]
    assert client.get("/api/v1/documents", headers=other).json()["total"] == 0
    s = client.post("/api/v1/rag/search", headers=other, json={"query": "resting heart rate typical", "scope": "all"})
    assert s.status_code == 200 and s.json()["results"] == []
    r = client.post(
        "/api/v1/rag/query", headers=other, json={"question": "What heart rate was typical?", "scope": "all"}
    )
    assert r.status_code == 200 and r.json()["sources"] == []
    r = client.post(
        "/api/v1/rag/query",
        headers=other,
        json={"question": "What heart rate was typical?", "scope": "patient", "patient_id": world["pid"]},
    )
    assert r.status_code in DENIED


def test_role_escalation_is_impossible(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "climber@example.org")
    r = client.patch("/api/v1/users/me", headers=h, json={"role": "admin", "is_active": True})
    assert client.get("/api/v1/users/me", headers=h).json()["role"] == "patient", r.text
    assert client.get("/api/v1/admin/users", headers=h).status_code == 403
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "x@example.org", "password": DEFAULT_PASSWORD, "full_name": "X", "role": "admin"},
    )
    assert r.status_code == 422


def test_unverified_professionals_do_not_get_write_access_when_required(
    api: Api, client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ph, patient = _auth(api, "pv@example.org")
    doc_h, doc = _auth(api, "self-claimed@example.org", "healthcare_professional")
    _grant(client, ph, "self-claimed@example.org", "healthcare_professional")
    body = {"metric_type": "heart_rate", "value": 70, "measured_at": datetime.now(UTC).isoformat()}
    monkeypatch.setattr(get_settings(), "require_verified_professionals", True)
    r = client.post("/api/v1/health/measurements", headers=doc_h, params={"patient_id": patient["id"]}, json=body)
    assert r.status_code in DENIED
    assert client.get("/api/v1/health/overview", headers=doc_h, params={"patient_id": patient["id"]}).status_code == 200
    prof = db.get(ProfessionalProfile, uuid.UUID(doc["id"]))
    assert prof is not None
    prof.verification_status = VerificationStatus.VERIFIED
    db.commit()
    r = client.post("/api/v1/health/measurements", headers=doc_h, params={"patient_id": patient["id"]}, json=body)
    assert r.status_code == 201, r.text


def test_forwarded_for_header_is_not_trusted_by_default(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, pinned_rate_limit_clock: None
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth_requests", 3)
    codes = [
        client.post(
            "/api/v1/auth/login",
            json={"email": "n@example.org", "password": "wrong-password-1"},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        ).status_code
        for i in range(5)
    ]
    assert 429 in codes, codes


def test_trusted_proxy_uses_the_hop_it_appended(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.rate_limit import client_ip

    class Req:
        def __init__(self, xff: str) -> None:
            self.headers = {"x-forwarded-for": xff}
            self.client = type("C", (), {"host": "10.0.0.5"})()

    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)
    assert client_ip(Req("203.0.113.9, 198.51.100.7")) == "198.51.100.7"  # spoofed left entry ignored
    assert client_ip(Req("198.51.100.7")) == "198.51.100.7"
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 2)
    assert client_ip(Req("203.0.113.9, 198.51.100.7, 10.0.0.2")) == "198.51.100.7"
    assert client_ip(Req("198.51.100.7")) == "10.0.0.5"  # fewer hops than configured: fall back to the peer


def test_expired_access_token_and_old_password_sessions(api: Api, client: TestClient) -> None:
    import jwt

    _, me = _auth(api, "exp@example.org")
    s = get_settings()
    old = jwt.encode(
        {
            "sub": me["id"],
            "sid": str(uuid.uuid4()),
            "type": "access",
            "iss": s.jwt_issuer,
            "role": "patient",
            "iat": datetime.now(UTC) - timedelta(hours=2),
            "exp": datetime.now(UTC) - timedelta(hours=1),
        },
        s.jwt_secret_key,
        algorithm=s.jwt_algorithm,
    )
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    forged_admin = jwt.encode(
        {
            "sub": me["id"],
            "sid": str(uuid.uuid4()),
            "type": "access",
            "iss": s.jwt_issuer,
            "role": "admin",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        s.jwt_secret_key,
        algorithm=s.jwt_algorithm,
    )
    # Even a correctly signed token is useless without a live server-side session.
    assert client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {forged_admin}"}).status_code == 401


def test_production_configuration_guard() -> None:
    from pydantic import ValidationError

    from app.core.config import Settings

    base = {"jwt_secret_key": "x" * 48, "cookie_secure": True, "cors_origins": "https://app.example.org"}
    with pytest.raises(ValidationError) as e:
        Settings(environment="production", **base)  # type: ignore[arg-type]
    msg = str(e.value)
    assert "REQUIRE_VERIFIED_PROFESSIONALS must be true" in msg and "REDIS_URL must be set" in msg
    assert "ALLOWED_HOSTS must list" in msg and "METRICS_TOKEN must be set" in msg  # Phase 9
    ok = Settings(
        environment="production",
        require_verified_professionals=True,  # type: ignore[arg-type]
        redis_url="rediss://:pw@redis.example.org:6380/0",
        # Explicit: never inherit the test process's DATABASE_URL (CI's placeholder password is rightly refused).
        database_url="postgresql+psycopg://healthmax_app:synthetic-db-pw-8Wm@db.internal/healthmax",  # gitleaks:allow
        allowed_hosts="api.example.org",
        metrics_token="m" * 32,  # type: ignore[arg-type]
        require_email_verification=True,  # P7-10
        mail_backend="smtp",
        smtp_host="smtp.provider.invalid",
        app_public_url="https://app.example.org",
        **base,
    )
    assert ok.is_production
    import app.main as main_mod

    original = main_mod.get_settings
    try:
        main_mod.get_settings = lambda: ok  # type: ignore[assignment]
        prod_app = main_mod.create_app()
    finally:
        main_mod.get_settings = original  # type: ignore[assignment]
    paths = {getattr(r, "path", "") for r in prod_app.routes}
    assert "/docs" not in paths and "/openapi.json" not in paths and "/redoc" not in paths
