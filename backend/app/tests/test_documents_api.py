"""API tests: document upload/processing/access and grounded RAG answers (scripted LLM, hash embeddings)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("pdfplumber", reason="pdfplumber unavailable in this environment")

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditLog, ChunkEmbedding, Document, DocumentChunk, RagQuery, Role, User, VerificationStatus
from app.rag import llm as llm_mod
from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api
from app.tests.pdf_fixtures import make_blank_pdf, make_pdf

D = "/api/v1/documents"
GOOD_ANSWER = """SOURCE FACTS:
- A resting heart rate between 55 and 85 beats per minute was considered typical in the programme [S1]
EXPLANATION:
In this programme a heart rate in that band was treated as normal."""


@pytest.fixture(autouse=True)
def _scripted_llm() -> Iterator[None]:
    llm_mod.set_fake_responder(lambda prompt: GOOD_ANSWER)
    yield
    llm_mod.set_fake_responder(lambda prompt: "INSUFFICIENT_EVIDENCE")


def _auth(api: Api, email: str, role: str = "patient", consent: bool = True) -> tuple[dict[str, str], dict[str, Any]]:
    user = api.register(email, role)
    h = {"Authorization": f"Bearer {api.login(email)['access_token']}"}
    if role == "patient" and consent:
        r = api.client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True}})
        assert r.status_code == 200
    return h, user


def _upload(client: TestClient, h: dict[str, str], data: bytes | None = None, **form: Any):  # type: ignore[no-untyped-def]
    fields = {"title": "Zentara Test Protocol", "category": "guideline", "visibility": "private", **form}
    return client.post(
        f"{D}/upload",
        headers=h,
        files={"file": ("zentara.pdf", data or make_pdf(), "application/pdf")},
        data={k: str(v) for k, v in fields.items() if v is not None},
    )


def _ask(
    client: TestClient,
    h: dict[str, str],
    question: str = "What resting heart rate was considered typical?",
    **body: Any,
) -> dict[str, Any]:
    r = client.post("/api/v1/rag/query", headers=h, json={"question": question, **body})
    assert r.status_code == 200, r.text
    return r.json()


def _admin(api: Api, db: Session) -> dict[str, str]:
    create_admin(db, email="admin@example.org", password=DEFAULT_PASSWORD, full_name="Admin")
    return {"Authorization": f"Bearer {api.login('admin@example.org')['access_token']}"}


# ------------------------------------------------------------------ upload / processing / access


def test_private_upload_is_processed_with_pages_and_tables(api: Api, client: TestClient, db: Session) -> None:
    h, patient = _auth(api, "p@example.org")
    r = _upload(client, h)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "completed" and doc["page_count"] == 2 and doc["table_count"] == 1
    assert doc["visibility"] == "private" and doc["patient_id"] == patient["id"]
    assert doc["embedding_model"] == "hash-384" and doc["chunk_count"] >= 3
    doc_id = uuid.UUID(doc["id"])
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all()
    assert {c.page for c in chunks} == {1, 2} and any(c.kind == "table" for c in chunks)
    vectors = db.scalars(select(ChunkEmbedding).where(ChunkEmbedding.document_id == doc_id)).all()
    assert len(vectors) == len(chunks) and all(v.dim == 384 and len(v.embedding) == 384 for v in vectors)
    # duplicate upload in the same place is rejected
    assert _upload(client, h).status_code == 409
    listed = client.get(D, headers=h).json()
    assert listed["total"] == 1


def test_upload_rejections(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    bad = client.post(
        f"{D}/upload",
        headers=h,
        files={"file": ("x.pdf", b"not a pdf", "application/pdf")},
        data={"title": "x", "category": "guideline"},
    )
    assert bad.status_code == 400 and "not a PDF" in bad.json()["error"]["message"]
    blank = _upload(client, h, make_blank_pdf())
    assert blank.status_code == 201 and blank.json()["status"] == "failed"
    status = client.get(f"{D}/{blank.json()['id']}/status", headers=h).json()
    assert status["job"] == "failed" and status["error_code"] == "invalid_pdf"
    assert "No text could be found" in status["error"]


def test_private_upload_requires_ai_consent(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org", consent=False)
    r = _upload(client, h)
    assert r.status_code == 403 and "consent" in r.json()["error"]["message"]


def test_library_upload_permissions(api: Api, client: TestClient, db: Session) -> None:
    ph, _ = _auth(api, "p@example.org")
    assert _upload(client, ph, visibility="library").status_code == 403
    dh, doc_user = _auth(api, "doc@example.org", "healthcare_professional")
    assert _upload(client, dh, visibility="library").status_code == 403  # unverified professional
    user = db.get(User, __import__("uuid").UUID(doc_user["id"]))
    assert user is not None and user.professional_profile is not None and user.role is Role.PROFESSIONAL
    user.professional_profile.verification_status = VerificationStatus.VERIFIED
    db.commit()
    assert _upload(client, dh, visibility="library", source_note="Fictional test publisher, 2026").status_code == 201
    ah = _admin(api, db)
    r = _upload(
        client,
        ah,
        make_pdf(pages=["Another library document about hydration and sleep schedules."]),
        visibility="library",
        category="medical_report",
    )
    assert r.status_code == 400 and "medical reports" in r.json()["error"]["message"]


def test_private_documents_follow_care_relationships(api: Api, client: TestClient, db: Session) -> None:
    ph, patient = _auth(api, "pat@example.org")
    ch, _ = _auth(api, "cg@example.org", "caregiver")
    oh, _ = _auth(api, "other@example.org", "caregiver")
    doc = _upload(client, ph).json()
    ah = _admin(api, db)
    assert client.get(f"{D}/{doc['id']}", headers=ch).status_code == 404  # no relationship yet
    client.post(
        "/api/v1/users/me/care-team", headers=ph, json={"email": "cg@example.org", "relationship_type": "caregiver"}
    )
    assert client.get(f"{D}/{doc['id']}", headers=ch).status_code == 200
    assert client.get(f"{D}/{doc['id']}", headers=oh).status_code == 404
    assert client.get(f"{D}/{doc['id']}", headers=ah).status_code == 404  # admins never see private records
    # caregiver can ask about the patient's documents, an unrelated caregiver cannot
    ans = _ask(client, ch, patient_id=patient["id"])
    assert ans["mode"] == "generated" and ans["sources"][0]["document_id"] == doc["id"]
    r = client.post("/api/v1/rag/query", headers=oh, json={"question": "heart rate?", "patient_id": patient["id"]})
    assert r.status_code == 404
    # caregiver cannot delete the patient's document
    assert client.delete(f"{D}/{doc['id']}", headers=ch).status_code == 403


def test_download_and_delete(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _auth(api, "p@example.org")
    doc = _upload(client, h).json()
    link = client.get(f"{D}/{doc['id']}/download", headers=h).json()
    assert link["url"].endswith(f"/documents/{doc['id']}/file") and link["expires_in_seconds"] is None
    f = client.get(f"{D}/{doc['id']}/file", headers=h)
    assert f.status_code == 200 and f.content.startswith(b"%PDF") and "attachment" in f.headers["content-disposition"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "document.download")) is not None
    assert client.delete(f"{D}/{doc['id']}", headers=h).status_code == 200
    assert db.scalars(select(DocumentChunk)).all() == []
    assert client.get(f"{D}/{doc['id']}/file", headers=h).status_code == 404


# ------------------------------------------------------------------ RAG answers


def test_generated_answer_has_verified_citations(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    doc = _upload(client, h).json()
    ans = _ask(client, h)
    assert ans["mode"] == "generated"
    assert ans["facts"][0]["citations"] == ["S1"] and "55 and 85" in ans["facts"][0]["text"]
    src = ans["sources"][0]
    assert src["id"] == "S1" and src["document_id"] == doc["id"] and src["page"] == 1
    assert "55 and 85" in src["quote"] and src["quote"] in src["text"]
    assert ans["explanation"] and ans["model"]["provider"] == "fake" and ans["usage"]["total_tokens"] > 0
    assert "not medical advice" in ans["notice"]
    hist = client.get("/api/v1/rag/history", headers=h).json()
    assert hist["total"] == 1 and client.get(f"/api/v1/rag/history/{ans['id']}", headers=h).json()["id"] == ans["id"]


def test_hallucinated_content_is_removed_and_reported(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    _upload(client, h)
    llm_mod.set_fake_responder(
        lambda p: GOOD_ANSWER.replace(
            "EXPLANATION:",
            "- Doctors recommend 200 mg of aspirin daily [S1]\n- Walking prevents all disease [S9]\nEXPLANATION:",
        )
    )
    ans = _ask(client, h)
    assert ans["mode"] == "generated" and len(ans["facts"]) == 1
    removed = {r["text"]: r["reason"] for r in ans["unsupported_removed"]}
    assert any("200" in reason for reason in removed.values())
    assert any("no valid citation" in reason for reason in removed.values())
    assert all(s["id"] == "S1" for s in ans["sources"])  # only cited, real sources are listed


def test_insufficient_evidence_when_model_cannot_support(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    _upload(client, h)
    llm_mod.set_fake_responder(lambda p: "SOURCE FACTS:\n- The capital of France is Paris [S1]")
    ans = _ask(client, h)
    assert ans["mode"] == "insufficient_evidence" and ans["facts"] == [] and ans["sources"] == []
    assert ans["explanation"] is None and "could be verified" in ans["notice"]


def test_insufficient_evidence_when_nothing_relevant_is_retrieved(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    calls: list[str] = []
    llm_mod.set_fake_responder(lambda p: calls.append(p) or GOOD_ANSWER)
    ans = _ask(client, h, "What is the boiling point of mercury?")  # no documents at all
    assert ans["mode"] == "insufficient_evidence" and calls == []  # the LLM is not even called
    assert "relevant enough" in ans["notice"]


def test_llm_failure_falls_back_to_quotes(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    _upload(client, h)

    def boom(_p: str) -> str:
        raise TimeoutError("model timed out")

    llm_mod.set_fake_responder(boom)
    ans = _ask(client, h)
    assert ans["mode"] == "extractive" and ans["facts"] and ans["explanation"] is None
    assert ans["facts"][0]["text"] in ans["sources"][0]["text"]  # verbatim
    assert "did not respond" in ans["notice"]


def test_repeated_llm_failures_open_the_circuit(api: Api, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Phase 9 (A-14): after N failures the LLM is not called until the cool-down; answers stay quote-only."""
    from app.core import metrics
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "agent_circuit_failures", 2)
    monkeypatch.setattr(get_settings(), "agent_circuit_cooldown_seconds", 3600)
    h, _ = _auth(api, "p@example.org")
    _upload(client, h)
    calls: list[str] = []

    def boom(p: str) -> str:
        calls.append(p)
        raise ConnectionError("model server unreachable")

    llm_mod.set_fake_responder(boom)
    opened_before = metrics.circuit_open.value(component="rag_llm")
    for _ in range(2):
        assert _ask(client, h)["mode"] == "extractive"
    assert len(calls) == 2
    ans = _ask(client, h)  # circuit open: no model call, immediate quote-only answer
    assert len(calls) == 2
    assert ans["mode"] == "extractive" and ans["facts"]
    assert "temporarily unavailable" in ans["notice"]
    assert metrics.circuit_open.value(component="rag_llm") == opened_before + 1


