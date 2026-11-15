"""Agent workflows: who may start, view, approve, cancel or resume them; reports; memory; metrics; retention.

Access rules (on top of the care-relationship policy in access_control.py):

* Start: anyone with READ access to the patient (patients default to themselves). Administrators cannot run
  agents on patient data. A request without a patient only uses the shared library and the user's own documents.
* View a run: the requester, the patient, healthcare professionals with WRITE access to the patient, and the
  approver of its pending action.
* Approve or reject: only the approver bound to the approval (the patient for sharing; the requester or the
  patient for recording a report), while they still have access, before it expires, and - for approval - for
  the exact content hash they reviewed. Expired approvals are closed as expired, never approved.
* Cancel: the requester or the patient. Resume (after a crash or a stall): the requester.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents import graph as graph_mod
from app.agents import runner
from app.agents.tools import SPECS
from app.core.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError, PermissionDeniedError, RateLimitedError
from app.core.logging import get_logger
from app.core.security import utcnow
from app.models.agents import (
    TERMINAL_STATUSES,
    AgentApproval,
    AgentMemory,
    AgentReport,
    AgentReportShare,
    AgentRun,
    AgentRunEvent,
    AgentRunStatus,
    AgentTask,
    AgentToolExecution,
    ApprovalStatus,
)
from app.models.user import Role, User
from app.schemas.agents import (
    AgentApprovalRead,
    AgentMetrics,
    AgentRunCreate,
    AgentRunOps,
    AgentRunRead,
    AgentRunStatusRead,
    AgentState,
    AgentTraceRead,
    AvailableAgent,
    AvailableAgents,
    ConversationSummary,
    MemoryItem,
    PendingApproval,
    ReportExport,
    ReportRead,
    ReportShareRead,
)
from app.schemas.common import PageParams
from app.services import audit_service, notification_service, report_service
from app.services.access_control import Access, can_access_patient
from app.services.context import RequestContext
from app.services.measurement_service import resolve_patient

log = get_logger("app.agents")

PATIENT_TASKS = {
    AgentTask.HEALTH_SUMMARY,
    AgentTask.REPORT,
    AgentTask.ML_CHECK,
    AgentTask.MONITORING,
    AgentTask.ML_ANALYSIS,
    AgentTask.SHARE_REPORT,
}
MAX_ACTIVE_RUNS_PER_USER = 3
FAILED_CHECKPOINT_RETENTION = timedelta(hours=24)
STEP_ORDER = (
    "authorize",
    "classify_intent",
    "plan",
    "monitoring",
    "ml",
    "document",
    "research",
    "aggregate",
    "report",
    "safety",
    "prepare_action",
    "human_approval",
    "finalize",
)


def _aware(dt: datetime | None) -> datetime | None:
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=UTC))


# ------------------------------------------------------------------ permissions


def _can_view(db: Session, actor: User, run: AgentRun) -> bool:
    if run.requested_by_id == actor.id:
        return True
    if run.approval is not None and run.approval.approver_user_id == actor.id:
        return True
    if run.patient_id is None:
        return False
    if actor.id == run.patient_id:
        return True
    return actor.role is Role.PROFESSIONAL and can_access_patient(db, actor, run.patient_id, Access.WRITE)


def _approver_has_access(db: Session, actor: User, approval: AgentApproval) -> bool:
    if approval.patient_id is None or not actor.is_active:
        return False
    return actor.id == approval.patient_id or can_access_patient(db, actor, approval.patient_id, Access.WRITE)


def _can_decide(db: Session, actor: User, run: AgentRun) -> bool:
    ap = run.approval
    if run.status is not AgentRunStatus.AWAITING_APPROVAL or ap is None or ap.status is not ApprovalStatus.PENDING:
        return False
    exp = _aware(ap.expires_at)
    return ap.approver_user_id == actor.id and (exp is None or exp > utcnow()) and _approver_has_access(db, actor, ap)


def _last_activity(db: Session, run: AgentRun) -> datetime:
    last = db.scalar(select(func.max(AgentRunEvent.started_at)).where(AgentRunEvent.run_id == run.id))
    candidates = [t for t in (last, run.updated_at, run.created_at) if t is not None]
    return max(t if t.tzinfo else t.replace(tzinfo=UTC) for t in candidates)


def _stalled(db: Session, run: AgentRun) -> bool:
    if run.status not in (AgentRunStatus.RUNNING, AgentRunStatus.QUEUED):
        return False
    limit = timedelta(seconds=get_settings().agent_run_timeout_seconds + 60)
    return utcnow() - _last_activity(db, run) > limit


def _resumable(db: Session, run: AgentRun) -> bool:
    if run.status is AgentRunStatus.FAILED and run.error_code == "workflow_error":
        return run.finished_at is not None and utcnow() - _aware(run.finished_at) < FAILED_CHECKPOINT_RETENTION  # type: ignore[operator]
    return _stalled(db, run)


def approval_read(db: Session, actor: User, ap: AgentApproval) -> AgentApprovalRead:
    out = AgentApprovalRead.model_validate(ap)
    out.can_decide = _can_decide(db, actor, ap.run)
    return out


def to_read(db: Session, actor: User, run: AgentRun) -> AgentRunRead:
    out = AgentRunRead.model_validate(run)
    out.approval = approval_read(db, actor, run.approval) if run.approval else None
    out.is_draft = run.status is AgentRunStatus.AWAITING_APPROVAL
    out.can_approve = _can_decide(db, actor, run)
    out.can_cancel = run.status not in TERMINAL_STATUSES and actor.id in (run.requested_by_id, run.patient_id)
    out.stalled = _stalled(db, run)
    out.can_resume = actor.id == run.requested_by_id and _resumable(db, run)
    return out


def _get_visible(db: Session, actor: User, run_id: uuid.UUID) -> AgentRun:
    expire_approvals(db)
    run = db.get(AgentRun, run_id)
    if run is None or not _can_view(db, actor, run):
        raise NotFoundError("Workflow run not found.")
    return run


# ------------------------------------------------------------------ approval expiry (never auto-approved)


def expire_approvals(db: Session) -> int:
    """Close pending approvals past their expiry: the approval and its run become ``expired`` and the paused
    checkpoint is deleted. Nothing is recorded or shared."""
    now = utcnow()
    rows = db.scalars(
        select(AgentApproval).where(
            AgentApproval.status == ApprovalStatus.PENDING,
            AgentApproval.expires_at.is_not(None),
            AgentApproval.expires_at <= now,
        )
    ).all()
    for ap in rows:
        ap.status, ap.note = ApprovalStatus.EXPIRED, ap.note or "Expired without a decision."
        run = ap.run
        if run.status not in TERMINAL_STATUSES:
            run.status, run.finished_at, run.human_approval_status = AgentRunStatus.EXPIRED, now, "expired"
            run.result = None
        notification_service.on_approval_decided(db, ap, run.requested_by_id, "expired")
        graph_mod.delete_thread(str(run.id))
        seq = (db.scalar(select(func.max(AgentRunEvent.seq)).where(AgentRunEvent.run_id == run.id)) or 0) + 1
        db.add(
            AgentRunEvent(
                run_id=run.id,
                seq=seq,
                agent="human_approval",
                kind="approval",
                name="expired",
                status="rejected",
                started_at=now,
                finished_at=now,
                error_type="expired",
                detail={},
            )
        )
    if rows:
        db.commit()
    return len(rows)


# ------------------------------------------------------------------ lifecycle


def _expire_failed_checkpoints(db: Session, user_id: uuid.UUID) -> None:
    """Failed runs keep their checkpoint for a day so they can be resumed; after that it is deleted."""
    cutoff = utcnow() - FAILED_CHECKPOINT_RETENTION
    for run in db.scalars(
        select(AgentRun).where(
            AgentRun.requested_by_id == user_id,
            AgentRun.status == AgentRunStatus.FAILED,
            AgentRun.error_code == "workflow_error",
            AgentRun.finished_at < cutoff,
        )
    ):
        graph_mod.delete_thread(str(run.id))
        run.error_code = "workflow_error_expired"


def request_hash(patient_id: uuid.UUID | None, data: AgentRunCreate) -> str:
    body = {
        "task": data.task.value,
        "request": data.request,
        "patient_id": str(patient_id) if patient_id else None,
        "conversation_id": str(data.conversation_id) if data.conversation_id else None,
        "options": data.options.model_dump(mode="json"),
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _resolve_patient(db: Session, actor: User, data: AgentRunCreate) -> uuid.UUID | None:
    if data.patient_id is None and actor.role is not Role.PATIENT and data.task not in PATIENT_TASKS:
        return None  # library and own-document questions need no patient
    if actor.role is Role.ADMIN:
        raise PermissionDeniedError("Administrators cannot run agents on patient data.")
    return resolve_patient(db, actor, data.patient_id, Access.READ).id


def create_run(
    db: Session, actor: User, data: AgentRunCreate, ctx: RequestContext, idempotency_key: str | None = None
) -> AgentRun:
    patient_id = _resolve_patient(db, actor, data)
    key = data.idempotency_key or idempotency_key
    rhash = request_hash(patient_id, data)
    if key:
        existing = db.scalar(
            select(AgentRun).where(AgentRun.requested_by_id == actor.id, AgentRun.idempotency_key == key)
        )
        if existing is not None:
            if existing.request_hash != rhash:
                raise ConflictError("This idempotency key was already used for a different request.")
            return existing
    active = db.scalar(
        select(func.count()).where(
            AgentRun.requested_by_id == actor.id,
            AgentRun.status.in_([AgentRunStatus.QUEUED, AgentRunStatus.RUNNING]),
        )
    )
    if (active or 0) >= MAX_ACTIVE_RUNS_PER_USER:
        raise RateLimitedError(f"You already have {active} workflows running. Wait for one to finish.")
    if data.conversation_id is not None:
        owner = db.scalar(
            select(AgentRun.requested_by_id).where(AgentRun.conversation_id == data.conversation_id).limit(1)
        )
        if owner is not None and owner != actor.id:
            raise NotFoundError("Conversation not found.")
    _expire_failed_checkpoints(db, actor.id)
    run = AgentRun(
        requested_by_id=actor.id,
        patient_id=patient_id,
        task=data.task,
        request=data.request,
        question=data.question,
        conversation_id=data.conversation_id or uuid.uuid4(),
        options=data.options.model_dump(mode="json"),
        request_id=ctx.request_id,
        idempotency_key=key,
        request_hash=rhash,
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:  # a concurrent request with the same key won the race
        db.rollback()
        existing = db.scalar(
            select(AgentRun).where(AgentRun.requested_by_id == actor.id, AgentRun.idempotency_key == key)
        )
        if existing is None or existing.request_hash != rhash:
            raise ConflictError("This idempotency key was already used for a different request.") from None
        return existing
    audit_service.record(
        db,
        "agent.run_created",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="agent_run",
        resource_id=run.id,
        details={"task": data.task.value, "patient_scoped": patient_id is not None},
    )
    db.commit()
    runner.submit(run.id)
    db.expire_all()
    return db.get(AgentRun, run.id)  # type: ignore[return-value]


def get_run(db: Session, actor: User, run_id: uuid.UUID) -> AgentRun:
    return _get_visible(db, actor, run_id)


def list_runs(
    db: Session,
    actor: User,
    params: PageParams,
    patient_id: uuid.UUID | None,
    status: AgentRunStatus | None,
    conversation_id: uuid.UUID | None = None,
) -> tuple[list[AgentRun], int]:
    expire_approvals(db)
    conds = [AgentRun.requested_by_id == actor.id]
    if actor.role is Role.PATIENT:
        conds.append(AgentRun.patient_id == actor.id)
    if patient_id is not None and actor.role is Role.PROFESSIONAL:
        if not can_access_patient(db, actor, patient_id, Access.WRITE):
            raise NotFoundError("Patient not found.")
        conds.append(AgentRun.patient_id == patient_id)
    stmt = select(AgentRun).where(or_(*conds))
    if patient_id is not None:
        stmt = stmt.where(AgentRun.patient_id == patient_id)
    if status is not None:
        stmt = stmt.where(AgentRun.status == status)
    if conversation_id is not None:
        stmt = stmt.where(AgentRun.conversation_id == conversation_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(AgentRun.created_at.desc()).offset(params.offset).limit(params.page_size))
    return list(items), total


def run_status(db: Session, actor: User, run_id: uuid.UUID) -> AgentRunStatusRead:
    """Real per-step states from the execution trace (nothing is simulated)."""
    run = _get_visible(db, actor, run_id)
    latest: dict[str, AgentRunEvent] = {}
    for e in run.events:
        if e.kind in ("agent", "router", "approval") and e.name not in ("run_status", "resume_from_checkpoint"):
            latest[e.agent if e.kind in ("agent", "approval") else e.name] = e
    expected = ["authorize", "classify_intent", "plan", *run.route, "aggregate", "report", "safety"]
    agents = []
    for name in [*expected, *(k for k in latest if k not in expected)]:
        ev = latest.get(name)
        if ev is None:
            if name in STEP_ORDER:
                agents.append(AgentState(agent=name, status="pending"))
            continue
        agents.append(
            AgentState(
                agent=name,
                status=ev.status,
                started_at=ev.started_at,
                finished_at=ev.finished_at,
                duration_ms=ev.duration_ms if ev.finished_at else None,
                error_type=ev.error_type,
            )
        )
    return AgentRunStatusRead(
        id=run.id,
        status=run.status,
        intent=run.intent,
        route=list(run.route or []),
        agents=agents,
        safety_outcome=run.safety_outcome,
        human_approval_status=run.human_approval_status,
        error_code=run.error_code,
        updated_at=run.updated_at,
    )


def trace(db: Session, actor: User, run_id: uuid.UUID) -> AgentTraceRead:
    from app.schemas.agents import AgentRunEventRead, AgentToolExecutionRead

    run = _get_visible(db, actor, run_id)
    return AgentTraceRead(
        run_id=run.id,
        status=run.status,
        events=[AgentRunEventRead.model_validate(e) for e in run.events],
        tool_executions=[AgentToolExecutionRead.model_validate(t) for t in run.tool_executions],
    )


def decide(
    db: Session,
    actor: User,
    run_id: uuid.UUID,
    decision: str,
    note: str | None,
    data_hash: str | None,
    ctx: RequestContext,
    require_hash: bool = False,
) -> AgentRun:
    run = _get_visible(db, actor, run_id)
    if run.approval is not None and run.approval.status is ApprovalStatus.EXPIRED:
        raise ConflictError("This approval request has expired. Start the workflow again if it is still needed.")
    if run.status is not AgentRunStatus.AWAITING_APPROVAL or run.approval is None:
        raise ConflictError("This workflow is not waiting for a decision.")
    approval = db.get(AgentApproval, run.approval.id, with_for_update=True)
    if approval is None or approval.status is not ApprovalStatus.PENDING:
        raise ConflictError("A decision has already been recorded.")
    if approval.approver_user_id != actor.id or not _approver_has_access(db, actor, approval):
        audit_service.record(
            db,
            "agent.approval_denied",
            ctx=ctx,
            actor_id=actor.id,
            resource_type="agent_run",
            resource_id=run.id,
            status="failure",
        )
        db.commit()
        raise PermissionDeniedError("Only the person this approval was requested from can decide.")
    if decision == "approve":
        if require_hash and not data_hash:
            raise AppError("Include the data_hash of the content you reviewed.")
        if data_hash is not None and data_hash != approval.data_hash:
            raise ConflictError("The content changed since you reviewed it. Review it again before approving.")
    now = utcnow()
    approval.status = ApprovalStatus.APPROVED if decision == "approve" else ApprovalStatus.REJECTED
    approval.decided_by_id, approval.decided_at, approval.note = actor.id, now, note
    notification_service.on_approval_decided(
        db, approval, run.requested_by_id, "approved" if decision == "approve" else "rejected"
    )
    run.status = AgentRunStatus.QUEUED  # resumes in the background; clients keep polling until it finishes
    audit_service.record(
        db,
        "agent.approval",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="agent_run",
        resource_id=run.id,
        details={"decision": decision, "action": approval.action.value},
    )
    db.commit()
    runner.submit(run.id, {"approval_id": str(approval.id)})
    db.expire_all()
    return db.get(AgentRun, run.id)  # type: ignore[return-value]


def pending_approvals(db: Session, actor: User) -> list[PendingApproval]:
    expire_approvals(db)
    rows = db.scalars(
        select(AgentApproval)
        .where(AgentApproval.approver_user_id == actor.id, AgentApproval.status == ApprovalStatus.PENDING)
        .order_by(AgentApproval.requested_at.desc())
    ).all()
    out = []
    for ap in rows:
        report = db.get(AgentReport, ap.report_id) if ap.report_id else None
        p = PendingApproval.model_validate(
            {
                **AgentApprovalRead.model_validate(ap).model_dump(),
                "run_status": ap.run.status,
                "requested_by_id": ap.run.requested_by_id,
                "report_title": report.title if report else None,
                "report_type": report.report_type if report else None,
            }
        )
        p.can_decide = _can_decide(db, actor, ap.run)
        out.append(p)
    return out


def cancel(db: Session, actor: User, run_id: uuid.UUID, ctx: RequestContext) -> AgentRun:
    run = _get_visible(db, actor, run_id)
    if actor.id not in (run.requested_by_id, run.patient_id):
        raise PermissionDeniedError("Only the requester or the patient can cancel this workflow.")
    if run.status in TERMINAL_STATUSES:
        raise ConflictError("This workflow has already finished.")
    if run.status is AgentRunStatus.RUNNING and not _stalled(db, run):
        run.cancel_requested = True  # the runner stops before its next step
    else:
        run.status = AgentRunStatus.CANCELLED
        run.finished_at = utcnow()
        if run.approval is not None and run.approval.status is ApprovalStatus.PENDING:
            run.approval.status = ApprovalStatus.REJECTED
            run.approval.note = "Cancelled before a decision."
        graph_mod.delete_thread(str(run.id))
    audit_service.record(db, "agent.cancel", ctx=ctx, actor_id=actor.id, resource_type="agent_run", resource_id=run.id)
    db.commit()
    return run


def resume(db: Session, actor: User, run_id: uuid.UUID, ctx: RequestContext) -> AgentRun:
    """Continue a crashed or stalled workflow from its last checkpoint (completed steps are not repeated)."""
    run = _get_visible(db, actor, run_id)
    if actor.id != run.requested_by_id:
        raise PermissionDeniedError("Only the requester can resume this workflow.")
    if not _resumable(db, run):
        raise ConflictError("This workflow cannot be resumed.")
    run.status, run.error_code, run.error, run.finished_at = AgentRunStatus.QUEUED, None, None, None
    audit_service.record(db, "agent.resume", ctx=ctx, actor_id=actor.id, resource_type="agent_run", resource_id=run.id)
    db.commit()
    runner.submit(run.id)
    db.expire_all()
    return db.get(AgentRun, run.id)  # type: ignore[return-value]


def conversations(db: Session, actor: User, params: PageParams) -> tuple[list[ConversationSummary], int]:
    rows = db.execute(
        select(AgentRun.conversation_id, func.count(), func.min(AgentRun.created_at), func.max(AgentRun.created_at))
        .where(AgentRun.requested_by_id == actor.id, AgentRun.conversation_id.is_not(None))
        .group_by(AgentRun.conversation_id)
        .order_by(func.max(AgentRun.created_at).desc())
    ).all()
    page = rows[params.offset : params.offset + params.page_size]
    out = []
    for cid, n, first, last in page:
        r0 = db.scalar(
            select(AgentRun)
            .where(AgentRun.conversation_id == cid, AgentRun.requested_by_id == actor.id)
            .order_by(AgentRun.created_at)
            .limit(1)
        )
        out.append(
            ConversationSummary(
                conversation_id=cid,
                runs=n,
                first_request=(r0.request or r0.question) if r0 else None,
                patient_id=r0.patient_id if r0 else None,
                started_at=first,
                last_at=last,
            )
        )
    return out, len(rows)


# ------------------------------------------------------------------ reports


def _report_read(db: Session, actor: User, r: AgentReport) -> ReportRead:
    out = ReportRead.model_validate(r)
    show_shares = actor.id in (r.patient_id, r.created_by_id) or (
        actor.role is Role.PROFESSIONAL
        and r.patient_id is not None
        and can_access_patient(db, actor, r.patient_id, Access.WRITE)
    )
    out.shares = [ReportShareRead.model_validate(s) for s in report_service.shares_of(db, r.id)] if show_shares else []
    out.can_share = r.patient_id is not None and r.status != "blocked" and show_shares
    return out


def list_reports(db: Session, actor: User, params: PageParams, patient_id: uuid.UUID | None) -> tuple[list, int]:
    return report_service.list_visible(db, actor, params, patient_id)


def get_report(db: Session, actor: User, report_id: uuid.UUID) -> ReportRead:
    return _report_read(db, actor, report_service.get_visible(db, actor, report_id))


def export_report(db: Session, actor: User, report_id: uuid.UUID, fmt: str, ctx: RequestContext) -> ReportExport:
    r = report_service.get_visible(db, actor, report_id)
    body = (
        report_service.to_markdown(r)
        if fmt == "markdown"
        else json.dumps(
            {
                "id": str(r.id),
                "title": r.title,
                "report_type": r.report_type,
                "content": r.content,
                "content_hash": r.content_hash,
            },
            default=str,
            indent=2,
        )
    )
    if r.patient_id and actor.id != r.patient_id:
        audit_service.record(
            db,
            "agent.report_export",
            ctx=ctx,
            actor_id=actor.id,
            resource_type="agent_report",
            resource_id=r.id,
            details={"format": fmt},
        )
        db.commit()
    return ReportExport(report_id=r.id, format=fmt, content_hash=r.content_hash, body=body)  # type: ignore[arg-type]


def revoke_share(db: Session, actor: User, report_id: uuid.UUID, share_id: uuid.UUID, ctx: RequestContext) -> None:
    """The patient can withdraw a share at any time (no approval needed to reduce disclosure)."""
    r = report_service.get_visible(db, actor, report_id)
    share = db.get(AgentReportShare, share_id)
    if share is None or share.report_id != r.id or share.revoked_at is not None:
        raise NotFoundError("Share not found.")
    if actor.id != r.patient_id:
        raise PermissionDeniedError("Only the patient can withdraw a share.")
    share.revoked_at = utcnow()
    audit_service.record(
        db, "agent.report_share_revoked", ctx=ctx, actor_id=actor.id, resource_type="agent_report", resource_id=r.id
    )
    db.commit()


# ------------------------------------------------------------------ memory (consent-gated)


def list_memory(db: Session, actor: User, patient_id: uuid.UUID | None) -> list[MemoryItem]:
    pid = resolve_patient(db, actor, patient_id, Access.READ).id
    rows = db.scalars(
        select(AgentMemory)
        .where(AgentMemory.user_id == actor.id, AgentMemory.patient_id == pid)
        .order_by(AgentMemory.created_at.desc())
    ).all()
    return [MemoryItem.model_validate(r, from_attributes=True) for r in rows]


def clear_memory(db: Session, actor: User, patient_id: uuid.UUID | None, ctx: RequestContext) -> int:
    pid = resolve_patient(db, actor, patient_id, Access.READ).id
    cond = AgentMemory.patient_id == pid
    if actor.id != pid:  # members clear what they hold; the patient clears everything kept about them
        cond = cond & (AgentMemory.user_id == actor.id)
    n = db.execute(delete(AgentMemory).where(cond)).rowcount or 0  # type: ignore[attr-defined]
    audit_service.record(
        db,
        "agent.memory_cleared",
        ctx=ctx,
        actor_id=actor.id,
        resource_type="patient",
        resource_id=pid,
        details={"items": n},
    )
    db.commit()
    return n


# ------------------------------------------------------------------ erasure, export, retention


def purge_user(db: Session, user_id: uuid.UUID) -> None:
    """Account erasure: workflows requested by or about the user, their checkpoints, reports, shares and memory.
    Caller commits."""
    runs = db.scalars(
        select(AgentRun.id).where((AgentRun.patient_id == user_id) | (AgentRun.requested_by_id == user_id))
    ).all()
    for rid in runs:
        graph_mod.delete_thread(str(rid))
    reports = db.scalars(
        select(AgentReport.id).where((AgentReport.patient_id == user_id) | (AgentReport.created_by_id == user_id))
    ).all()
    db.execute(
        delete(AgentReportShare).where(
            (AgentReportShare.recipient_id == user_id)
            | (AgentReportShare.patient_id == user_id)
            | AgentReportShare.report_id.in_(reports)
        )
    )
    db.execute(delete(AgentMemory).where((AgentMemory.user_id == user_id) | (AgentMemory.patient_id == user_id)))
    if runs:
        db.execute(delete(AgentApproval).where(AgentApproval.run_id.in_(runs)))
    db.execute(
        delete(AgentApproval).where(
            (AgentApproval.approver_user_id == user_id)
            | (AgentApproval.recipient_user_id == user_id)
            | AgentApproval.report_id.in_(reports)
        )
    )
    if reports:
        db.execute(delete(AgentReport).where(AgentReport.id.in_(reports)))
    if runs:
        db.execute(delete(AgentRunEvent).where(AgentRunEvent.run_id.in_(runs)))
        db.execute(delete(AgentToolExecution).where(AgentToolExecution.run_id.in_(runs)))
        db.execute(delete(AgentRun).where(AgentRun.id.in_(runs)))


def export_user(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    runs = [
        {
            "id": str(r.id),
            "task": r.task.value,
            "intent": r.intent,
            "status": r.status.value,
            "request": r.request or r.question,
            "created_at": r.created_at.isoformat(),
            "result": r.result,
        }
        for r in db.scalars(
            select(AgentRun)
            .where((AgentRun.patient_id == user_id) | (AgentRun.requested_by_id == user_id))
            .order_by(AgentRun.created_at)
        )
    ]
    reports = [
        {
            "id": str(r.id),
            "title": r.title,
            "report_type": r.report_type,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
            "content": r.content,
            "content_hash": r.content_hash,
        }
        for r in db.scalars(
            select(AgentReport)
            .where((AgentReport.patient_id == user_id) | (AgentReport.created_by_id == user_id))
            .order_by(AgentReport.created_at)
        )
    ]
    return {"runs": runs, "reports": reports}


def purge_expired(db: Session) -> dict[str, int]:
    """Retention: finished runs (with their trace) older than AGENT_RETENTION_DAYS are deleted; reports stay
    (they are part of the record once recorded; drafts are kept for their author). Checkpoints of finished runs
    are already deleted when they finish."""
    expired = expire_approvals(db)
    cutoff = utcnow() - timedelta(days=get_settings().agent_retention_days)
    old = db.scalars(
        select(AgentRun.id).where(
            AgentRun.status.in_([s.value for s in TERMINAL_STATUSES]), AgentRun.created_at < cutoff
        )
    ).all()
    if old:
        db.execute(delete(AgentRunEvent).where(AgentRunEvent.run_id.in_(old)))
        db.execute(delete(AgentToolExecution).where(AgentToolExecution.run_id.in_(old)))
        db.execute(delete(AgentApproval).where(AgentApproval.run_id.in_(old)))
        db.execute(delete(AgentMemory).where(AgentMemory.run_id.in_(old)))
        db.execute(delete(AgentRun).where(AgentRun.id.in_(old)))
        for rid in old:
            graph_mod.delete_thread(str(rid))
    db.commit()
    return {"approvals_expired": expired, "runs_deleted": len(old)}


# ------------------------------------------------------------------ available agents


AGENT_INFO = {
    "monitoring": ("Health Monitoring", "Trends, threshold crossings, provenance and missing days of measurements."),
    "ml": (
        "ML",
        "Unusual-change analysis, fall-like events (human review) and activity recognition, with model "
        "versions and data provenance.",
    ),
    "document": ("Document Intelligence", "Answers from the documents you may open, with verified citations."),
    "research": ("Research", "Evidence from approved sources (the shared library; PubMed only if approved)."),
    "report": ("Report Generation", "Daily, weekly, monthly, activity, anomaly, document and combined reports."),
    "safety": ("Safety and Validation", "Checks every result before release and can reject it."),
}


def available_agents(db: Session) -> AvailableAgents:
    from app.agents.provenance import provenance
    from app.models.documents import Document, DocumentStatus, Visibility
    from app.rag import llm as llm_mod

    s = get_settings()
    info = llm_mod.provider_info()
    llm = {
        "configured": info is not None,
        "provider": info.provider if info else None,
        "model": info.model if info else None,
        "external": bool(info and info.external),
        "external_approved": s.llm_external_processing_approved,
    }
    notes: dict[str, list[str]] = defaultdict(list)
    status: dict[str, str] = {}
    models = {m: provenance(m) for m in ("anomaly", "fall", "har")}
    missing = [m for m, p in models.items() if not p.get("available")]
    if missing:
        notes["ml"].append("Not installed: " + ", ".join(missing))
    if models["fall"].get("synthetic_training_data"):
        notes["ml"].append(
            "The fall-like event classifier is trained on synthetic data; real-world accuracy is unknown."
        )
    status["ml"] = "limited" if missing else "available"
    lib = db.scalar(
        select(func.count())
        .select_from(Document)
        .where(Document.visibility == Visibility.LIBRARY, Document.status == DocumentStatus.COMPLETED)
    )
    if not lib:
        notes["research"].append("The shared library has no processed documents yet.")
    if s.agent_external_research_provider == "pubmed":
        notes["research"].append(
            "PubMed search "
            + ("enabled." if s.agent_external_research_approved else "configured but not approved: not used.")
        )
    status["research"] = "limited" if not lib else "available"
    if info is None:
        notes["document"].append("No language model: answers are verbatim quotes only.")
        notes["report"].append("No language model: reports contain no AI-written overview.")
        status["document"] = status["report"] = "limited"
    if not s.agent_safety_llm_check or info is None:
        notes["safety"].append("Deterministic rules only (no AI second review).")
    agents = [
        AvailableAgent(
            name=n,
            title=t,
            description=d,
            status=status.get(n, "available"),  # type: ignore[arg-type]
            notes=notes[n],
            tools=sorted(k for k, v in SPECS.items() if n in v.agents),
        )
        for n, (t, d) in AGENT_INFO.items()
    ]
    return AvailableAgents(
        agents=agents,
        llm=llm,
        limits={
            "max_parallel_agents": s.agent_max_parallel_agents,
            "max_concurrent_llm_calls": s.agent_max_concurrent_llm_calls,
            "run_timeout_seconds": s.agent_run_timeout_seconds,
            "agent_timeout_seconds": s.agent_timeout_seconds,
            "tool_timeout_seconds": s.agent_tool_timeout_seconds,
            "approval_ttl_hours": s.agent_approval_ttl_hours,
        },
    )


# ------------------------------------------------------------------ metrics


def _p95(values: list[int]) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return float(values[0])
    return float(statistics.quantiles(values, n=20, method="inclusive")[18])


def metrics(db: Session, days: int, requester_id: uuid.UUID | None = None) -> AgentMetrics:
    """Measured from the stored runs and traces only. ``requester_id`` limits it to one user's own runs."""
    since = utcnow() - timedelta(days=days)
    stmt = select(AgentRun).where(AgentRun.created_at >= since)
    if requester_id is not None:
        stmt = stmt.where(AgentRun.requested_by_id == requester_id)
    runs = db.scalars(stmt).all()
    run_ids = [r.id for r in runs]
    events = (
        db.scalars(select(AgentRunEvent).where(AgentRunEvent.run_id.in_(run_ids), AgentRunEvent.kind == "agent")).all()
        if run_ids
        else []
    )
    tools = (
        db.scalars(select(AgentToolExecution).where(AgentToolExecution.run_id.in_(run_ids))).all() if run_ids else []
    )
    durations = [r.duration_ms for r in runs if r.duration_ms is not None]
    per_agent: dict[str, list[AgentRunEvent]] = defaultdict(list)
    for e in events:
        per_agent[e.agent].append(e)
    per_tool: dict[str, list[AgentToolExecution]] = defaultdict(list)
    for t in tools:
        per_tool[t.tool].append(t)

    def agent_row(name: str, rows: list[AgentRunEvent]) -> dict[str, Any]:
        d = [r.duration_ms for r in rows if r.finished_at is not None]
        return {
            "agent": name,
            "calls": len(rows),
            "errors": sum(r.status == "error" for r in rows),
            "skipped": sum(r.status == "skipped" for r in rows),
            "rejected": sum(r.status == "rejected" for r in rows),
            "duration_ms_avg": round(statistics.fmean(d), 1) if d else None,
            "duration_ms_p95": _p95(d),
        }

    def tool_row(name: str, rows: list[AgentToolExecution]) -> dict[str, Any]:
        d = [r.duration_ms for r in rows]
        return {
            "tool": name,
            "attempts": len(rows),
            "ok": sum(r.status == "ok" for r in rows),
            "errors": sum(r.status == "error" for r in rows),
            "timeouts": sum(r.status == "timeout" for r in rows),
            "denied": sum(r.status == "denied" for r in rows),
            "circuit_open": sum(r.status == "circuit_open" for r in rows),
            "retries": sum(r.attempt > 1 for r in rows),
            "duration_ms_avg": round(statistics.fmean(d), 1) if d else None,
            "duration_ms_p95": _p95(d),
        }

    approvals = [r.approval for r in runs if r.approval is not None]
    waits = [
        int((_aware(a.decided_at) - _aware(a.requested_at)).total_seconds() * 1000)  # type: ignore[operator]
        for a in approvals
        if a.decided_at and a.requested_at
    ]
    verdicts = Counter((r.safety or {}).get("verdict", "none") for r in runs if r.safety)
    return AgentMetrics(
        scope="own" if requester_id else "all",
        period_days=days,
        runs_total=len(runs),
        runs_by_status=dict(Counter(r.status.value for r in runs)),
        runs_by_task=dict(Counter(r.task.value for r in runs)),
        runs_by_intent=dict(Counter(r.intent or "none" for r in runs)),
        duration_ms_avg=round(statistics.fmean(durations), 1) if durations else None,
        duration_ms_p95=_p95(durations),
        agents=sorted((agent_row(k, v) for k, v in per_agent.items()), key=lambda x: x["agent"]),
        tools=sorted((tool_row(k, v) for k, v in per_tool.items()), key=lambda x: x["tool"]),
        tokens={"input": sum(r.input_tokens for r in runs), "output": sum(r.output_tokens for r in runs)},
        approvals=dict(Counter(a.status.value for a in approvals)),
        approval_wait_ms_avg=round(statistics.fmean(waits), 1) if waits else None,
        safety={
            **{f"verdict_{k}": v for k, v in verdicts.items()},
            "statements_removed": sum(len((r.safety or {}).get("removed", [])) for r in runs),
            "urgent_flags": sum(bool((r.safety or {}).get("urgent_notice")) for r in runs),
            "retries": sum(r.retry_count for r in runs),
        },
        generated_at=utcnow(),
    )


