"""The tool executor: the only way agents reach tools.

For every call: agent-level permission (a tool outside the agent's list is refused and logged as a security event,
never retried), strict argument validation (unknown fields such as a smuggled ``patient_id`` are rejected), the
circuit breaker, a limit on concurrent LLM calls shared by all replicas (one GPU), a timeout per attempt, bounded
retries with exponential back-off for transient failures only, the run deadline and cancellation, and a trace row per
attempt.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from app.agents.tools import circuit
from app.agents.tools.common import CallContext, DeadlineExceeded, RunCancelled, ToolError, ToolSpec, is_transient
from app.agents.tracing import Tracer
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.semaphore import SemaphoreLike, SharedSemaphore

log = get_logger("app.agents.security")

# Bounded pool shared by all workflows: a hung tool cannot exhaust the API's request threads.
_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="agent-tool")
_llm_lock = threading.Lock()
_llm_sem: SemaphoreLike | None = None


def llm_semaphore() -> SemaphoreLike:
    """The concurrent-LLM-call limit: shared by all replicas through Redis when REDIS_URL is set (P7-19), otherwise
    per process."""
    global _llm_sem
    with _llm_lock:
        if _llm_sem is None:
            s = get_settings()
            limit = max(1, s.agent_max_concurrent_llm_calls)
            if s.redis_url:
                import redis

                client = redis.Redis.from_url(s.redis_url, socket_timeout=2, socket_connect_timeout=2)
                _llm_sem = SharedSemaphore(client, "llm", limit, hold_seconds=s.llm_timeout_seconds + 60)
            else:
                _llm_sem = threading.BoundedSemaphore(limit)
        return _llm_sem


def reset_llm_semaphore() -> None:
    global _llm_sem
    with _llm_lock:
        _llm_sem = None


class ToolExecutor:
    def __init__(
        self,
        cc: CallContext,
        tracer: Tracer,
        deadline: float,
        cancelled: Callable[[], bool],
        specs: dict[str, ToolSpec] | None = None,
    ):
        from app.agents.tools import SPECS

        self.cc, self.tracer, self.deadline, self.cancelled = cc, tracer, deadline, cancelled
        self.specs = specs if specs is not None else SPECS
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        self._ulock = threading.Lock()

    def allowed(self, agent: str) -> list[str]:
        return sorted(n for n, s in self.specs.items() if agent in s.agents)

    def _deny(self, agent: str, name: str, code: str, args: dict[str, Any]) -> ToolError:
        now = datetime.now(UTC)
        self.tracer.tool(
            agent,
            name[:64],
            "denied",
            started_wall=now,
            started=time.perf_counter(),
            attempt=1,
            args=args if isinstance(args, dict) else {},
            error_type=code,
        )
        log.warning("agent.tool_denied", run_id=str(self.cc.run_id), agent=agent, tool=name[:64], reason=code)
        return ToolError(name, code, f"{agent} may not call {name}.", False)

    def _invoke(self, spec: ToolSpec, args: dict[str, Any], limit_at: float) -> dict[str, Any]:
        if not spec.uses_llm:
            return spec.fn(self.cc, **args)
        sem = llm_semaphore()
        wait = max(0.0, limit_at - time.monotonic())
        if not sem.acquire(timeout=wait):
            raise TimeoutError("waiting for the language model")
        try:
            return spec.fn(self.cc, **args)
        finally:
            sem.release()

    def call(
        self, agent: str, name: str, args: dict[str, Any] | None = None, deadline: float | None = None
    ) -> dict[str, Any]:
        """``deadline`` (monotonic) narrows the run deadline, e.g. to the calling agent's own time limit."""
        args = dict(args or {})
        limit_at = min(self.deadline, deadline) if deadline is not None else self.deadline
        spec = self.specs.get(name)
        if spec is None:
            raise self._deny(agent, name, "unknown_tool", args)
        if agent not in spec.agents:
            raise self._deny(agent, name, "tool_not_permitted", args)
        try:
            parsed = spec.args.model_validate(args)
        except ValidationError as exc:
            smuggled = any(e.get("type") == "extra_forbidden" for e in exc.errors())
            raise self._deny(agent, name, "unexpected_argument" if smuggled else "invalid_arguments", args) from None
        kwargs = {k: getattr(parsed, k) for k in type(parsed).model_fields}

        s = get_settings()
        timeout = s.agent_tool_timeout_seconds + (s.llm_timeout_seconds if spec.uses_llm else 0)
        last: ToolError | None = None
        for attempt in range(1, s.agent_tool_max_attempts + 1):
            if self.cancelled():
                raise RunCancelled()
            remaining = limit_at - time.monotonic()
            if remaining <= 0:
                raise DeadlineExceeded()
            started, wall = time.perf_counter(), datetime.now(UTC)
            if not circuit.allow(name):
                self.tracer.tool(
                    agent,
                    name,
                    "circuit_open",
                    started_wall=wall,
                    started=started,
                    attempt=attempt,
                    args=args,
                    error_type="circuit_open",
                )
                raise ToolError(name, "circuit_open", f"{name} is temporarily unavailable.", True)
            limit = min(timeout, remaining)
            future = _pool.submit(self._invoke, spec, kwargs, limit_at)
            try:
                out: dict[str, Any] = future.result(timeout=limit)
            except FutureTimeout:
                future.cancel()
                circuit.record(name, False, True)
                self.tracer.tool(
                    agent,
                    name,
                    "timeout",
                    started_wall=wall,
                    started=started,
                    attempt=attempt,
                    args=args,
                    error_type="timeout",
                    summary={"timeout_s": round(limit, 1)},
                )
                last = ToolError(name, "tool_timeout", f"{name} did not finish within {limit:.0f} s.", True)
            except ToolError as exc:
                circuit.record(name, False, exc.transient)
                self.tracer.tool(
                    agent,
                    name,
                    "error",
                    started_wall=wall,
                    started=started,
                    attempt=attempt,
                    args=args,
                    error_type=exc.code,
                )
                if not exc.transient:
                    raise
                last = exc
            except AppError as exc:  # permission, consent, validation, not found: retrying would not help
                transient = is_transient(exc)
                circuit.record(name, False, transient)
                self.tracer.tool(
                    agent,
                    name,
                    "error",
                    started_wall=wall,
                    started=started,
                    attempt=attempt,
                    args=args,
                    error_type=exc.code,
                )
                if not transient:
                    raise ToolError(name, exc.code, exc.message, False) from exc
                last = ToolError(name, exc.code, exc.message, True)
            except Exception as exc:
                transient = is_transient(exc)
                circuit.record(name, False, transient)
                self.tracer.tool(
                    agent,
                    name,
                    "error",
                    started_wall=wall,
                    started=started,
                    attempt=attempt,
                    args=args,
                    error_type=type(exc).__name__[:64],
                    summary={"transient": transient},
                )
                last = ToolError(name, "tool_error", f"{name} failed ({type(exc).__name__}).", transient)
                if not transient:
                    raise last from exc
            else:
                circuit.record(name, True, False)
                usage = out.get("usage") if isinstance(out, dict) else None
                tin, tout = int((usage or {}).get("input_tokens") or 0), int((usage or {}).get("output_tokens") or 0)
                with self._ulock:
                    self.usage["input_tokens"] += tin
                    self.usage["output_tokens"] += tout
                try:
                    summary = spec.summarize(out)
                except Exception:  # noqa: BLE001 - a summary is trace detail only
                    summary = {}
                self.tracer.tool(
                    agent,
                    name,
                    "ok",
                    started_wall=wall,
                    started=started,
                    attempt=attempt,
                    args=args,
                    input_tokens=tin,
                    output_tokens=tout,
                    summary=summary,
                )
                return out
            if attempt < s.agent_tool_max_attempts:
                time.sleep(
                    min(s.agent_retry_backoff_seconds * 2 ** (attempt - 1), max(0.0, limit_at - time.monotonic()))
                )
        raise last or ToolError(name, "tool_error", f"{name} did not run.", False)
