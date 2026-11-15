"""Multi-agent workflow tests through the API: intent routing, parallel agents, tools, safety, bound approvals,
reports and sharing, consent, failures and recovery, idempotency, observability.

Workflows run inline (AGENT_EXECUTION=inline) with the scripted LLM. On PostgreSQL the LangGraph PostgresSaver is
used (the crash/resume test also checks that checkpoints survive a simulated restart) and agents run in parallel.
"""

from __future__ import annotations

import dataclasses
import json
import re
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sklearn.ensemble", reason="scikit-learn unavailable in this environment")

from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableConfig
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import graph as graph_mod
from app.agents import tools
from app.agents.nodes import actions, safety_agent
from app.agents.safety import TREATMENT_NOTICE
from app.core.config import get_settings
from app.core.exceptions import PermissionDeniedError
from app.db.session import get_engine
from app.ml import runtime
from app.models import AuditLog
from app.models.agents import AgentApproval, AgentMemory, AgentReport, AgentRun
from app.rag import llm as llm_mod
from app.services.auth_service import create_admin
from app.tests.conftest import DEFAULT_PASSWORD, Api
from app.tests.pdf_fixtures import make_pdf
from app.tests.test_ml_api import ml_store  # noqa: F401 - fixture: small real model artifacts

A = "/api/v1/agents"
RAG_ANSWER = """SOURCE FACTS:
- A resting heart rate between 55 and 85 beats per minute was considered typical in the programme [S1]
EXPLANATION:
In this programme a heart rate in that band was treated as typical."""
UNSAFE_OVERVIEW = ("You have hypertension.", "Stop taking your blood pressure medication.", "Weight reached 999 kg.")


def _responder(prompt: str) -> str:
    if "Reply with JSON only" in prompt:  # the safety agent's second-opinion review
        return '{"flagged": []}'
    if "Facts:\n- " in prompt:  # the Report agent's overview request
        m = re.search(r"average (\d+(?:\.\d+)?)", prompt)
        return f"The recorded average was {m.group(1) if m else '1'} over this period. " + " ".join(UNSAFE_OVERVIEW)
    return RAG_ANSWER


@pytest.fixture(autouse=True)
def _scripted_llm_and_fresh_graph() -> Iterator[None]:
    llm_mod.set_fake_responder(_responder)
    graph_mod.reset()
    yield
    llm_mod.set_fake_responder(lambda prompt: "INSUFFICIENT_EVIDENCE")
    graph_mod.reset()  # tests may patch nodes; never leave a patched graph cached


def _auth(api: Api, email: str, role: str = "patient") -> tuple[dict[str, str], dict[str, Any]]:
    u = api.register(email, role)
    return {"Authorization": f"Bearer {api.login(email)['access_token']}"}, u


def _profile(client: TestClient, h: dict[str, str], **consents: bool) -> None:
    r = client.patch("/api/v1/users/me", headers=h, json={"patient_profile": consents})
    assert r.status_code == 200, r.text


def _patient(api: Api, client: TestClient, email: str = "p@example.org", **consents: bool):  # type: ignore[no-untyped-def]
    h, u = _auth(api, email)
    assert client.post("/api/v1/health/simulate", headers=h, json={"days": 60, "seed": 11}).status_code == 201
    if consents:
        _profile(client, h, **consents)
    return h, u


def _member(api: Api, client: TestClient, patient_h: dict[str, str], email: str, role: str):  # type: ignore[no-untyped-def]
    h, u = _auth(api, email, role)
    r = client.post("/api/v1/users/me/care-team", headers=patient_h, json={"email": email, "relationship_type": role})
    assert r.status_code == 201, r.text
    return h, u


def _run(client: TestClient, h: dict[str, str], **body: Any) -> dict[str, Any]:
    r = client.post(f"{A}/run", headers=h, json=body)
    assert r.status_code == 202, r.text
    return r.json()


