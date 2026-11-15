from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.agents import AgentRunStatus, AgentTask, ApprovalAction, ApprovalStatus, ReportType
from app.schemas.common import ORMModel

_RECORDING = r"^[A-Za-z0-9_.\-]+$"
DEFAULT_REQUESTS = {
    AgentTask.MONITORING: "Summarise my health measurements.",
    AgentTask.ML_ANALYSIS: "Check the model results for unusual changes.",
    AgentTask.ML_CHECK: "Check the model results for unusual changes.",
    AgentTask.HEALTH_SUMMARY: "Summarise my health measurements and model results.",
    AgentTask.REPORT: "Generate a health report.",
    AgentTask.SHARE_REPORT: "Share a report with a member of the care team.",
    AgentTask.COMBINED: "Summarise my health data.",
}


class AgentOptions(BaseModel):
    days: int | None = Field(default=None, ge=1, le=366, description="Period in local days (else from the request)")
    report_type: ReportType | None = Field(default=None, description="Report type (else from the request)")
    record_to_patient_record: bool | None = Field(
        default=None,
        description="Propose adding the report to the patient's record (needs approval). Unset: only for task=report.",
    )
    notify: bool = Field(default=False, description="External notification (always refused: no channel)")
    report_id: uuid.UUID | None = Field(default=None, description="share_report: the report to share")
    recipient_id: uuid.UUID | None = Field(default=None, description="share_report: a care-team member")
    fall_recording_id: str | None = Field(default=None, max_length=100, pattern=_RECORDING)
    activity_recording_id: str | None = Field(default=None, max_length=100, pattern=_RECORDING)
    document_ids: list[uuid.UUID] | None = Field(
        default=None, max_length=20, description="Answer only from these documents (you must be able to open them)"
    )
    run_anomaly: bool = True  # (v1, accepted)
    include_documents: bool = True  # (v1, accepted)


class AgentRunCreate(BaseModel):
    request: str | None = Field(default=None, max_length=2000, description="What you want, in your own words")
    task: AgentTask = Field(default=AgentTask.AUTO, description="Leave `auto` to classify the request")
    patient_id: uuid.UUID | None = Field(default=None, description="Required for caregivers/professionals")
    conversation_id: uuid.UUID | None = Field(default=None, description="Continue a conversation")
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-:.]+$")
    question: str | None = Field(default=None, max_length=1000, description="(v1) same as `request`")
    options: AgentOptions = Field(default_factory=AgentOptions)

    @field_validator("request", "question")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @model_validator(mode="after")
    def _needs_request(self) -> AgentRunCreate:
        self.request = self.request or self.question
        if not self.request:
            if self.task in DEFAULT_REQUESTS:
                self.request = DEFAULT_REQUESTS[self.task]
            else:
                raise ValueError("Describe what you need (at least 3 characters).")
        if len(self.request) < 3:
            raise ValueError("Describe what you need (at least 3 characters).")
        if self.task is AgentTask.SHARE_REPORT and (
            self.options.report_id is None or self.options.recipient_id is None
        ):
            raise ValueError("Sharing needs options.report_id and options.recipient_id.")
        return self


class ApprovalDecision(BaseModel):
    """(v1 endpoint) approve or reject."""

    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=500)
    data_hash: str | None = Field(default=None, min_length=64, max_length=64)


class ApproveRequest(BaseModel):
    data_hash: str = Field(min_length=64, max_length=64, description="SHA-256 of the content you reviewed")
    note: str | None = Field(default=None, max_length=500)


class RejectRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class AgentRunEventRead(ORMModel):
    seq: int
    agent: str
    kind: str
    name: str
    status: str
    attempt: int
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int
    error_type: str | None
    input_tokens: int
    output_tokens: int
    detail: dict[str, Any]


class AgentToolExecutionRead(ORMModel):
    seq: int
    agent: str
    tool: str
    status: str
    attempt: int
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int
    error_type: str | None
    input_tokens: int
    output_tokens: int
    arguments: dict[str, Any]
    result_summary: dict[str, Any]


