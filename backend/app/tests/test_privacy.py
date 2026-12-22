"""Phase 7 privacy checks: the log scanner detects what it should, and the app's own logs, audit records and
traces carry no secrets, identity fields, document text or prompts."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog
from app.models.agents import AgentRunEvent, AgentToolExecution
from app.security.log_scan import scan
from app.tests.conftest import DEFAULT_PASSWORD, Api, mask_ids_and_times
from app.tests.pdf_fixtures import make_pdf


def test_scanner_detects_sensitive_patterns() -> None:
    sample = "\n".join(
        [
            'login password="Correct-Horse-42"',
            # public example JWT, not signed with any project key (Phase 7 Stage 9, false positive F1)
            "Authorization: Bearer "
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnopq",  # gitleaks:allow
            "cookie hm_refresh=abcdefghijklmnopqrstuvwxyz",
            "user someone@example.org signed in",
            "prompt SOURCE FACTS: ...",
            "page text: a resting heart rate between 55 and 85 was typical",
            'reading {"value": 142}',
            "http.request path=/api/v1/health/measurements?patient_id=x",
        ]
    )
    hits = scan(sample)
    assert all(hits[k] for k in hits), {k: len(v) for k, v in hits.items()}
    assert scan("user deleted-abc@deleted.invalid")["e-mail address"] == []


def test_app_logs_audit_and_traces_carry_no_secrets_or_content(
    api: Api, client: TestClient, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    from app.rag import llm as llm_mod

    llm_mod.set_fake_responder(
        lambda p: (
            "SOURCE FACTS:\n- A resting heart rate between 55 and 85 beats per minute "
            "was considered typical in the programme [S1]\nEXPLANATION:\nTypical band."
        )
    )
    from app.core.logging import configure_logging

    configure_logging("DEBUG", json=False)  # an operator turning on debug logging must still not leak content
    caplog.set_level(logging.DEBUG)
    try:
        email = "privacy-subject@example.org"
        api.register(email)
        tok = api.login(email)["access_token"]
        h = {"Authorization": f"Bearer {tok}"}
        client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True}})
        client.post(
            "/api/v1/health/measurements",
            headers=h,
            json={"metric_type": "heart_rate", "value": 142, "measured_at": "2026-11-14T08:00:00Z"},
        )
        client.post(
            "/api/v1/documents/upload",
            headers=h,
            files={"file": ("a.pdf", make_pdf(), "application/pdf")},
            data={"title": "Private letter", "category": "medical_report"},
        )
        client.post("/api/v1/rag/query", headers=h, json={"question": "What resting heart rate was typical?"})
        client.post("/api/v1/agents/run", headers=h, json={"request": "What does my letter say about heart rate?"})
        client.post("/api/v1/auth/login", json={"email": email, "password": "Wrong-Password-99"})
    finally:
        llm_mod.set_fake_responder(lambda prompt: "INSUFFICIENT_EVIDENCE")
        configure_logging("WARNING", json=False)  # the test suite's level (conftest LOG_LEVEL)

    logs = "\n".join(r.getMessage() + " " + json.dumps(getattr(r, "__dict__", {}), default=str) for r in caplog.records)
    hits = scan(logs)
    leaked = {k: v[:3] for k, v in hits.items() if v and k != "query string"}
    assert not leaked, leaked
    assert tok not in logs and DEFAULT_PASSWORD not in logs and "Wrong-Password-99" not in logs

    stored: list[Any] = [a.details for a in db.scalars(select(AuditLog))]
    stored += [e.detail for e in db.scalars(select(AgentRunEvent))]
    stored += [[t.arguments, t.result_summary] for t in db.scalars(select(AgentToolExecution))]
    dump = json.dumps(stored, default=str)
    hits = scan(dump)
    leaked = {k: v[:3] for k, v in hits.items() if v}
    assert not leaked, leaked
    assert email not in dump and "142" not in mask_ids_and_times(dump)  # ids/times masked: random digit runs