def test_external_provider_not_approved_means_quotes_only(
    api: Api, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, _ = _auth(api, "p@example.org")
    _upload(client, h)
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "anthropic")
    monkeypatch.setattr(s, "llm_external_processing_approved", False)
    ans = _ask(client, h)
    assert ans["mode"] == "extractive" and ans["model"] is None and "not been approved" in ans["notice"]


def test_consent_withdrawn_excludes_private_documents(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    _upload(client, h)
    client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": False}})
    ans = _ask(client, h)
    assert ans["mode"] == "insufficient_evidence" and "consent is off" in ans["notice"]


def test_urgent_question_gets_emergency_notice(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    ans = _ask(client, h, "I have chest pain and my heart rate is 150, what is typical?")
    assert ans["urgent_notice"] and "emergency" in ans["urgent_notice"]


def test_library_scope_and_document_filter(api: Api, client: TestClient, db: Session) -> None:
    ah = _admin(api, db)
    lib = _upload(client, ah, visibility="library").json()
    h, _ = _auth(api, "p@example.org")
    own = _upload(
        client,
        h,
        make_pdf(
            pages=[
                "My own report says my resting heart rate between 55 and 85 beats per "
                "minute was considered typical in the programme."
            ],
            table=None,
        ),
    ).json()
    lib_only = _ask(client, h, scope="library")
    assert {s["document_id"] for s in lib_only["sources"]} == {lib["id"]}
    filtered = _ask(client, h, document_ids=[own["id"]])
    assert {s["document_id"] for s in filtered["sources"]} == {own["id"]}
    assert client.get(D, headers=h, params={"scope": "library"}).json()["total"] == 1


def test_erasure_removes_documents_files_and_questions(api: Api, client: TestClient, db: Session) -> None:
    h, _ = _auth(api, "p@example.org")
    doc = _upload(client, h).json()
    _ask(client, h)
    export = client.get("/api/v1/users/me/export", headers=h).json()
    assert export["documents"][0]["title"] == "Zentara Test Protocol" and export["document_questions"]
    key = db.get(Document, __import__("uuid").UUID(doc["id"])).storage_key  # type: ignore[union-attr]
    client.request("DELETE", "/api/v1/users/me", headers=h, json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"})
    db.expire_all()
    assert db.scalars(select(Document)).all() == [] and db.scalars(select(RagQuery)).all() == []
    from app.storage import get_storage

    with pytest.raises(Exception, match="not found"):
        get_storage().get(key)
