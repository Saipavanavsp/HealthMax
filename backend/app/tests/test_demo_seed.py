"""Phase 3: 20 fictional Synthea-based demo patients and the read-only Demo Host. Everything is fictional."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("pdfplumber", reason="pdfplumber unavailable in this environment")

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.local_only import NotLocalDatabaseError
from app.demo_seed import seed as seed_mod
from app.models import CareRelationship, Document, Measurement, MeasurementSource, ReportLabValue, ReportReview, User
from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api

D = "/api/v1/documents"


@pytest.fixture
def seeded(db: Session) -> Iterator[seed_mod.SeedResult]:
    yield seed_mod.seed(db, password=DEFAULT_PASSWORD)


def _h(api: Api, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}


def _doc_of(db: Session, email: str) -> Document:
    db.expire_all()
    uid = db.scalar(select(User.id).where(User.email == email))
    doc = db.scalar(select(Document).where(Document.patient_id == uid))
    assert doc is not None
    return doc


def test_seed_creates_20_patients_each_with_their_own_records(db: Session, seeded: seed_mod.SeedResult) -> None:
    assert seeded.created_users == 21 and seeded.created_reports == 20 and seeded.linked == 20
    assert set(seeded.scenarios) == {"close", "above", "outside", "missing"}  # every scenario is represented
    patients = db.scalars(select(User).where(User.email.like("demo-patient-%@example.com"))).all()
    assert len(patients) == 20
    for p in patients:
        docs = db.scalars(select(Document).where(Document.patient_id == p.id)).all()
        assert len(docs) == 1
        review = db.get(ReportReview, docs[0].id)
        assert review is not None and review.patient_id == p.id and review.is_demo
        values = db.scalars(select(ReportLabValue).where(ReportLabValue.document_id == docs[0].id)).all()
        assert values and all(v.patient_id == p.id for v in values)
    # Every demo reading belongs to exactly one demo patient and is stored as simulated.
    sources = set(db.scalars(select(Measurement.source)))
    assert sources == {MeasurementSource.SIMULATED}
    ids = {p.id for p in patients}
    assert set(db.scalars(select(Measurement.patient_id))) <= ids


def test_seeding_twice_creates_no_duplicates(db: Session, seeded: seed_mod.SeedResult) -> None:
    counts = [db.scalar(select(func.count()).select_from(m)) for m in (User, Document, Measurement, CareRelationship)]
    again = seed_mod.seed(db, password=DEFAULT_PASSWORD)
    assert (again.created_users, again.created_reports, again.created_readings, again.linked) == (0, 0, 0, 0)
    assert again.duplicate_readings == seeded.created_readings
    db.expire_all()
    assert counts == [
        db.scalar(select(func.count()).select_from(m)) for m in (User, Document, Measurement, CareRelationship)
    ]


def test_seed_refuses_non_local_databases_and_needs_a_password(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEMO_SEED_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="DEMO_SEED_PASSWORD"):
        seed_mod.seed(db)
    monkeypatch.setattr(get_settings(), "database_url", "postgresql+psycopg://u:p@dpg-x.render.com/db")
    with pytest.raises(NotLocalDatabaseError):
        seed_mod.seed(db, password=DEFAULT_PASSWORD)
    assert db.scalar(select(func.count()).select_from(User)) == 0


def test_every_page_is_marked_fictional_and_has_no_range_or_advice() -> None:
    from app.rag.pdf import extract_document

    for p in seed_mod.load_extract()[:3]:
        pages = extract_document(seed_mod.report_pdf(int(p["index"]), p)).pages
        assert pages and all("FICTIONAL DEMO DATA" in pg.text for pg in pages)
        text = " ".join(pg.text for pg in pages).lower()
        for banned in ("diagnosis", "hospital", "dr.", "doctor", "advice", "recommend"):
            assert banned not in text


def test_patient_a_gets_nothing_with_patient_b_ids(api: Api, client: TestClient, db: Session, seeded: Any) -> None:
    ha = _h(api, seed_mod.patient_email(1))
    b_doc = _doc_of(db, seed_mod.patient_email(2))
    b_id = b_doc.patient_id
    for path in (
        f"{D}/{b_doc.id}",
        f"{D}/{b_doc.id}/status",
        f"{D}/{b_doc.id}/download",
        f"{D}/{b_doc.id}/file",
        f"{D}/{b_doc.id}/pages/1",
        f"{D}/{b_doc.id}/pages/1/image",
        f"{D}/{b_doc.id}/lab-review",
    ):
        assert client.get(path, headers=ha).status_code == 404, path
    body = {"collected_at": None, "values": []}
    assert client.put(f"{D}/{b_doc.id}/lab-review", headers=ha, json=body).status_code == 404
    assert client.post(f"{D}/{b_doc.id}/lab-review/extract", headers=ha).status_code == 404
    assert client.post(f"{D}/{b_doc.id}/reindex", headers=ha).status_code == 404
    assert client.delete(f"{D}/{b_doc.id}", headers=ha).status_code == 404
    r = client.get("/api/v1/health/measurements", headers=ha, params={"patient_id": str(b_id)})
    assert r.status_code in (403, 404)
    listed = client.get(D, headers=ha, params={"scope": "patient"}).json()["items"]
    assert [d["patient_id"] for d in listed] == [str(_doc_of(db, seed_mod.patient_email(1)).patient_id)]


def test_same_name_patients_never_mix(api: Api, client: TestClient, db: Session, seeded: Any) -> None:
    assert seed_mod.patient_name(1) == seed_mod.patient_name(11)
    for i in (1, 11):
        email = seed_mod.patient_email(i)
        h = _h(api, email)
        doc = _doc_of(db, email)
        own = {
            round(m.value, 4) for m in db.scalars(select(Measurement).where(Measurement.patient_id == doc.patient_id))
        }
        for c in client.get(f"{D}/{doc.id}/lab-review", headers=h).json()["comparisons"]:
            if c["status"] == "matched":
                assert round(c["device_value"], 4) in own and c["device_source"] == "simulated"


def test_demo_host_views_all_20_read_only_and_nothing_else(
    api: Api, client: TestClient, db: Session, seeded: Any
) -> None:
    hh = _h(api, seed_mod.HOST_EMAIL)
    docs = client.get(D, headers=hh, params={"scope": "patient"}).json()
    assert docs["total"] == 20
    doc = _doc_of(db, seed_mod.patient_email(3))
    view = client.get(f"{D}/{doc.id}/lab-review", headers=hh)
    assert view.status_code == 200 and view.json()["can_confirm"] is False
    assert client.put(f"{D}/{doc.id}/lab-review", headers=hh, json={"values": []}).status_code in (403, 404)
    assert client.delete(f"{D}/{doc.id}", headers=hh).status_code in (403, 404)
    r = client.post(
        "/api/v1/health/measurements",
        headers=hh,
        params={"patient_id": str(doc.patient_id)},
        json={
            "metric_type": "heart_rate",
            "value": 70,
            "measured_at": "2026-01-01T00:00:00Z",
        },
    )
    assert r.status_code in (403, 404)
    # Another (non-demo) patient is never visible to the host, and new users are never linked automatically.
    api.register("someone@example.com", "patient")
    sh = _h(api, "someone@example.com")
    client.patch("/api/v1/users/me", headers=sh, json={"patient_profile": {"consent_ai_processing": True}})
    from app.tests.pdf_fixtures import make_pdf

    up = client.post(
        f"{D}/upload",
        headers=sh,
        files={"file": ("x.pdf", make_pdf(), "application/pdf")},
        data={"title": "Private", "category": "guideline", "visibility": "private"},
    )
    assert client.get(f"{D}/{up.json()['id']}", headers=hh).status_code == 404
    assert client.get(D, headers=hh, params={"scope": "patient"}).json()["total"] == 20


def test_admin_sees_no_demo_health_data(api: Api, client: TestClient, db: Session, seeded: Any) -> None:
    create_admin(db, email="admin@example.com", password=DEFAULT_PASSWORD, full_name="Admin")
    ah = _h(api, "admin@example.com")
    doc = _doc_of(db, seed_mod.patient_email(4))
    for path in (f"{D}/{doc.id}", f"{D}/{doc.id}/lab-review", f"{D}/{doc.id}/pages/1/image", f"{D}/{doc.id}/file"):
        assert client.get(path, headers=ah).status_code == 404, path
    r = client.get("/api/v1/health/measurements", headers=ah, params={"patient_id": str(doc.patient_id)})
    assert r.status_code in (403, 404)
    assert client.get(D, headers=ah, params={"scope": "patient"}).json()["total"] == 0


def test_removing_host_access_works_immediately(api: Api, client: TestClient, db: Session, seeded: Any) -> None:
    hh = _h(api, seed_mod.HOST_EMAIL)
    ph = _h(api, seed_mod.patient_email(5))
    doc = _doc_of(db, seed_mod.patient_email(5))
    assert client.get(f"{D}/{doc.id}/lab-review", headers=hh).status_code == 200
    team = client.get("/api/v1/users/me/care-team", headers=ph).json()
    host_id = str(db.scalar(select(User.id).where(User.email == seed_mod.HOST_EMAIL)))
    rel = next(r for r in team if r["member"]["id"] == host_id)
    assert client.delete(f"/api/v1/users/me/care-team/{rel['id']}", headers=ph).status_code == 200
    assert client.get(f"{D}/{doc.id}/lab-review", headers=hh).status_code == 404  # same token, no re-login
    assert client.get(f"{D}/{doc.id}/pages/1/image", headers=hh).status_code == 404
    assert client.get(D, headers=hh, params={"scope": "patient"}).json()["total"] == 19
