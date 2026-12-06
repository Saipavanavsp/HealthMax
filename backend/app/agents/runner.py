"""Executes workflows: start, resume after an approval decision, recover after a crash, cancel.

``submit`` runs a workflow in a bounded background pool (``AGENT_MAX_CONCURRENT_RUNS``), or inline when
``AGENT_EXECUTION=inline`` (tests). The run row is the source of truth for status; the LangGraph checkpoint holds
the in-flight state. Inside one run, independent agents run in parallel up to ``AGENT_MAX_PARALLEL_AGENTS``.
"""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from sqlalchemy import func, select

from app.agents import graph as graph_mod
from app.agents.nodes import Deps
from app.agents.state import InvalidStateUpdate
from app.agents.tools import CallContext, RunCancelled
from app.agents.tools.executor import ToolExecutor
from app.agents.tracing import Tracer
from app.core import leases, metrics
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.telemetry import tracer as otel_tracer
from app.db.session import get_sessionmaker
from app.models.agents import (
    TERMINAL_STATUSES,
    AgentRun,
    AgentRunStatus,
    AgentToolExecution,
    ApprovalStatus,
)

log = get_logger("app.agents")

_executor: ThreadPoolExecutor | None = None

OUTCOME_STATUS = {
    "completed": AgentRunStatus.COMPLETED,
    "rejected": AgentRunStatus.REJECTED,
    "blocked": AgentRunStatus.BLOCKED,
    "expired": AgentRunStatus.EXPIRED,
}
OUTCOME_ERRORS = {
    "denied": ("not_authorized", "The request was not authorised."),
    "access_revoked": ("access_revoked", "The requester no longer has access to this patient."),
    "safety_failed": ("safety_failed", "The safety check could not complete, so nothing was released."),
}


def _pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(
            max_workers=get_settings().agent_max_concurrent_runs, thread_name_prefix="agent-run"
        )
    return _executor


def shutdown() -> None:
    """Graceful stop: cancel queued workflows (they stay ``queued`` and are re-queued at the next start by
    ``recover_interrupted``); running ones continue from their checkpoint after a restart if they are cut off."""
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None


def queue_depth() -> int:
    """Workflows waiting for a worker (an operational count for metrics)."""
    ex = _executor
    return ex._work_queue.qsize() if ex is not None else 0


_queued: set[uuid.UUID] = set()  # runs waiting in this process's pool (no double queueing by the sweeper)
_queued_lock = threading.Lock()


def _execute_queued(run_id: uuid.UUID, resume: dict[str, Any] | None) -> None:
    try:
        execute(run_id, resume)
    finally:
        with _queued_lock:
            _queued.discard(run_id)


def submit(run_id: uuid.UUID, resume: dict[str, Any] | None = None) -> None:
    if get_settings().agent_execution == "inline":
        execute(run_id, resume)
        return
    with _queued_lock:
        if resume is None and run_id in _queued:
            return
        _queued.add(run_id)
    _pool().submit(_execute_queued, run_id, resume)


def recover_interrupted() -> int:
    """Re-queue workflows that were running or queued when their worker stopped (startup, and periodically from
    every replica - P7-23). Only runs whose lease is free or expired are taken, and ``execute`` claims the lease
    before doing anything, so two replicas never run the same workflow at once.

    They continue from their last checkpoint, so finished steps are not repeated (re-executed steps are idempotent:
    the report and approval rows are reused). Runs waiting for an approver are left alone; nothing is approved or
    released here.
    """
    with get_sessionmaker()() as db:
        ids = list(
            db.scalars(
                select(AgentRun.id).where(
                    AgentRun.status.in_([AgentRunStatus.QUEUED, AgentRunStatus.RUNNING]),
                    AgentRun.cancel_requested.is_(False),
                    leases.available(AgentRun),
                )
            )
        )
    for rid in ids:
        submit(rid)
    if ids:
        log.info("agents.recovered", count=len(ids))
    return len(ids)


def _cancel_check(run_id: uuid.UUID) -> Any:
    last = [0.0, False]

    def cancelled() -> bool:
        now = time.monotonic()
        if now - last[0] > 0.5:  # at most two lookups per second
            with get_sessionmaker()() as db:
                last[1] = bool(db.scalar(select(AgentRun.cancel_requested).where(AgentRun.id == run_id)))
            last[0] = now
        return bool(last[1])

    return cancelled


