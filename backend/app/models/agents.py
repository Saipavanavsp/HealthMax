"""Agent workflows: runs, execution events, tool executions, approvals, reports, shares, memory, evaluations.

Execution records (``agent_run_events``, ``agent_tool_executions``) are written for observability and never
contain patient content: only agent and tool names, statuses, timings, attempt counts, token counts, model
versions and coded reasons.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, UTCDateTime, _now, str_enum


class AgentTask(enum.StrEnum):
    """Explicit task override; ``auto`` (default) classifies the free-text request. Older values are kept."""

    AUTO = "auto"
    MONITORING = "monitoring"  # measurements: trends, provenance, missing data
    DOCUMENT = "document"  # question answered from documents (Phase 4 RAG)
    RESEARCH = "research"  # evidence from approved sources
    ML_ANALYSIS = "ml_analysis"  # model outputs (anomaly, fall-like events, activity)
    REPORT = "report"  # structured report (see ReportType)
    SHARE_REPORT = "share_report"  # share an existing report: needs the patient's approval
    COMBINED = "combined"
    # Phase 5 v1 names (still accepted)
    HEALTH_SUMMARY = "health_summary"
    QUESTION = "question"
    ML_CHECK = "ml_check"


class ReportType(enum.StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    ACTIVITY = "activity"
    ANOMALY = "anomaly"
    DOCUMENT_RESEARCH = "document_research"
    COMBINED = "combined"


class AgentRunStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"  # the approver declined the proposed action
    BLOCKED = "blocked"  # the safety agent rejected the output: nothing is delivered
    EXPIRED = "expired"  # the approval expired without a decision (never auto-approved)
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = {
    AgentRunStatus.COMPLETED,
    AgentRunStatus.REJECTED,
    AgentRunStatus.BLOCKED,
    AgentRunStatus.EXPIRED,
    AgentRunStatus.FAILED,
    AgentRunStatus.CANCELLED,
}


class ApprovalStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ApprovalAction(enum.StrEnum):
    RECORD_REPORT = "record_report"  # add a report to the patient's record (visible to the care team)
    SHARE_REPORT = "share_report"  # share a report with a named member of the care team
    EXPORT_REPORT = "export_report"  # export a report to another authorised party
    EXTERNAL_NOTIFICATION = "external_notification"  # no channel is configured: always refused


class AgentRun(Base):
    """One workflow execution. ``id`` is also the LangGraph thread id of its checkpoints."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        Index("ix_agent_runs_status_created", "status", "created_at"),
        Index(
            "uq_agent_runs_idempotency",
            "requested_by_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
            sqlite_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    requested_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    task: Mapped[AgentTask] = mapped_column(str_enum(AgentTask, "agent_task"), nullable=False)
    request: Mapped[str | None] = mapped_column(Text)  # the user's free-text request
    question: Mapped[str | None] = mapped_column(Text)  # (v1) kept for older runs
    intent: Mapped[str | None] = mapped_column(String(32))
    report_type: Mapped[str | None] = mapped_column(String(32))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    options: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    status: Mapped[AgentRunStatus] = mapped_column(
        str_enum(AgentRunStatus, "agent_run_status"), default=AgentRunStatus.QUEUED, nullable=False
    )
    route: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)  # selected agents
    authorization_status: Mapped[str | None] = mapped_column(String(32))
    consent_status: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    safety: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    safety_outcome: Mapped[str | None] = mapped_column(String(32))
    human_approval_status: Mapped[str | None] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(String(500))
    request_id: Mapped[str | None] = mapped_column(String(64))
    idempotency_key: Mapped[str | None] = mapped_column(String(64))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    llm_provider: Mapped[str | None] = mapped_column(String(32))
    llm_model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    memory_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # executions incl. resumes
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # safety-driven regenerations
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, onupdate=_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # Which API process is executing the run, until when (app.core.leases; P7-19 / P7-23).
    lease_owner: Mapped[str | None] = mapped_column(String(96))
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    events: Mapped[list[AgentRunEvent]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="AgentRunEvent.seq", lazy="selectin"
    )
    tool_executions: Mapped[list[AgentToolExecution]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="AgentToolExecution.seq", lazy="selectin"
    )
    approval: Mapped[AgentApproval | None] = relationship(
        back_populates="run", cascade="all, delete-orphan", uselist=False, lazy="selectin"
    )


class AgentRunEvent(Base):
    """Execution trace entry: an agent (start and finish), a routing/planning decision, an approval event."""

    __tablename__ = "agent_run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_agent_run_events_run_seq"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    agent: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # agent | router | approval | status
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # ok | error | skipped | rejected | waiting
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_type: Mapped[str | None] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)  # no patient content

    run: Mapped[AgentRun] = relationship(back_populates="events")


class AgentToolExecution(Base):
    """One attempt of one tool call (argument names and value kinds only - never values that carry health data)."""

    __tablename__ = "agent_tool_executions"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_agent_tool_executions_run_seq"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    agent: Mapped[str] = mapped_column(String(40), nullable=False)
    tool: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # ok | error | timeout | denied | circuit_open
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_type: Mapped[str | None] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)  # names -> kinds
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)

    run: Mapped[AgentRun] = relationship(back_populates="tool_executions")


class AgentApproval(Base):
    """Human-in-the-loop gate, bound to one approver, patient, action, recipient, report content and expiry."""

    __tablename__ = "agent_approvals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    action: Mapped[ApprovalAction] = mapped_column(
        str_enum(ApprovalAction, "approval_action"), default=ApprovalAction.RECORD_REPORT, nullable=False
    )
    approver_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    patient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    recipient_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    report_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_reports.id", ondelete="CASCADE"))
    data_hash: Mapped[str | None] = mapped_column(String(64))  # SHA-256 of the exact content being approved
    sensitivity: Mapped[str] = mapped_column(String(16), default="high", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    reasons: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    status: Mapped[ApprovalStatus] = mapped_column(
        str_enum(ApprovalStatus, "approval_status"), default=ApprovalStatus.PENDING, nullable=False, index=True
    )
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    note: Mapped[str | None] = mapped_column(String(500))

    run: Mapped[AgentRun] = relationship(back_populates="approval")


class AgentReport(Base):
    """A generated health information report. Drafts are visible to the requester and the patient; a recorded
    report is visible to the patient's care team; a shared report also to the named recipient."""

    __tablename__ = "agent_reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_runs.id", ondelete="SET NULL"))
    patient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_type: Mapped[str] = mapped_column(String(32), nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")  # draft | recorded | blocked
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False, index=True)
    recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AgentReportShare(Base):
    __tablename__ = "agent_report_shares"
    __table_args__ = (UniqueConstraint("report_id", "recipient_id", name="uq_agent_report_shares_report_recipient"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("agent_reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    shared_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    approval_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_approvals.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AgentMemory(Base):
    """Short structured snapshots kept between runs, only while the patient consents to AI memory."""

    __tablename__ = "agent_memories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_runs.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False, index=True)


class AgentEvaluationResult(Base):
    """One evaluation case outcome from ``python -m app.ml.evaluate_agents`` (no patient data: synthetic cases)."""

    __tablename__ = "agent_evaluation_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    evaluation_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)  # one evaluation run
    suite: Mapped[str] = mapped_column(String(32), nullable=False)  # intent | routing | safety | ... | e2e
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    expected: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    observed: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    labels_status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=_now, nullable=False)
