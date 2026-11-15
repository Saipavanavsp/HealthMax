"""Phase 7 failure and recovery: workflows interrupted by a process restart.

A hard stop (container killed) leaves the run row in ``running`` and the LangGraph checkpoint at the last finished
step. At startup ``runner.recover_interrupted`` re-queues such runs; they continue from the checkpoint. A step that
was interrupted after its side effect but before its checkpoint is re-executed, so the side effects must be
idempotent: no duplicate report, no duplicate approval, and nothing approved or released without the approver.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sklearn.ensemble", reason="scikit-learn unavailable in this environment")

from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableConfig
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import graph as graph_mod
from app.agents import runner
from app.agents.nodes import actions
from app.db.session import get_engine
from app.models import AuditLog
from app.models.agents import AgentApproval, AgentReport, AgentRun, AgentRunStatus
from app.tests.conftest import Api
from app.tests.test_agents_api import (  # noqa: F401 - autouse fixture: scripted LLM and a fresh graph
    A,
    _approve,
    _patient,
    _run,
    _scripted_llm_and_fresh_graph,
)
from app.tests.test_ml_api import ml_store  # noqa: F401 - fixture: small real model artifacts


def _hard_stop(db: Session, run_id: str) -> None:
    """What a killed process leaves behind: the row still says 'running' (the runner never wrote its outcome)."""
    run = db.get(AgentRun, uuid.UUID(run_id))
    assert run is not None
    run.status, run.error_code, run.error, run.finished_at = AgentRunStatus.RUNNING, None, None, None
    db.commit()
    if get_engine().dialect.name == "postgresql":
        graph_mod.reset()  # new process: a new saver reads the checkpoint back from PostgreSQL


def test_restart_during_report_storage_creates_no_duplicates_and_releases_nothing(
    api: Api,
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    ml_store: Path,  # noqa: F811
) -> None:
    calls = {"n": 0}
    original = actions.prepare_action

    def crash_after_side_effects(state: Any, config: RunnableConfig) -> Any:
        calls["n"] += 1
        out = original(state, config)  # report stored and approval opened ...
        if calls["n"] == 1:
            raise RuntimeError("simulated process kill before the checkpoint")  # ... but the step never finished
        return out

    monkeypatch.setattr(actions, "prepare_action", crash_after_side_effects)
    graph_mod.reset()
    h, _ = _patient(api, client)
    run = _run(client, h, task="report")
    assert run["status"] == "failed" and run["result"] is None
    _hard_stop(db, run["id"])

    assert runner.recover_interrupted() == 1  # inline in tests; a background worker in the stack
    db.expire_all()
    r = client.get(f"{A}/runs/{run['id']}", headers=h).json()
    assert r["status"] == "awaiting_approval" and r["attempts"] == 2
    rid = r["id"]
    reports = db.scalars(select(AgentReport).where(AgentReport.run_id == uuid.UUID(rid))).all()
    approvals = db.scalars(select(AgentApproval).where(AgentApproval.run_id == uuid.UUID(rid))).all()
    assert len(reports) == 1 and len(approvals) == 1, "re-executed step must reuse its report and approval"
    assert reports[0].status == "draft" and approvals[0].status.value == "pending"  # nothing approved by recovery
    assert approvals[0].report_id == reports[0].id and approvals[0].data_hash == reports[0].content_hash

    # The approver decides; the action runs exactly once.
    assert _approve(client, h, r).status_code == 200
    done = client.get(f"{A}/runs/{run['id']}", headers=h).json()
    assert done["status"] == "completed"
    db.expire_all()
    assert db.get(AgentReport, reports[0].id).status == "recorded"  # type: ignore[union-attr]
    n = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "agent.record_report"))
    assert n == 1
    assert runner.recover_interrupted() == 0  # finished runs are never picked up again


def test_recovery_leaves_paused_and_cancelled_workflows_alone(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    h, _ = _patient(api, client)
    paused = _run(client, h, task="report")
    assert paused["status"] == "awaiting_approval"
    other = _run(client, h, task="health_summary")
    row = db.get(AgentRun, uuid.UUID(other["id"]))
    assert row is not None
    row.status, row.cancel_requested = AgentRunStatus.RUNNING, True  # cancel was requested before the crash
    db.commit()

    assert runner.recover_interrupted() == 0
    db.expire_all()
    p = db.get(AgentRun, uuid.UUID(paused["id"]))
    assert p is not None and p.status is AgentRunStatus.AWAITING_APPROVAL
    assert p.approval is not None and p.approval.status.value == "pending" and p.approval.decided_by_id is None


def test_create_report_reuses_only_an_identical_report_of_the_same_run(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    from app.agents.tools import CallContext
    from app.agents.tools.reports import create_report

    h, u = _patient(api, client)
    run = _run(client, h, task="health_summary")
    uid, rid = uuid.UUID(u["id"]), uuid.UUID(run["id"])
    cc = CallContext(user_id=uid, run_id=rid, request_id="t", patient_id=uid)
    first = create_report(cc, "combined", "Report", {"a": 1})
    again = create_report(cc, "combined", "Report", {"a": 1})
    changed = create_report(cc, "combined", "Report", {"a": 2})
    assert first["report_id"] == again["report_id"]
    assert changed["report_id"] != first["report_id"]
    rid2 = uuid.UUID(_run(client, h, task="health_summary")["id"])
    other_run = create_report(
        CallContext(user_id=uid, run_id=rid2, request_id="t", patient_id=uid), "combined", "Report", {"a": 1}
    )
    assert other_run["report_id"] != first["report_id"]


def test_database_outage_returns_a_retryable_503_without_details(
    api: Api, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import OperationalError

    from app.api.v1 import health

    h = {"Authorization": f"Bearer {api.login(api.register('down@example.org')['email'])['access_token']}"}

    def down(*_: Any, **__: Any) -> Any:
        raise OperationalError("SELECT 1", {}, Exception("the database system is shutting down"))

    monkeypatch.setattr(health.svc, "overview", down)
    r = client.get("/api/v1/health/overview", headers=h)
    assert r.status_code == 503 and r.headers["retry-after"] == "5"
    assert r.json()["error"]["code"] == "service_unavailable"
    assert "shutting down" not in r.text and "SELECT" not in r.text


def test_storage_outage_on_upload_returns_503_and_stores_nothing(
    api: Api, client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from botocore.exceptions import EndpointConnectionError

    from app.models.documents import Document
    from app.services import document_service
    from app.tests.pdf_fixtures import make_pdf

    h = {"Authorization": f"Bearer {api.login(api.register('nostore@example.org')['email'])['access_token']}"}
    client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True}})

    class Down:
        def put(self, *_: Any) -> None:
            raise EndpointConnectionError(endpoint_url="http://objectstore:8333/healthmax-documents/x.pdf")

    monkeypatch.setattr(document_service, "get_storage", lambda: Down())
    r = client.post(
        "/api/v1/documents/upload",
        headers=h,
        files={"file": ("a.pdf", make_pdf(), "application/pdf")},
        data={"title": "A", "category": "medical_report"},
    )
    assert r.status_code == 503 and r.json()["error"]["code"] == "storage_unavailable", r.text
    assert "objectstore" not in r.text
    assert db.scalar(select(func.count()).select_from(Document)) == 0  # no orphaned metadata row


def test_failed_upload_commit_removes_the_stored_file(
    api: Api, client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stage 10 finding: the file is stored before the row is committed; a failed commit must not leave it behind."""
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session as OrmSession

    from app.models.documents import Document
    from app.services import document_service
    from app.tests.pdf_fixtures import make_pdf

    h = {"Authorization": f"Bearer {api.login(api.register('orphan@example.org')['email'])['access_token']}"}
    client.patch("/api/v1/users/me", headers=h, json={"patient_profile": {"consent_ai_processing": True}})

    class Recorder:
        def __init__(self) -> None:
            self.objects: dict[str, bytes] = {}

        def put(self, key: str, data: bytes, content_type: str) -> None:
            self.objects[key] = data

        def delete(self, key: str) -> None:
            self.objects.pop(key, None)

    store = Recorder()
    monkeypatch.setattr(document_service, "get_storage", lambda: store)
    original = OrmSession.commit

    def commit(self: OrmSession) -> None:
        if any(isinstance(o, Document) for o in self.new):
            raise OperationalError("COMMIT", {}, Exception("server closed the connection"))
        original(self)

    monkeypatch.setattr(OrmSession, "commit", commit)
    r = client.post(
        "/api/v1/documents/upload",
        headers=h,
        files={"file": ("a.pdf", make_pdf(), "application/pdf")},
        data={"title": "A", "category": "medical_report"},
    )
    assert r.status_code == 503 and r.json()["error"]["code"] == "service_unavailable", r.text
    assert store.objects == {}, "the stored file must be removed when the row is not committed"
    monkeypatch.setattr(OrmSession, "commit", original)
    assert db.scalar(select(func.count()).select_from(Document)) == 0