def initial_state(run: AgentRun) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    return {
        "run_id": str(run.id),
        "conversation_id": str(run.conversation_id) if run.conversation_id else None,
        "authenticated_user_id": str(run.requested_by_id),
        "patient_id": str(run.patient_id) if run.patient_id else None,
        "request": run.request or run.question or "",
        "task": run.task.value,
        "options": dict(run.options or {}),
        "created_at": now,
        "updated_at": now,
        "warnings": [],
        "errors": [],
    }


def _date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _apply(run: AgentRun, out: dict[str, Any], status: AgentRunStatus) -> None:
    intent, plan, content = out.get("intent") or {}, out.get("plan") or {}, out.get("report_content") or {}
    run.intent = intent.get("name") or run.intent
    run.route = list(out.get("selected_agents") or run.route or [])
    run.report_type = plan.get("report_type") or run.report_type
    period = content.get("period") or {}
    if isinstance(period, dict):
        run.period_start, run.period_end = (
            _date(period.get("start")) or run.period_start,
            _date(period.get("end")) or run.period_end,
        )
    run.authorization_status = out.get("authorization_status") or run.authorization_status
    run.consent_status = out.get("consent_status") or run.consent_status
    sr = out.get("safety_results")
    run.safety = sr
    run.safety_outcome = (sr or {}).get("verdict")
    run.human_approval_status = out.get("human_approval_status") or run.human_approval_status
    run.retry_count = int(out.get("retry_count") or 0)
    run.memory_used = bool(out.get("memory"))
    if status is AgentRunStatus.AWAITING_APPROVAL:
        run.result = {**content, "draft": True}  # visible to the requester and the approver only
    elif status is AgentRunStatus.COMPLETED:
        run.result = out.get("final")
    else:
        run.result = None  # declined, blocked, expired or failed: nothing is released
    if out.get("authorization_status") == "denied":
        run.error = (out.get("authorization_reason") or "The request was not authorised.")[:500]


def execute(run_id: uuid.UUID, resume: dict[str, Any] | None = None) -> None:
    """Run (or continue) one workflow, holding its lease so no other replica runs it at the same time."""
    if not leases.claim(AgentRun, run_id):
        log.info("agents.claim_skipped", run_id=str(run_id))  # another worker owns it right now
        return
    try:
        _execute(run_id, resume)
    finally:
        leases.release(AgentRun, run_id)


def _decided_wakeup(run: AgentRun) -> dict[str, Any] | None:
    """A run re-queued after its approver decided, whose resume signal was lost with the worker that should have
    delivered it (crash, or another replica). The signal carries no decision - ``human_approval`` reads the decision
    from the approval row and re-validates every binding - so re-sending it cannot approve anything."""
    ap = run.approval
    decided = (ApprovalStatus.APPROVED, ApprovalStatus.REJECTED, ApprovalStatus.EXPIRED)
    if run.status in (AgentRunStatus.QUEUED, AgentRunStatus.RUNNING) and ap is not None and ap.status in decided:
        return {"approval_id": str(ap.id)}
    return None


