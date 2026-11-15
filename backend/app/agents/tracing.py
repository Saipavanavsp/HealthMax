"""Execution traces: agent/router/approval events and tool executions, plus OpenTelemetry spans.

Rows are committed immediately (so a running workflow can be watched) through a dedicated session. ``detail`` and
``result_summary`` only carry operational facts (counts, versions, coded reasons); :func:`_scrub` drops anything
that is not a short scalar as a second line of defence. Tool ``arguments`` record names and value *kinds* only.
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from app.core.logging import get_logger
from app.core.telemetry import tracer as otel_tracer
from app.db.session import get_sessionmaker
from app.models.agents import AgentRunEvent, AgentToolExecution

log = get_logger("app.agents")

_ALLOWED_DETAIL_TYPES = (bool, int, float)
_MAX_STR = 80


def _scrub(detail: dict[str, Any] | None) -> dict[str, Any]:
    """Keep numbers, booleans, short strings and lists of short strings (names, versions, codes)."""
    out: dict[str, Any] = {}
    for k, v in (detail or {}).items():
        if (
            v is None
            or isinstance(v, _ALLOWED_DETAIL_TYPES)
            or (isinstance(v, str) and len(v) <= _MAX_STR)
            or (isinstance(v, list) and all(isinstance(x, str) and len(x) <= _MAX_STR for x in v) and len(v) <= 20)
        ):
            out[k] = v
    return out


def argument_kinds(args: dict[str, Any]) -> dict[str, str]:
    """Tool arguments for the trace: names and kinds/sizes, never the values (they may contain health data)."""
    out: dict[str, str] = {}
    for k, v in args.items():
        if isinstance(v, bool):
            out[k] = "bool"
        elif isinstance(v, int | float):
            out[k] = "number"
        elif isinstance(v, str):
            out[k] = f"text({len(v)})"
        elif isinstance(v, list):
            out[k] = f"list({len(v)})"
        elif v is None:
            out[k] = "none"
        else:
            out[k] = type(v).__name__
    return out


class Tracer:
    def __init__(self, run_id: uuid.UUID):
        self.run_id = run_id
        self._lock = threading.Lock()
        with get_sessionmaker()() as db:
            self._seq = int(db.scalar(select(func.max(AgentRunEvent.seq)).where(AgentRunEvent.run_id == run_id)) or 0)
            self._tseq = int(
                db.scalar(select(func.max(AgentToolExecution.seq)).where(AgentToolExecution.run_id == run_id)) or 0
            )
            from app.models.agents import AgentRun

            row = db.get(AgentRun, run_id)
            self.audience = [str(u) for u in {row.requested_by_id, row.patient_id} if u] if row else []

    def _live(self, agent: str, name: str, status: str) -> None:
        """Live step progress for the run's requester and patient (ids and statuses only)."""
        from app.realtime.broker import publish

        if self.audience:
            publish(
                {
                    "type": "agent_step",
                    "users": self.audience,
                    "run_id": str(self.run_id),
                    "agent": agent,
                    "name": name,
                    "status": status,
                }
            )

    # ---------------------------------------------------------- events
    def start(self, agent: str, kind: str, name: str, detail: dict[str, Any] | None = None) -> uuid.UUID:
        """An event that is visible as running until :meth:`finish` (the UI shows real progress, nothing faked)."""
        eid = uuid.uuid4()
        with self._lock:
            self._seq += 1
            seq = self._seq
            with get_sessionmaker()() as db:
                db.add(
                    AgentRunEvent(
                        id=eid,
                        run_id=self.run_id,
                        seq=seq,
                        agent=agent,
                        kind=kind,
                        name=name,
                        status="running",
                        started_at=datetime.now(UTC),
                        detail=_scrub(detail),
                    )
                )
                db.commit()
        self._live(agent, name, "running")
        return eid

    def finish(
        self,
        event_id: uuid.UUID,
        status: str,
        *,
        error_type: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        detail: dict[str, Any] | None = None,
    ) -> None:
        with self._lock, get_sessionmaker()() as db:
            ev = db.get(AgentRunEvent, event_id)
            if ev is None:
                return
            now = datetime.now(UTC)
            ev.status, ev.error_type, ev.finished_at = status, error_type, now
            started = ev.started_at if ev.started_at.tzinfo else ev.started_at.replace(tzinfo=UTC)
            ev.duration_ms = int((now - started).total_seconds() * 1000)
            ev.input_tokens, ev.output_tokens = input_tokens, output_tokens
            ev.detail = {**(ev.detail or {}), **_scrub(detail)}
            agent, name = ev.agent, ev.name
            db.commit()
        self._live(agent, name, status)
        log.info("agent.event", run_id=str(self.run_id), agent=agent, name=name, status=status, error_type=error_type)

    def step(
        self,
        agent: str,
        kind: str,
        name: str,
        status: str,
        *,
        started: float | None = None,
        error_type: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        """A completed event in one call (routing decisions, approvals, status changes)."""
        duration_ms = int((time.perf_counter() - started) * 1000) if started is not None else 0
        now = datetime.now(UTC)
        with self._lock:
            self._seq += 1
            seq = self._seq
            with get_sessionmaker()() as db:
                db.add(
                    AgentRunEvent(
                        run_id=self.run_id,
                        seq=seq,
                        agent=agent,
                        kind=kind,
                        name=name,
                        status=status,
                        started_at=now,
                        finished_at=now,
                        duration_ms=duration_ms,
                        error_type=error_type,
                        detail=_scrub(detail),
                    )
                )
                db.commit()
        log.info("agent.event", run_id=str(self.run_id), agent=agent, name=name, status=status, error_type=error_type)
        if name == "run_status":  # the run reached a new status (completed, awaiting_approval, failed, ...)
            from app.realtime.broker import publish

            if self.audience:
                publish(
                    {
                        "type": "agent_run",
                        "users": self.audience,
                        "run_id": str(self.run_id),
                        "status": (detail or {}).get("status"),
                    }
                )
        else:
            self._live(agent, name, status)

    # ---------------------------------------------------------- tool executions
    def tool(
        self,
        agent: str,
        tool: str,
        status: str,
        *,
        started_wall: datetime,
        started: float,
        attempt: int,
        args: dict[str, Any],
        error_type: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        summary: dict[str, Any] | None = None,
    ) -> None:
        duration_ms = int((time.perf_counter() - started) * 1000)
        with self._lock:
            self._tseq += 1
            seq = self._tseq
            with get_sessionmaker()() as db:
                db.add(
                    AgentToolExecution(
                        run_id=self.run_id,
                        seq=seq,
                        agent=agent,
                        tool=tool,
                        status=status,
                        attempt=attempt,
                        started_at=started_wall,
                        finished_at=datetime.now(UTC),
                        duration_ms=duration_ms,
                        error_type=error_type,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        arguments=argument_kinds(args),
                        result_summary=_scrub(summary),
                    )
                )
                db.commit()
        span = otel_tracer().start_span(
            f"agent.tool.{tool}",
            attributes={
                "healthmax.run_id": str(self.run_id),
                "healthmax.agent": agent,
                "healthmax.tool": tool,
                "healthmax.status": status,
                "healthmax.attempt": attempt,
                "healthmax.duration_ms": duration_ms,
            },
        )
        span.end()
        log.info(
            "agent.tool",
            run_id=str(self.run_id),
            agent=agent,
            tool=tool,
            status=status,
            attempt=attempt,
            duration_ms=duration_ms,
            error_type=error_type,
        )
