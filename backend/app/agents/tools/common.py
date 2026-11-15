"""Shared tool plumbing: the call context, errors, sessions and the tool specification type."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, AuthenticationError
from app.db.session import get_sessionmaker
from app.models.user import User
from app.services.context import RequestContext


class ToolError(Exception):
    """A tool failed after its retries (or immediately, for non-transient errors)."""

    def __init__(self, tool: str, code: str, message: str, transient: bool):
        super().__init__(message)
        self.tool, self.code, self.message, self.transient = tool, code, message, transient


class RunCancelled(Exception):
    pass


class DeadlineExceeded(Exception):
    pass


def is_transient(exc: BaseException) -> bool:
    """Worth retrying: timeouts, dropped connections, database hiccups, model/LLM back-ends briefly unavailable."""
    if isinstance(exc, AppError):
        return exc.code in ("inference_timeout",)
    if isinstance(exc, (TimeoutError, ConnectionError, OperationalError)):
        return True
    if isinstance(exc, DBAPIError):
        return bool(exc.connection_invalidated)
    return type(exc).__name__ in (
        "ReadTimeout",
        "ConnectTimeout",
        "ConnectError",
        "RemoteProtocolError",
        "APITimeoutError",
        "APIConnectionError",
        "RateLimitError",
        "InternalServerError",
        "ServiceUnavailableError",
        "ResponseError",
    )


@dataclass(slots=True)
class CallContext:
    """Who the tools act for and on which patient. The patient is fixed for the whole workflow: tools take no
    patient argument, so an agent cannot read (or mix in) another patient's data."""

    user_id: uuid.UUID
    run_id: uuid.UUID
    request_id: str | None
    patient_id: uuid.UUID | None = None

    @property
    def ctx(self) -> RequestContext:
        return RequestContext(request_id=self.request_id or f"agent-run:{self.run_id}")

    def require_patient(self, tool: str) -> uuid.UUID:
        if self.patient_id is None:
            raise ToolError(tool, "patient_required", "This tool needs a patient.", False)
        return self.patient_id


@contextmanager
def session(cc: CallContext) -> Iterator[tuple[Session, User]]:
    """A fresh session per call (a timed-out call never shares a session with the workflow); the user is
    re-loaded every time, so a deactivated account loses access immediately."""
    db = get_sessionmaker()()
    try:
        user = db.get(User, cc.user_id)
        if user is None or not user.is_active or user.deleted_at is not None:
            raise AuthenticationError("The account that started this workflow is no longer active.")
        yield db, user
    finally:
        db.close()


class Args(BaseModel):
    """Strict tool inputs: unknown fields (e.g. a smuggled patient_id) are rejected."""

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    fn: Callable[..., dict[str, Any]]
    args: type[BaseModel]
    agents: frozenset[str]  # which agents may call it (agent-level authorization)
    summarize: Callable[[dict[str, Any]], dict[str, Any]]  # operational trace detail only (no patient content)
    description: str = ""
    uses_llm: bool = False
    tags: tuple[str, ...] = field(default_factory=tuple)


def num(v: float | None, digits: int = 1) -> float | None:
    return None if v is None else round(float(v), digits)