def _execute(run_id: uuid.UUID, resume: dict[str, Any] | None = None) -> None:
    s = get_settings()
    with get_sessionmaker()() as db:
        run = db.get(AgentRun, run_id)
        if run is None or run.status in TERMINAL_STATUSES:
            return
        if resume is None and run.status is AgentRunStatus.AWAITING_APPROVAL:
            return  # waits for the approver
        wakeup = _decided_wakeup(run) if resume is None else None
        run.status = AgentRunStatus.RUNNING
        run.started_at = run.started_at or datetime.now(UTC)
        run.attempts += 1
        db.commit()
        requester_id, request_id, state0 = run.requested_by_id, run.request_id, initial_state(run)
        patient_id = run.patient_id

    tracer = Tracer(run_id)
    cc = CallContext(user_id=requester_id, run_id=run_id, request_id=request_id, patient_id=patient_id)
    cancelled = _cancel_check(run_id)
    deadline = time.monotonic() + s.agent_run_timeout_seconds
    tools = ToolExecutor(cc, tracer, deadline, cancelled)
    deps = Deps(run_id, requester_id, cc, tracer, tools, deadline, cancelled)
    config: RunnableConfig = {
        "configurable": {"thread_id": str(run_id), "deps": deps},
        "recursion_limit": 40,
        "max_concurrency": max(1, s.agent_max_parallel_agents),
    }

    g = graph_mod.graph()
    status, error_code, error = AgentRunStatus.FAILED, None, None
    out: dict[str, Any] | None = None
    span = otel_tracer().start_span(
        "agent.run", attributes={"healthmax.run_id": str(run_id), "healthmax.resume": resume is not None}
    )
    try:
        if resume is not None:
            out = g.invoke(Command[Any](resume=resume), config)
        else:
            snapshot = g.get_state(config)
            if wakeup is not None and any(t.interrupts for t in snapshot.tasks):
                tracer.step("supervisor", "router", "resume_after_decision", "ok")
                out = g.invoke(Command[Any](resume=wakeup), config)
            elif snapshot.next:  # crash recovery: continue from the last checkpoint instead of starting again
                tracer.step(
                    "supervisor", "router", "resume_from_checkpoint", "ok", detail={"next": list(snapshot.next)}
                )
                out = g.invoke(None, config)
            else:
                out = g.invoke(state0, config)
        if out.get("__interrupt__"):
            status = AgentRunStatus.AWAITING_APPROVAL
        else:
            outcome = out.get("outcome") or ""
            status = OUTCOME_STATUS.get(outcome, AgentRunStatus.FAILED)
            if outcome in OUTCOME_ERRORS:
                error_code, error = OUTCOME_ERRORS[outcome]
            elif status is AgentRunStatus.FAILED:
                error_code, error = "workflow_error", "The workflow ended without a result."
    except RunCancelled:
        status = AgentRunStatus.CANCELLED
    except InvalidStateUpdate as exc:  # fail closed on malformed state
        log.error("agent.invalid_state", run_id=str(run_id), error=str(exc)[:200])
        error_code, error = "invalid_state", "The workflow produced invalid intermediate data and was stopped."
    except Exception as exc:
        log.exception("agent.run_failed", run_id=str(run_id), error_type=type(exc).__name__)
        error_code, error = "workflow_error", f"The workflow stopped unexpectedly ({type(exc).__name__})."
    span.set_attribute("healthmax.status", status.value)
    span.end()

    with get_sessionmaker()() as db:
        run = db.get(AgentRun, run_id)
        if run is None:
            return
        if run.status is AgentRunStatus.CANCELLED:  # cancelled while waiting for the approver
            status = AgentRunStatus.CANCELLED
        run.status = status
        run.error_code, run.error = error_code, error
        if out is not None:
            _apply(run, out, status)
            if error_code and out.get("authorization_status") != "denied":
                run.error = error
        tokens = db.execute(
            select(
                func.coalesce(func.sum(AgentToolExecution.input_tokens), 0),
                func.coalesce(func.sum(AgentToolExecution.output_tokens), 0),
            ).where(AgentToolExecution.run_id == run_id)
        ).one()
        run.input_tokens, run.output_tokens = int(tokens[0]), int(tokens[1])
        if tools.usage["input_tokens"] or tools.usage["output_tokens"]:
            from app.rag import llm as llm_mod

            info = llm_mod.provider_info()
            if info:
                run.llm_provider, run.llm_model = info.provider, info.model
        if status in TERMINAL_STATUSES:
            run.finished_at = datetime.now(UTC)
            if run.started_at:
                started = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=UTC)
                run.duration_ms = int((run.finished_at - started).total_seconds() * 1000)
            if run.approval is not None and run.approval.status is ApprovalStatus.PENDING:
                run.approval.status = (
                    ApprovalStatus.EXPIRED if status is AgentRunStatus.EXPIRED else ApprovalStatus.REJECTED
                )
                run.approval.note = run.approval.note or "Closed without a decision."
        db.commit()
    # Checkpoints hold health data, so they are kept only while needed: a crashed run keeps its checkpoint (for at
    # most 24 h, see agent_service) so it can resume without repeating finished steps.
    metrics.agent_runs.inc(status=status.value)
    metrics.agent_duration.observe(time.monotonic() - (deadline - s.agent_run_timeout_seconds), status=status.value)
    if status in TERMINAL_STATUSES and error_code != "workflow_error":
        graph_mod.delete_thread(str(run_id))
    tracer.step("supervisor", "router", "run_status", "ok", detail={"status": status.value})
