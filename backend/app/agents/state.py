"""Shared workflow state and the validation every node update passes through.

The LangGraph state is a ``TypedDict`` (``AgentState``) so checkpoints stay plain JSON. Each node returns a
partial update; ``validate_update`` checks it against ``StateUpdate`` (a strict Pydantic model: unknown keys are
rejected, every field is typed, agent results must have a known status) before LangGraph applies it.

Minimisation: the state carries summaries, references and short verbatim quotes - never whole documents, raw
measurement series, signal samples, names or e-mail addresses. Database sessions and users travel in the run
config (``deps``) and are never checkpointed.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, ValidationError

AgentName = Literal["research", "document", "monitoring", "ml"]
AGENT_NAMES: tuple[str, ...] = ("research", "document", "monitoring", "ml")


def merge_dicts(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    return {**(left or {}), **(right or {})}


def last(_left: Any, right: Any) -> Any:
    return right


class AgentState(TypedDict, total=False):
    # identity and request (set once)
    run_id: str
    conversation_id: str | None
    authenticated_user_id: str
    patient_id: str | None
    request: str  # the user's request text
    task: str  # explicit task override or "auto"
    options: dict[str, Any]
    created_at: str
    updated_at: Annotated[str, last]
    # authorization, intent, plan
    authorization_status: str  # granted | denied
    authorization_reason: str | None
    consent_status: dict[str, bool]  # ai_processing, ai_memory (the patient's choices)
    llm_allowed: bool
    llm_note: str | None
    urgent_notice: str | None
    intent: dict[str, Any]
    selected_agents: list[str]
    plan: dict[str, Any]
    execution_status: Annotated[str, last]
    memory: list[dict[str, Any]]
    # agent results (each written by exactly one agent)
    research_results: dict[str, Any] | None
    document_results: dict[str, Any] | None
    monitoring_results: dict[str, Any] | None
    ml_results: dict[str, Any] | None
    aggregated: dict[str, Any] | None
    report_content: dict[str, Any] | None
    safety_results: dict[str, Any] | None
    citation_references: list[dict[str, Any]]
    warnings: Annotated[list[str], operator.add]
    errors: Annotated[list[dict[str, Any]], operator.add]
    retry_count: int
    proposed_action: dict[str, Any] | None
    human_approval_status: str | None  # not_required | pending | approved | rejected | expired
    approval: dict[str, Any] | None
    final: dict[str, Any] | None
    outcome: str  # completed | rejected | blocked | denied | access_revoked | safety_failed | expired


# ------------------------------------------------------------------ validation models


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IntentModel(_Strict):
    name: Literal[
        "monitoring_summary",
        "document_question",
        "research_question",
        "ml_analysis",
        "report",
        "share_report",
        "combined",
        "out_of_scope",
    ]
    domains: list[AgentName]
    report_type: str | None = None
    period_days: int = Field(ge=1, le=366)
    confidence: float = Field(ge=0, le=1)
    method: Literal["rules", "explicit", "llm", "rules+llm"]
    matched: list[str] = []
    treatment_request: bool = False
    ml_models: list[Literal["anomaly", "fall", "activity"]] = []


class AgentResultModel(BaseModel):
    """Common envelope for agent results; agent-specific fields are allowed (``extra``) but the envelope is fixed."""

    model_config = ConfigDict(extra="allow")
    status: Literal["ok", "unavailable", "skipped", "insufficient_evidence"]
    agent: AgentName | Literal["report"]
    reason: str | None = None
    code: str | None = None
    facts: list[dict[str, Any]] = []
    patient_ids_seen: list[str] = []  # every patient id found in tool outputs (cross-patient check)


class SafetyModel(BaseModel):
    model_config = ConfigDict(extra="allow")
    verdict: Literal["passed", "passed_with_changes", "retry", "rejected"]
    checks: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    blocking: list[str] = []
    requires_human_review: bool


class ErrorModel(_Strict):
    agent: str
    code: str | None
    message: str | None


class StateUpdate(_Strict):
    run_id: str | None = None
    conversation_id: str | None = None
    authenticated_user_id: str | None = None
    patient_id: str | None = None
    request: str | None = Field(default=None, max_length=2000)
    task: str | None = None
    options: dict[str, Any] | None = None
    created_at: str | None = None
    updated_at: str | None = None
    authorization_status: Literal["granted", "denied"] | None = None
    authorization_reason: str | None = None
    consent_status: dict[str, bool] | None = None
    llm_allowed: bool | None = None
    llm_note: str | None = None
    urgent_notice: str | None = None
    intent: IntentModel | None = None
    selected_agents: list[AgentName] | None = None
    plan: dict[str, Any] | None = None
    execution_status: str | None = None
    memory: list[dict[str, Any]] | None = None
    research_results: AgentResultModel | None = None
    document_results: AgentResultModel | None = None
    monitoring_results: AgentResultModel | None = None
    ml_results: AgentResultModel | None = None
    aggregated: dict[str, Any] | None = None
    report_content: dict[str, Any] | None = None
    safety_results: SafetyModel | None = None
    citation_references: list[dict[str, Any]] | None = None
    warnings: list[str] | None = None
    errors: list[ErrorModel] | None = None
    retry_count: int | None = Field(default=None, ge=0, le=10)
    proposed_action: dict[str, Any] | None = None
    human_approval_status: Literal["not_required", "pending", "approved", "rejected", "expired"] | None = None
    approval: dict[str, Any] | None = None
    final: dict[str, Any] | None = None
    outcome: str | None = None


class InvalidStateUpdate(RuntimeError):
    pass


_FORBIDDEN_KEYS = {
    "page_text",
    "full_text",
    "acc",
    "gyro",
    "email",
    "full_name",
    "hashed_password",
    "password",
    "access_token",
    "refresh_token",
}


def _contains_forbidden(value: Any, depth: int = 0, parent: str = "") -> str | None:
    """Raw documents, signals, identity and credential fields must never enter the checkpointed state. Inside a
    ``sources`` list only references and short quotes are allowed (no full passage ``text``)."""
    if depth > 10:
        return None
    if isinstance(value, dict):
        for k, v in value.items():
            if k in _FORBIDDEN_KEYS or (parent == "sources" and k == "text"):
                return k
            if (bad := _contains_forbidden(v, depth + 1, k)) is not None:
                return bad
    elif isinstance(value, list):
        for v in value:
            if (bad := _contains_forbidden(v, depth + 1, parent)) is not None:
                return bad
    return None


def validate_update(node: str, update: dict[str, Any]) -> dict[str, Any]:
    """Validate one node's update; raises InvalidStateUpdate (the workflow fails closed) if it is malformed."""
    try:
        StateUpdate.model_validate(update)
    except ValidationError as exc:
        raise InvalidStateUpdate(f"{node} produced an invalid state update: {exc.error_count()} error(s)") from exc
    bad = _contains_forbidden({k: v for k, v in update.items() if k not in ("request",)})
    if bad:
        raise InvalidStateUpdate(f"{node} tried to put '{bad}' into the workflow state")
    return update