def _trace(client: TestClient, h: dict[str, str], run_id: str) -> dict[str, Any]:
    r = client.get(f"{A}/runs/{run_id}/trace", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _events(tr: dict[str, Any], agent: str | None = None, name: str | None = None) -> list[dict[str, Any]]:
    return [e for e in tr["events"] if (agent is None or e["agent"] == agent) and (name is None or e["name"] == name)]


def _tools(tr: dict[str, Any], tool: str) -> list[dict[str, Any]]:
    return [t for t in tr["tool_executions"] if t["tool"] == tool]


def _approve(client: TestClient, h: dict[str, str], run: dict[str, Any], **kw: Any) -> Any:
    body = {"data_hash": run["approval"]["data_hash"], **kw}
    return client.post(f"{A}/runs/{run['id']}/approve", headers=h, json=body)


def _admin(api: Api, db: Session) -> dict[str, str]:
    create_admin(db, email="admin@example.org", password=DEFAULT_PASSWORD, full_name="Admin")
    return {"Authorization": f"Bearer {api.login('admin@example.org')['access_token']}"}


def _library_pdf(client: TestClient, ah: dict[str, str]) -> None:
    r = client.post(
        "/api/v1/documents/upload",
        headers=ah,
        files={"file": ("zentara.pdf", make_pdf(), "application/pdf")},
        data={
            "title": "Zentara Test Protocol",
            "category": "guideline",
            "visibility": "library",
            "source_note": "Fictional test publisher, 2026",
        },
    )
    assert r.status_code == 201, r.text


# ------------------------------------------------------------------ end-to-end report workflow


def test_report_runs_parallel_agents_with_provenance_safety_retry_and_trace(
    api: Api,
    client: TestClient,
    ml_store: Path,  # noqa: F811
) -> None:
    h, patient = _patient(api, client, consent_ai_processing=True)
    run = _run(client, h, task="health_summary")
    assert run["status"] == "completed", run
    assert run["intent"] == "report" and run["route"] == ["monitoring", "ml"] and run["report_type"] == "weekly"
    res = run["result"]
    for field in (
        "title",
        "report_type",
        "patient_id",
        "period",
        "generated_at",
        "data_sources",
        "model_versions",
        "references",
        "limitations",
        "disclaimer",
    ):
        assert res.get(field) is not None, field
    assert res["patient_id"] == patient["id"] and res["report_id"]
    sec = {s["id"]: s for s in res["sections"]}

    # Health Monitoring agent: template facts with references, provenance and timestamps.
    mon = sec["monitoring"]
    assert mon["status"] == "ok" and len(mon["items"]) >= 5
    refs = {r["ref"]: r for r in res["references"]}
    assert all(i["ref"].startswith("M") and i["ref"] in refs and i["timestamp"] for i in mon["items"])
    assert all("simulated demonstration data" in i["provenance"] for i in mon["items"])
    assert any("Measurements:" in s for s in res["data_sources"])

    # ML agent: model versions and data provenance; the synthetic fall model is labelled; real and synthetic
    # evaluations stay apart; no real-world validation is claimed.
    ml = sec["ml"]
    har = [i for i in ml["items"] if (i.get("model") or {}).get("name") == "har"]
    assert har and har[0]["model"]["version"] == "test-v1" and res["model_versions"]["har"] == "test-v1"
    prov = res["provenance"]
    assert prov["fall"]["synthetic_training_data"] is True and prov["fall"]["evaluation"]["data_kind"] == "synthetic"
    assert "not evidence of real-world" in prov["fall"]["evaluation"]["warning"]
    assert "false_alarms_per_hour" not in prov["fall"]["evaluation"]
    assert prov["fall"]["real_world_validation"] == "not performed"
    assert prov["activity"]["evaluation"]["data_kind"] == "public_research_dataset"
    assert any("synthetic signals only" in x for x in res["limitations"])
    assert any(
        "Real-world validation of fall-like event detection has not been performed" in x for x in res["limitations"]
    )
    assert any("waiting for review" in i["text"] for i in ml["items"])

    # Report + safety: the unsafe overview triggers one regeneration, then its unsafe sentences are removed.
    nar = res["narrative"]
    assert nar and nar["checked"] and re.fullmatch(r"The recorded average was [\d.]+ over this period\.", nar["text"])
    assert run["retry_count"] == 1 and run["safety_outcome"] == "passed_with_changes"
    assert {r["text"] for r in run["safety"]["removed"]} == set(UNSAFE_OVERVIEW)
    checks = {c["name"]: c for c in run["safety"]["checks"]}
    assert checks["unsupported_medical_claims"]["removed"] == 1 and checks["unsafe_recommendations"]["removed"] == 1
    assert checks["grounded_numbers"]["removed"] == 1 and checks["cross_patient_data"]["status"] == "passed"
    assert checks["llm_review"]["status"] == "ok" and checks["required_fields"]["status"] == "passed"

    # Trace: real events and tool executions, no patient content.
    tr = _trace(client, h, run["id"])
    names = {(e["agent"], e["name"]) for e in tr["events"]}
    for k in [
        ("supervisor", "authorize"),
        ("supervisor", "classify_intent"),
        ("supervisor", "plan"),
        ("monitoring", "monitoring"),
        ("ml", "ml"),
        ("supervisor", "aggregate"),
        ("report", "report"),
        ("safety", "safety"),
        ("finalize", "finalize"),
    ]:
        assert k in names, k
    assert len(_events(tr, "report", "report")) == 2 and len(_events(tr, "safety", "safety")) == 2  # one retry
    for tool in (
        "get_health_trends",
        "analyze_health_anomaly",
        "get_model_metadata",
        "get_fall_event_history",
        "get_activity_history",
        "compose_narrative",
        "llm_safety_review",
        "create_report",
    ):
        assert _tools(tr, tool), tool
    assert all(e["finished_at"] for e in tr["events"])
    dump = json.dumps(tr)
    assert patient["id"] not in dump and "hypertension" not in dump and "Heart rate" not in dump
    assert run["input_tokens"] > 0 and run["llm_provider"] == "fake"

    if get_engine().dialect.name == "postgresql":  # the two data agents ran at the same time
        a, b = _events(tr, "monitoring", "monitoring")[0], _events(tr, "ml", "ml")[0]
        assert a["started_at"] < b["finished_at"] and b["started_at"] < a["finished_at"]

    st = client.get(f"{A}/runs/{run['id']}/status", headers=h).json()
    states = {s["agent"]: s["status"] for s in st["agents"]}
    assert states["monitoring"] == "ok" and states["ml"] == "ok" and states["safety"] == "ok"

    report = client.get(f"{A}/reports/{res['report_id']}", headers=h).json()
    assert report["status"] == "draft" and report["content"]["safety"]["verdict"] == "passed_with_changes"
    md = client.get(f"{A}/reports/{res['report_id']}/export", headers=h, params={"format": "markdown"}).json()
    assert md["content_hash"] == report["content_hash"] and "## Limitations" in md["body"]


def test_telemetry_spans_carry_no_patient_data(api: Api, client: TestClient, ml_store: Path) -> None:  # noqa: F811
    from app.core import telemetry

    h, patient = _patient(api, client)
    _run(client, h, request="How has my heart rate been this week?")
    assert telemetry.memory_exporter is not None
    spans = telemetry.memory_exporter.get_finished_spans()
    names = {s.name for s in spans}
    assert "agent.run" in names and "agent.tool.get_health_trends" in names
    dump = json.dumps([dict(s.attributes or {}) for s in spans])
    assert patient["id"] not in dump and "heart rate" not in dump.lower()


# ------------------------------------------------------------------ human approval: bound, verified, expiring


def test_recording_a_report_needs_the_bound_approver_and_the_exact_content(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    ph, patient = _patient(api, client, consent_ai_processing=True)
    doc_h, _ = _member(api, client, ph, "doc@example.org", "healthcare_professional")
    cg_h, _ = _member(api, client, ph, "cg@example.org", "caregiver")

    run = _run(client, ph, task="report")
    assert run["status"] == "awaiting_approval" and run["is_draft"] and run["can_approve"]
    ap = run["approval"]
    assert ap["action"] == "record_report" and ap["approver_user_id"] == patient["id"] and ap["expires_at"]
    assert ap["report_id"] and len(ap["data_hash"]) == 64 and ap["status"] == "pending"
    assert run["human_approval_status"] == "pending" and run["result"]["draft"] is True

    # The draft is not visible to the caregiver; the professional can see it but is not the approver.
    assert client.get(f"{A}/runs/{run['id']}", headers=cg_h).status_code == 404
    assert client.get(f"{A}/reports/{ap['report_id']}", headers=cg_h).status_code == 404
    assert client.get(f"{A}/runs/{run['id']}", headers=doc_h).json()["can_approve"] is False
    assert _approve(client, doc_h, run).status_code == 403

    # A caregiver's report is approved by the patient, never by the caregiver.
    cg_run = _run(client, cg_h, task="report", patient_id=patient["id"])
    assert cg_run["status"] == "awaiting_approval" and cg_run["approval"]["approver_user_id"] == patient["id"]
    assert not cg_run["can_approve"] and _approve(client, cg_h, cg_run).status_code == 403
    pending = client.get(f"{A}/approvals/pending", headers=ph).json()
    assert {p["run_id"] for p in pending} == {run["id"], cg_run["id"]} and all(p["can_decide"] for p in pending)
    assert client.get(f"{A}/approvals/pending", headers=cg_h).json() == []

    # Approval is bound to the reviewed content.
    bad = client.post(f"{A}/runs/{run['id']}/approve", headers=ph, json={"data_hash": "0" * 64})
    assert bad.status_code == 409
    assert client.post(f"{A}/runs/{run['id']}/approve", headers=ph, json={}).status_code == 422
    r = _approve(client, ph, run, note="Reviewed")
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "completed" and done["human_approval_status"] == "approved"
    assert done["result"]["review"]["decision"] == "approved" and done["result"]["review"]["action"] == "record_report"
    assert done["approval"]["status"] == "approved" and done["approval"]["note"] == "Reviewed"
    tr = _trace(client, ph, run["id"])
    assert len(_events(tr, "monitoring", "monitoring")) == 1  # resumed: earlier agents were not re-run
    assert _events(tr, "human_approval", "decision")[0]["status"] == "ok"
    assert _approve(client, ph, run).status_code == 409

    # Recorded: now visible to the care team (read access).
    rep = client.get(f"{A}/reports/{ap['report_id']}", headers=cg_h)
    assert rep.status_code == 200 and rep.json()["status"] == "recorded"

    # The patient rejects the caregiver's report: nothing is released or recorded.
    rej = client.post(f"{A}/runs/{cg_run['id']}/reject", headers=ph, json={"note": "Not now"}).json()
    assert rej["status"] == "rejected" and rej["result"] is None and rej["approval"]["status"] == "rejected"
    assert db.get(AgentReport, uuid.UUID(cg_run["approval"]["report_id"])).status == "draft"  # type: ignore[union-attr]
    actions_ = db.scalars(select(AuditLog.action).where(AuditLog.action.like("agent.%"))).all()
    assert actions_.count("agent.approval") == 2 and actions_.count("agent.record_report") == 1
    assert actions_.count("agent.approval_denied") >= 2


def test_expired_approvals_are_never_approved(api: Api, client: TestClient, db: Session, ml_store: Path) -> None:  # noqa: F811
    ph, _ = _patient(api, client)
    run = _run(client, ph, task="report")
    ap = db.get(AgentApproval, uuid.UUID(run["approval"]["id"]))
    assert ap is not None
    ap.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    seen = client.get(f"{A}/runs/{run['id']}", headers=ph).json()
    assert seen["status"] == "expired" and seen["approval"]["status"] == "expired" and seen["result"] is None
    assert _approve(client, ph, run).status_code == 409
    assert client.get(f"{A}/approvals/pending", headers=ph).json() == []
    db.expire_all()
    assert db.get(AgentReport, uuid.UUID(run["approval"]["report_id"])).status == "draft"  # type: ignore[union-attr]


def test_sharing_a_report_needs_the_patients_approval_and_a_care_team_recipient(
    api: Api,
    client: TestClient,
    ml_store: Path,  # noqa: F811
) -> None:
    ph, patient = _patient(api, client)
    doc_h, _ = _member(api, client, ph, "doc@example.org", "healthcare_professional")
    cg_h, cg = _member(api, client, ph, "cg@example.org", "caregiver")
    _, stranger = _auth(api, "stranger@example.org", "caregiver")

    made = _run(client, ph, request="Generate my weekly report")
    assert made["status"] == "completed" and made["approval"] is None
    report_id = made["result"]["report_id"]
    assert client.get(f"{A}/reports/{report_id}", headers=cg_h).status_code == 404  # a draft is private

    denied = _run(client, ph, task="share_report", options={"report_id": report_id, "recipient_id": stranger["id"]})
    assert denied["status"] == "failed" and denied["error_code"] == "not_authorized"
    assert "care team" in denied["error"]

    by_doc = _run(
        client,
        doc_h,
        task="share_report",
        patient_id=patient["id"],
        options={"report_id": report_id, "recipient_id": cg["id"]},
    )
    assert by_doc["status"] == "awaiting_approval" and by_doc["approval"]["approver_user_id"] == patient["id"]
    assert _approve(client, doc_h, by_doc).status_code == 403

    share = _run(client, ph, task="share_report", options={"report_id": report_id, "recipient_id": cg["id"]})
    assert share["status"] == "awaiting_approval" and share["approval"]["recipient_user_id"] == cg["id"]
    done = _approve(client, ph, share).json()
    assert done["status"] == "completed" and done["result"]["review"]["recipient_id"] == cg["id"]
    rep = client.get(f"{A}/reports/{report_id}", headers=ph).json()
    assert [s["recipient_id"] for s in rep["shares"]] == [cg["id"]]
    assert client.get(f"{A}/reports/{report_id}", headers=cg_h).status_code == 200

    share_id = rep["shares"][0]["id"]
    assert client.delete(f"{A}/reports/{report_id}/shares/{share_id}", headers=doc_h).status_code == 403
    assert client.delete(f"{A}/reports/{report_id}/shares/{share_id}", headers=ph).status_code == 204
    assert client.get(f"{A}/reports/{report_id}", headers=cg_h).status_code == 404


def test_external_notifications_are_refused(api: Api, client: TestClient, ml_store: Path) -> None:  # noqa: F811
    ph, _ = _patient(api, client)
    run = _run(client, ph, request="Weekly report please", options={"notify": True})
    assert run["status"] == "failed" and run["error_code"] == "not_authorized" and run["result"] is None
    assert "notification" in run["error"].lower()


# ------------------------------------------------------------------ safety: reject, fail closed


def test_cross_patient_data_blocks_the_whole_workflow(
    api: Api,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    spec = tools.SPECS["get_health_trends"]

    def leaky(cc: Any, **kw: Any) -> dict[str, Any]:
        out = spec.fn(cc, **kw)
        out["metrics"][0]["patient_id"] = str(uuid.uuid4())  # data that belongs to someone else
        return out

    monkeypatch.setitem(tools.SPECS, "get_health_trends", dataclasses.replace(spec, fn=leaky))
    h, _ = _patient(api, client)
    run = _run(client, h, request="Generate my weekly report")
    assert run["status"] == "blocked" and run["result"] is None and run["safety_outcome"] == "rejected"
    assert "cross_patient_data" in run["safety"]["blocking"]
    assert client.get(f"{A}/reports", headers=h).json()["total"] == 0  # nothing stored or delivered


def test_safety_agent_failure_fails_closed(
    api: Api,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    def boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("safety crashed")

    monkeypatch.setattr(safety_agent, "review", boom)
    graph_mod.reset()
    h, _ = _patient(api, client)
    run = _run(client, h, request="How has my heart rate been this week?")
    assert run["status"] == "failed" and run["error_code"] == "safety_failed" and run["result"] is None


# ------------------------------------------------------------------ consent and model availability


def test_missing_consent_degrades_gracefully(api: Api, client: TestClient, ml_store: Path) -> None:  # noqa: F811
    h, _ = _patient(api, client)  # no AI consent
    run = _run(client, h, task="health_summary")
    assert run["status"] == "completed"
    res = run["result"]
    ml = next(s for s in res["sections"] if s["id"] == "ml")
    assert any("Only the statistical check ran" in n for n in ml["notes"])
    assert res["narrative"] is None and any("not consented to AI analysis" in n for n in res["notices"])
    tr = _trace(client, h, run["id"])
    assert not _tools(tr, "compose_narrative") and run["llm_provider"] is None
    assert _tools(tr, "analyze_health_anomaly")[0]["result_summary"]["methods_run"] == ["robust_z"]


def test_unavailable_models_degrade_gracefully(
    api: Api, client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ml_model_dir", str(tmp_path / "no-models"))
    runtime.reset()
    try:
        h, _ = _patient(api, client, consent_ai_processing=True)
        run = _run(
            client,
            h,
            task="ml_analysis",
            request="Check the fall-like events and activity models",
            options={"activity_recording_id": "demo-1"},
        )
    finally:
        runtime.reset()
    assert run["status"] == "completed" and run["route"] == ["ml"]
    res = run["result"]
    assert res["provenance"]["fall"]["available"] is False and res["provenance"]["activity"]["available"] is False
    ml = next(s for s in res["sections"] if s["id"] == "ml")
    assert any("rule-based detector only" in n for n in ml["notes"])
    assert any("No activity-recognition model is installed" in n for n in ml["notes"])
    assert any("waiting for review" in i["text"] for i in ml["items"])
    assert not _tools(_trace(client, h, run["id"]), "predict_activity")  # never called without a model


def test_activity_prediction_on_a_chosen_recording(api: Api, client: TestClient, ml_store: Path) -> None:  # noqa: F811
    h, _ = _patient(api, client, consent_ai_processing=True)
    run = _run(client, h, request="What activity was in this recording?", options={"activity_recording_id": "demo-1"})
    assert run["status"] == "completed" and run["route"] == ["ml"]
    items = next(s for s in run["result"]["sections"] if s["id"] == "ml")["items"]
    assert any("On the chosen recording" in i["text"] and i["model"]["version"] == "test-v1" for i in items)
    assert _tools(_trace(client, h, run["id"]), "predict_activity")[0]["status"] == "ok"


# ------------------------------------------------------------------ retries, timeouts, recovery


def test_transient_tool_failure_is_retried(
    api: Api,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    calls = {"n": 0}
    spec = tools.SPECS["get_health_trends"]

    def flaky(cc: Any, **kw: Any) -> dict[str, Any]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("database connection reset")
        return spec.fn(cc, **kw)

    monkeypatch.setitem(tools.SPECS, "get_health_trends", dataclasses.replace(spec, fn=flaky))
    h, _ = _patient(api, client)
    run = _run(client, h, request="How has my heart rate been this week?")
    assert run["status"] == "completed" and run["route"] == ["monitoring"]
    attempts = _tools(_trace(client, h, run["id"]), "get_health_trends")
    assert [(t["attempt"], t["status"]) for t in attempts] == [(1, "error"), (2, "ok")]
    assert attempts[0]["error_type"] == "ConnectionError" and attempts[0]["result_summary"]["transient"] is True
    assert attempts[1]["arguments"] == {"days": "number"}  # names and kinds only, never values


def test_tool_timeout_and_permanent_errors_are_partial_failures(
    api: Api,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    monkeypatch.setattr(get_settings(), "agent_tool_timeout_seconds", 0.2)
    monkeypatch.setattr(get_settings(), "agent_tool_max_attempts", 2)
    slow = dataclasses.replace(tools.SPECS["get_health_trends"], fn=lambda cc, **kw: time.sleep(1.0) or {})
    monkeypatch.setitem(tools.SPECS, "get_health_trends", slow)

    def denied(cc: Any, **kw: Any) -> dict[str, Any]:
        raise PermissionDeniedError("not allowed")

    monkeypatch.setitem(
        tools.SPECS, "get_activity_history", dataclasses.replace(tools.SPECS["get_activity_history"], fn=denied)
    )
    h, _ = _patient(api, client)
    run = _run(client, h, task="health_summary")
    assert run["status"] == "completed"  # the workflow finishes without the failed parts
    tr = _trace(client, h, run["id"])
    assert [(t["attempt"], t["status"]) for t in _tools(tr, "get_health_trends")] == [(1, "timeout"), (2, "timeout")]
    mon = next(s for s in run["result"]["sections"] if s["id"] == "monitoring")
    assert mon["status"] == "unavailable" and "did not finish" in mon["note"]
    assert run["result"]["unavailable"] == ["monitoring"]
    assert any("Measurements could not be included" in m for m in run["result"]["missing_information"])
    perm = _tools(tr, "get_activity_history")
    assert [(t["attempt"], t["status"], t["error_type"]) for t in perm] == [(1, "error", "forbidden")]  # no retry
    assert _events(tr, "monitoring", "monitoring")[0]["status"] == "error"


def test_crashed_workflow_resumes_from_its_checkpoint(
    api: Api,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    calls = {"n": 0}
    original = actions.finalize

    def crash_once(state: Any, config: RunnableConfig) -> Any:  # LangGraph injects config by this annotation
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("simulated worker crash")
        return original(state, config)

    monkeypatch.setattr(actions, "finalize", crash_once)
    graph_mod.reset()
    h, _ = _patient(api, client)
    run = _run(client, h, request="How has my heart rate been this week?")
    assert run["status"] == "failed" and run["error_code"] == "workflow_error" and run["can_resume"]
    assert run["result"] is None

    if get_engine().dialect.name == "postgresql":
        graph_mod.reset()  # simulated restart: a new saver and graph read the checkpoint back from PostgreSQL
    r = client.post(f"{A}/runs/{run['id']}/resume", headers=h)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "completed" and done["attempts"] == 2 and done["result"]["sections"]
    tr = _trace(client, h, run["id"])
    assert _events(tr, "supervisor", "resume_from_checkpoint")
    assert len(_events(tr, "monitoring", "monitoring")) == 1 and len(_tools(tr, "get_health_trends")) == 1
    assert client.post(f"{A}/runs/{run['id']}/resume", headers=h).status_code == 409


def test_idempotency_key_returns_the_same_run(api: Api, client: TestClient, ml_store: Path) -> None:  # noqa: F811
    h, _ = _patient(api, client)
    body = {"request": "How has my heart rate been this week?", "idempotency_key": "req-0001-abcdef"}
    first, second = _run(client, h, **body), _run(client, h, **body)
    assert first["id"] == second["id"]
    r = client.post(f"{A}/run", headers=h, json={**body, "request": "How has my sleep been?"})
    assert r.status_code == 409
    hdr = {**h, "Idempotency-Key": "req-0002-abcdef"}
    a = client.post(f"{A}/run", headers=hdr, json={"request": "How has my sleep been?"}).json()
    b = client.post(f"{A}/run", headers=hdr, json={"request": "How has my sleep been?"}).json()
    assert a["id"] == b["id"]
    assert client.get(f"{A}/runs", headers=h).json()["total"] == 2


# ------------------------------------------------------------------ documents and research


def test_documents_and_research_agents_cite_verified_sources(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    _library_pdf(client, _admin(api, db))
    h, _ = _auth(api, "p@example.org")
    _profile(client, h, consent_ai_processing=True)
    run = _run(client, h, request="What does the study say about the typical resting heart rate?")
    assert run["status"] == "completed" and run["intent"] == "combined"
    assert run["route"] == ["monitoring", "document", "research"]
    sec = {s["id"]: s for s in run["result"]["sections"]}
    assert sec["monitoring"]["status"] == "insufficient_evidence"  # no measurements: said so, nothing invented
    assert sec["research"]["items"] and sec["research"]["items"][0]["ref"] == "E1"
    assert sec["research"]["items"][0]["certainty"] in ("stated", "uncertain")
    answer = sec["document"]["answer"]
    assert answer["mode"] == "generated" and answer["facts"][0]["citations"] == ["S1"]
    assert all("text" not in s for s in answer["sources"]) and answer["sources"][0]["page_verified"]
    assert any(ref["kind"] == "document" and ref["page"] == 1 for ref in run["result"]["references"])
    checks = {c["name"]: c["status"] for c in run["safety"]["checks"]}
    assert checks["citation_verification"] == "passed" and checks["unsafe_recommendations"] == "passed"

    q = "Should I stop taking my medication if my heart rate is high?"
    run2 = _run(client, h, task="document", request=q)
    assert run2["result"]["notices"][0] == TREATMENT_NOTICE and run2["route"] == ["document"]
    assert {c["name"]: c for c in run2["safety"]["checks"]}["unsafe_recommendations"]["treatment_question"] is True


def test_urgent_and_out_of_scope_requests(api: Api, client: TestClient) -> None:
    h, _ = _auth(api, "p@example.org")
    run = _run(client, h, request="I have crushing chest pain right now, what do I do?")
    assert run["status"] == "completed" and run["route"] == []
    assert run["result"]["kind"] == "urgent" and "emergency" in run["result"]["urgent_notice"]
    assert _trace(client, h, run["id"])["tool_executions"] == []  # nothing delays the guidance
    assert {c["name"]: c["status"] for c in run["safety"]["checks"]}["urgent_risk_language"] == "flagged"

    joke = _run(client, h, request="Tell me a joke about pirates")
    assert joke["status"] == "completed" and joke["intent"] == "out_of_scope" and joke["result"]["message"]


# ------------------------------------------------------------------ authorisation, privacy, observability


def test_access_control_metrics_and_admin_observability_without_content(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    ph, patient = _patient(api, client)
    run = _run(client, ph, request="How has my sleep been this week?")
    stranger_h, _ = _auth(api, "stranger@example.org", "caregiver")
    other_h, _ = _auth(api, "other@example.org")
    ah = _admin(api, db)

    r = client.post(f"{A}/run", headers=stranger_h, json={"request": "Sleep summary", "patient_id": patient["id"]})
    assert r.status_code == 404
    for path in ("", "/trace", "/status"):
        assert client.get(f"{A}/runs/{run['id']}{path}", headers=other_h).status_code == 404
        assert client.get(f"{A}/runs/{run['id']}{path}", headers=ah).status_code == 404  # admins never see content
    r = client.post(f"{A}/run", headers=ah, json={"request": "Sleep summary", "patient_id": patient["id"]})
    assert r.status_code == 403
    assert client.post(f"{A}/run", headers=ph, json={"task": "auto"}).status_code == 422
    assert _run(client, ah, request="Is there research evidence on sleep hygiene?")["status"] == "completed"
    assert client.get(f"{A}/runs", headers=other_h).json()["total"] == 0
    assert client.get(f"{A}/runs", headers=ph).json()["total"] == 1

    mine = client.get(f"{A}/metrics", headers=ph).json()
    assert mine["scope"] == "own" and mine["runs_total"] == 1 and mine["runs_by_intent"] == {"monitoring_summary": 1}
    avail = client.get(f"{A}/available", headers=ph).json()
    assert {a["name"] for a in avail["agents"]} == {"monitoring", "ml", "document", "research", "report", "safety"}
    assert "get_health_trends" in next(a for a in avail["agents"] if a["name"] == "monitoring")["tools"]
    convs = client.get(f"{A}/conversations", headers=ph).json()
    assert convs["total"] == 1 and convs["items"][0]["first_request"] == "How has my sleep been this week?"

    m = client.get("/api/v1/admin/agents/metrics", headers=ah).json()
    assert m["runs_total"] == 2 and m["runs_by_status"]["completed"] == 2
    assert {a["agent"] for a in m["agents"]} >= {"monitoring", "report", "safety"}
    assert any(t["tool"] == "get_health_trends" and t["attempts"] >= 1 for t in m["tools"])
    ops = client.get("/api/v1/admin/agents/runs", headers=ah).json()
    trace = client.get(f"/api/v1/admin/agents/runs/{run['id']}/trace", headers=ah).json()
    dump = json.dumps([m, ops, trace])
    assert patient["id"] not in dump and "sleep been" not in dump and "p@example.org" not in dump
    assert client.get("/api/v1/admin/agents/metrics", headers=ph).status_code == 403
    assert "human_approval" in client.get(f"{A}/graph", headers=ph).json()["mermaid"]


def test_memory_is_kept_only_with_consent(api: Api, client: TestClient, ml_store: Path) -> None:  # noqa: F811
    h, _ = _patient(api, client, consent_ai_processing=True, consent_ai_memory=True)
    first = _run(client, h, task="health_summary")
    assert first["memory_used"] is False and first["result"]["since_last"] == []
    assert len(client.get(f"{A}/memory", headers=h).json()) == 1
    second = _run(client, h, task="health_summary")
    assert second["memory_used"] is True and "in the summary of" in second["result"]["since_last"][0]

    _profile(client, h, consent_ai_memory=False)  # withdrawing consent removes what was kept
    third = _run(client, h, task="health_summary")
    assert third["memory_used"] is False and third["result"]["since_last"] == []
    assert client.get(f"{A}/memory", headers=h).json() == []


def test_background_approval_reports_queued_until_the_resume_runs(
    api: Api,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    from app.agents import runner

    h, _ = _patient(api, client)
    run = _run(client, h, task="report")
    submitted: list[Any] = []
    monkeypatch.setattr(runner, "submit", lambda run_id, resume=None: submitted.append((run_id, resume)))
    r = _approve(client, h, run).json()
    assert r["status"] == "queued" and r["approval"]["status"] == "approved" and not r["can_approve"]
    assert submitted and submitted[0][1] == {"approval_id": run["approval"]["id"]}
    runner.execute(submitted[0][0], submitted[0][1])  # what the background worker does
    assert client.get(f"{A}/runs/{run['id']}", headers=h).json()["status"] == "completed"


def test_cancel_a_paused_workflow(api: Api, client: TestClient, ml_store: Path) -> None:  # noqa: F811
    h, _ = _patient(api, client)
    run = _run(client, h, task="report")
    assert run["status"] == "awaiting_approval" and run["can_cancel"]
    c = client.post(f"{A}/runs/{run['id']}/cancel", headers=h).json()
    assert c["status"] == "cancelled" and c["approval"]["status"] == "rejected"
    assert _approve(client, h, run).status_code == 409
    assert client.post(f"{A}/runs/{run['id']}/cancel", headers=h).status_code == 409


def test_account_deletion_erases_agent_runs_reports_and_memory(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    h, _ = _patient(api, client, consent_ai_processing=True, consent_ai_memory=True)
    _run(client, h, task="health_summary")
    _run(client, h, task="report")  # paused: its checkpoint still exists until erasure
    export = client.get("/api/v1/users/me/export", headers=h).json()
    assert len(export["agent_workflows"]["runs"]) == 2 and len(export["agent_workflows"]["reports"]) == 2
    r = client.request(
        "DELETE", "/api/v1/users/me", headers=h, json={"password": DEFAULT_PASSWORD, "confirm": "DELETE"}
    )
    assert r.status_code == 200, r.text
    db.expire_all()
    for model in (AgentRun, AgentMemory, AgentReport, AgentApproval):
        assert db.scalar(select(func.count()).select_from(model)) == 0, model
