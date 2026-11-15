"""Multi-agent workflows: run, inspect (status, trace), approve or reject, cancel, resume; reports; conversations;
memory; available agents; metrics. Administrators see operational data only (no content)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.agents import graph as graph_mod
from app.api.deps import AdminUser, Ctx, CurrentUser, DbSession
from app.core.rate_limit import rate_limit
from app.models.agents import AgentRunStatus
from app.schemas.agents import (
    AgentMetrics,
    AgentRunCreate,
    AgentRunOps,
    AgentRunRead,
    AgentRunStatusRead,
    AgentRunSummary,
    AgentTraceRead,
    ApprovalDecision,
    ApproveRequest,
    AvailableAgents,
    ConversationSummary,
    MemoryItem,
    PendingApproval,
    RejectRequest,
    ReportExport,
    ReportRead,
    ReportSummary,
)
from app.schemas.common import ErrorResponse, Page, PageParams
from app.services import agent_service

_errors: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
}
router = APIRouter(prefix="/agents", tags=["agents"], responses=_errors)
admin = APIRouter(prefix="/admin/agents", tags=["admin"], responses=_errors)
PatientParam = Annotated[uuid.UUID | None, Query(description="Optional for patients (defaults to self)")]


@router.post(
    "/run",
    response_model=AgentRunRead,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit("agents:run", 10, 60))],
)
def run_agents(
    data: AgentRunCreate,
    user: CurrentUser,
    db: DbSession,
    ctx: Ctx,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=64)] = None,
) -> AgentRunRead:
    """Start a workflow from a free-text `request` (or an explicit `task`). Returns 202 immediately; poll
    `GET /agents/runs/{id}/status`. Repeating the same `Idempotency-Key` returns the same run."""
    run = agent_service.create_run(db, user, data, ctx, idempotency_key)
    return agent_service.to_read(db, user, run)


@router.get("/runs", response_model=Page[AgentRunSummary])
def list_runs(
    user: CurrentUser,
    db: DbSession,
    params: Annotated[PageParams, Depends()],
    patient_id: PatientParam = None,
    status_filter: Annotated[AgentRunStatus | None, Query(alias="status")] = None,
    conversation_id: uuid.UUID | None = None,
) -> Page[AgentRunSummary]:
    items, total = agent_service.list_runs(db, user, params, patient_id, status_filter, conversation_id)
    return Page(
        items=[AgentRunSummary.model_validate(i) for i in items],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/runs/{run_id}", response_model=AgentRunRead)
def get_run(run_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AgentRunRead:
    """Status, intent, selected agents, result (a *draft* while awaiting approval), safety verdict and approval."""
    return agent_service.to_read(db, user, agent_service.get_run(db, user, run_id))


@router.get("/runs/{run_id}/status", response_model=AgentRunStatusRead)
def get_status(run_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AgentRunStatusRead:
    """The real state of each step (from the execution trace), for live progress."""
    return agent_service.run_status(db, user, run_id)


@router.get("/runs/{run_id}/trace", response_model=AgentTraceRead)
def get_trace(run_id: uuid.UUID, user: CurrentUser, db: DbSession) -> AgentTraceRead:
    """Execution events and tool executions: names, statuses, timings, attempts, tokens, coded errors. Tool
    arguments are recorded as names and kinds only."""
    return agent_service.trace(db, user, run_id)


@router.post("/runs/{run_id}/approve", response_model=AgentRunRead)
def approve(run_id: uuid.UUID, data: ApproveRequest, user: CurrentUser, db: DbSession, ctx: Ctx) -> AgentRunRead:
    """Approve the pending action. Only the bound approver, before expiry, for the exact `data_hash` reviewed."""
    run = agent_service.decide(db, user, run_id, "approve", data.note, data.data_hash, ctx, require_hash=True)
    return agent_service.to_read(db, user, run)


@router.post("/runs/{run_id}/reject", response_model=AgentRunRead)
def reject(run_id: uuid.UUID, data: RejectRequest, user: CurrentUser, db: DbSession, ctx: Ctx) -> AgentRunRead:
    return agent_service.to_read(db, user, agent_service.decide(db, user, run_id, "reject", data.note, None, ctx))


@router.post("/runs/{run_id}/approval", response_model=AgentRunRead, deprecated=True)
def decide(run_id: uuid.UUID, data: ApprovalDecision, user: CurrentUser, db: DbSession, ctx: Ctx) -> AgentRunRead:
    """(v1) Approve or reject; prefer `/approve` and `/reject`."""
    run = agent_service.decide(db, user, run_id, data.decision, data.note, data.data_hash, ctx)
    return agent_service.to_read(db, user, run)


@router.post("/runs/{run_id}/cancel", response_model=AgentRunRead)
def cancel(run_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> AgentRunRead:
    return agent_service.to_read(db, user, agent_service.cancel(db, user, run_id, ctx))


@router.post("/runs/{run_id}/resume", response_model=AgentRunRead)
def resume(run_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> AgentRunRead:
    """Continue a crashed or stalled workflow from its last checkpoint (finished steps are not repeated)."""
    return agent_service.to_read(db, user, agent_service.resume(db, user, run_id, ctx))


@router.get("/approvals/pending", response_model=list[PendingApproval])
def pending_approvals(user: CurrentUser, db: DbSession) -> list[PendingApproval]:
    """Approval requests waiting for *your* decision."""
    return agent_service.pending_approvals(db, user)


@router.get("/available", response_model=AvailableAgents)
def available(_: CurrentUser, db: DbSession) -> AvailableAgents:
    """The six agents, their tools and whether each can work fully right now (models, library, language model)."""
    return agent_service.available_agents(db)


@router.get("/metrics", response_model=AgentMetrics)
def my_metrics(user: CurrentUser, db: DbSession, days: Annotated[int, Query(ge=1, le=90)] = 30) -> AgentMetrics:
    """Measured performance of your own workflows (administrators: all workflows, operational data only)."""
    return agent_service.metrics(db, days, None if user.role.value == "admin" else user.id)


@router.get("/conversations", response_model=Page[ConversationSummary])
def conversations(
    user: CurrentUser, db: DbSession, params: Annotated[PageParams, Depends()]
) -> Page[ConversationSummary]:
    items, total = agent_service.conversations(db, user, params)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.get("/reports", response_model=Page[ReportSummary])
def list_reports(
    user: CurrentUser, db: DbSession, params: Annotated[PageParams, Depends()], patient_id: PatientParam = None
) -> Page[ReportSummary]:
    items, total = agent_service.list_reports(db, user, params, patient_id)
    return Page(
        items=[ReportSummary.model_validate(i) for i in items],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.get("/reports/{report_id}", response_model=ReportRead)
def get_report(report_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ReportRead:
    return agent_service.get_report(db, user, report_id)


@router.get("/reports/{report_id}/export", response_model=ReportExport)
def export_report(
    report_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx, format: Literal["json", "markdown"] = "markdown"
) -> ReportExport:
    """Download the report (to you only; sharing with someone else needs the patient's approval)."""
    return agent_service.export_report(db, user, report_id, format, ctx)


@router.delete("/reports/{report_id}/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_share(report_id: uuid.UUID, share_id: uuid.UUID, user: CurrentUser, db: DbSession, ctx: Ctx) -> Response:
    agent_service.revoke_share(db, user, report_id, share_id, ctx)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/memory", response_model=list[MemoryItem])
def list_memory(user: CurrentUser, db: DbSession, patient_id: PatientParam = None) -> list[MemoryItem]:
    """Snapshots kept between summaries. Only stored while the patient consents to AI memory."""
    return agent_service.list_memory(db, user, patient_id)


@router.delete("/memory", status_code=status.HTTP_204_NO_CONTENT)
def clear_memory(user: CurrentUser, db: DbSession, ctx: Ctx, patient_id: PatientParam = None) -> Response:
    agent_service.clear_memory(db, user, patient_id, ctx)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/graph")
def workflow_graph(_: CurrentUser) -> dict[str, str]:
    """The workflow as a Mermaid diagram (nodes, parallel fan-out, conditional routes, the approval pause)."""
    return {"mermaid": graph_mod.mermaid()}


# ------------------------------------------------------------------ administrators: operations only


@admin.get("/metrics", response_model=AgentMetrics)
def metrics(_: AdminUser, db: DbSession, days: Annotated[int, Query(ge=1, le=90)] = 7) -> AgentMetrics:
    return agent_service.metrics(db, days)


@admin.get("/runs", response_model=Page[AgentRunOps])
def ops_runs(_: AdminUser, db: DbSession, params: Annotated[PageParams, Depends()]) -> Page[AgentRunOps]:
    items, total = agent_service.ops_runs(db, params)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@admin.get("/runs/{run_id}/trace", response_model=AgentTraceRead)
def ops_trace(run_id: uuid.UUID, _: AdminUser, db: DbSession) -> AgentTraceRead:
    return agent_service.ops_trace(db, run_id)


@admin.post("/retention")
def retention(_: AdminUser, db: DbSession) -> dict[str, int]:
    """Apply retention now: expire overdue approvals, delete finished runs older than AGENT_RETENTION_DAYS."""
    return agent_service.purge_expired(db)