class AgentApprovalRead(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID
    action: ApprovalAction
    status: ApprovalStatus
    approver_user_id: uuid.UUID | None
    patient_id: uuid.UUID | None
    recipient_user_id: uuid.UUID | None
    report_id: uuid.UUID | None
    data_hash: str | None
    sensitivity: str
    reason: str | None
    reasons: list[str]
    requested_at: datetime
    expires_at: datetime | None
    decided_by_id: uuid.UUID | None
    decided_at: datetime | None
    note: str | None
    can_decide: bool = False


class PendingApproval(AgentApprovalRead):
    run_status: AgentRunStatus
    requested_by_id: uuid.UUID
    report_title: str | None = None
    report_type: str | None = None


class AgentRunSummary(ORMModel):
    id: uuid.UUID
    task: AgentTask
    status: AgentRunStatus
    intent: str | None
    patient_id: uuid.UUID | None
    requested_by_id: uuid.UUID
    conversation_id: uuid.UUID | None
    request: str | None
    question: str | None
    report_type: str | None
    safety_outcome: str | None
    human_approval_status: str | None
    created_at: datetime
    finished_at: datetime | None
    duration_ms: int | None


class AgentRunRead(AgentRunSummary):
    options: dict[str, Any]
    route: list[str]
    period_start: date | None
    period_end: date | None
    authorization_status: str | None
    consent_status: dict[str, Any] | None
    result: dict[str, Any] | None
    safety: dict[str, Any] | None
    error_code: str | None
    error: str | None
    llm_provider: str | None
    llm_model: str | None
    input_tokens: int
    output_tokens: int
    memory_used: bool
    attempts: int
    retry_count: int
    idempotency_key: str | None
    started_at: datetime | None
    updated_at: datetime
    approval: AgentApprovalRead | None
    # Computed for the current user.
    is_draft: bool = False
    can_approve: bool = False
    can_cancel: bool = False
    can_resume: bool = False
    stalled: bool = False


class AgentState(BaseModel):
    agent: str
    status: str  # pending | running | ok | error | skipped | rejected | waiting | cancelled
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None
    error_type: str | None = None


class AgentRunStatusRead(BaseModel):
    id: uuid.UUID
    status: AgentRunStatus
    intent: str | None
    route: list[str]
    agents: list[AgentState]  # the real state of each step, from the execution trace
    safety_outcome: str | None
    human_approval_status: str | None
    error_code: str | None
    updated_at: datetime


class AgentTraceRead(BaseModel):
    run_id: uuid.UUID
    status: AgentRunStatus
    events: list[AgentRunEventRead]
    tool_executions: list[AgentToolExecutionRead]


class AvailableAgent(BaseModel):
    name: str
    title: str
    description: str
    status: Literal["available", "limited", "unavailable"]
    notes: list[str]
    tools: list[str]


class AvailableAgents(BaseModel):
    agents: list[AvailableAgent]
    llm: dict[str, Any]
    limits: dict[str, Any]


class ReportSummary(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID | None
    patient_id: uuid.UUID | None
    created_by_id: uuid.UUID
    report_type: str
    title: str
    status: str
    period_start: date | None
    period_end: date | None
    content_hash: str
    created_at: datetime
    recorded_at: datetime | None


class ReportShareRead(ORMModel):
    id: uuid.UUID
    report_id: uuid.UUID
    recipient_id: uuid.UUID
    shared_by_id: uuid.UUID | None
    approval_id: uuid.UUID | None
    created_at: datetime


class ReportRead(ReportSummary):
    content: dict[str, Any]
    shares: list[ReportShareRead] = []
    can_share: bool = False


class ReportExport(BaseModel):
    report_id: uuid.UUID
    format: Literal["json", "markdown"]
    content_hash: str
    body: str


class ConversationSummary(BaseModel):
    conversation_id: uuid.UUID
    runs: int
    first_request: str | None
    patient_id: uuid.UUID | None
    started_at: datetime
    last_at: datetime


class MemoryItem(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    run_id: uuid.UUID | None
    kind: str
    content: dict[str, Any]
    created_at: datetime


class AgentMetrics(BaseModel):
    """Operational aggregates. Contains no patient identifiers or content."""

    scope: Literal["own", "all"] = "all"
    period_days: int
    runs_total: int
    runs_by_status: dict[str, int]
    runs_by_task: dict[str, int]
    runs_by_intent: dict[str, int] = {}
    duration_ms_avg: float | None
    duration_ms_p95: float | None
    agents: list[dict[str, Any]]  # per agent: calls, errors, avg/p95 duration
    tools: list[dict[str, Any]]  # per tool: calls, errors, timeouts, retries, denials, avg duration
    tokens: dict[str, int]
    approvals: dict[str, int]
    approval_wait_ms_avg: float | None
    safety: dict[str, int]  # verdict counts and removed statements
    generated_at: datetime


class AgentRunOps(BaseModel):
    """One run as administrators see it: timings and statuses only."""

    id: uuid.UUID
    task: AgentTask
    intent: str | None = None
    status: AgentRunStatus
    requester_role: str
    created_at: datetime
    duration_ms: int | None
    steps: int
    errors: int
    retries: int
    timeouts: int
    input_tokens: int
    output_tokens: int
    error_code: str | None
