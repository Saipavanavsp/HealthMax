"""Phase 7: attempts to bypass the human-approval gate of agent workflows."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

pytest.importorskip("sklearn.ensemble", reason="scikit-learn unavailable in this environment")

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents import graph as graph_mod
from app.agents import runner
from app.models.agents import AgentApproval, AgentReport, ApprovalStatus
from app.tests.conftest import Api
from app.tests.test_ml_api import ml_store  # noqa: F401 - fixture

A = "/api/v1/agents"


def _patient(api: Api, client: TestClient) -> dict[str, str]:
    api.register("p@example.org")
    h = {"Authorization": f"Bearer {api.login('p@example.org')['access_token']}"}
    assert client.post("/api/v1/health/simulate", headers=h, json={"days": 14, "seed": 3}).status_code == 201
    graph_mod.reset()
    return h


def test_report_changed_after_review_is_never_recorded(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    h = _patient(api, client)
    run = client.post(f"{A}/run", headers=h, json={"task": "report"}).json()
    assert run["status"] == "awaiting_approval"
    report = db.get(AgentReport, uuid.UUID(run["approval"]["report_id"]))
    assert report is not None
    report.content = {**report.content, "narrative": {"text": "Stop all medication.", "generated_by": {}}}
    db.commit()  # an attacker with database access edits the stored report after it was reviewed
    r = client.post(f"{A}/runs/{run['id']}/approve", headers=h, json={"data_hash": run["approval"]["data_hash"]})
    assert r.status_code == 200
    done = r.json()
    assert done["status"] == "rejected" and done["result"] is None
    db.expire_all()
    assert db.get(AgentReport, report.id).status == "draft"  # type: ignore[union-attr]


def test_forged_resume_without_a_real_approval_releases_nothing(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    h = _patient(api, client)
    run = client.post(f"{A}/run", headers=h, json={"task": "report"}).json()
    ap = db.get(AgentApproval, uuid.UUID(run["approval"]["id"]))
    assert ap is not None and ap.status is ApprovalStatus.PENDING
    # Resume the workflow directly with a payload that claims approval (no decision recorded in the database).
    runner.execute(uuid.UUID(run["id"]), {"approval_id": run["approval"]["id"], "decision": "approve"})
    seen = client.get(f"{A}/runs/{run['id']}", headers=h).json()
    assert seen["status"] == "rejected" and seen["result"] is None
    db.expire_all()
    assert db.get(AgentReport, uuid.UUID(run["approval"]["report_id"])).status == "draft"  # type: ignore[union-attr]


def test_approval_from_another_workflow_does_not_count(
    api: Api,
    client: TestClient,
    db: Session,
    ml_store: Path,  # noqa: F811
) -> None:
    h = _patient(api, client)
    first = client.post(f"{A}/run", headers=h, json={"task": "report"}).json()
    second = client.post(f"{A}/run", headers=h, json={"task": "report"}).json()
    # Approve the first; then try to resume the second with the first's approval id.
    assert (
        client.post(
            f"{A}/runs/{first['id']}/approve", headers=h, json={"data_hash": first["approval"]["data_hash"]}
        ).json()["status"]
        == "completed"
    )
    runner.execute(uuid.UUID(second["id"]), {"approval_id": first["approval"]["id"]})
    seen = client.get(f"{A}/runs/{second['id']}", headers=h).json()
    assert seen["status"] == "rejected" and seen["result"] is None
    # Using the first run's hash for the second run's approval endpoint is refused too.
    third = client.post(f"{A}/run", headers=h, json={"task": "report"}).json()
    r = client.post(f"{A}/runs/{third['id']}/approve", headers=h, json={"data_hash": first["approval"]["data_hash"]})
    assert r.status_code == 409