def ops_runs(db: Session, params: PageParams) -> tuple[list[AgentRunOps], int]:
    total = db.scalar(select(func.count()).select_from(AgentRun)) or 0
    runs = db.scalars(
        select(AgentRun).order_by(AgentRun.created_at.desc()).offset(params.offset).limit(params.page_size)
    )
    out = []
    for r in runs:
        requester = db.get(User, r.requested_by_id)
        out.append(
            AgentRunOps(
                id=r.id,
                task=r.task,
                intent=r.intent,
                status=r.status,
                requester_role=requester.role.value if requester else "unknown",
                created_at=r.created_at,
                duration_ms=r.duration_ms,
                steps=len(r.events) + len(r.tool_executions),
                errors=sum(e.status == "error" for e in r.events) + sum(t.status == "error" for t in r.tool_executions),
                retries=sum(t.attempt > 1 for t in r.tool_executions),
                timeouts=sum(t.status == "timeout" for t in r.tool_executions),
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                error_code=r.error_code,
            )
        )
    return out, total


def ops_trace(db: Session, run_id: uuid.UUID) -> AgentTraceRead:
    """Administrators may inspect a trace (names, statuses, timings, codes) but never the run's content."""
    from app.schemas.agents import AgentRunEventRead, AgentToolExecutionRead

    run = db.get(AgentRun, run_id)
    if run is None:
        raise NotFoundError("Workflow run not found.")
    return AgentTraceRead(
        run_id=run.id,
        status=run.status,
        events=[AgentRunEventRead.model_validate(e) for e in run.events],
        tool_executions=[AgentToolExecutionRead.model_validate(t) for t in run.tool_executions],
    )
