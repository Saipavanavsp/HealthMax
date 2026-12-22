"""Circuit breakers per tool (process-wide).

After ``AGENT_CIRCUIT_FAILURES`` consecutive transient failures a tool's circuit opens: calls fail immediately with
``circuit_open`` for ``AGENT_CIRCUIT_COOLDOWN_SECONDS``, then one trial call is allowed (half-open). A success
closes the circuit. This stops a failing back-end (e.g. a stopped Ollama) from being hammered by every workflow.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from app.core.config import get_settings


@dataclass
class _State:
    failures: int = 0
    opened_at: float | None = None


_lock = threading.Lock()
_states: dict[str, _State] = {}


def allow(tool: str) -> bool:
    s = get_settings()
    with _lock:
        st = _states.setdefault(tool, _State())
        if st.opened_at is None:
            return True
        if time.monotonic() - st.opened_at >= s.agent_circuit_cooldown_seconds:
            st.opened_at = None  # half-open: let one call through
            st.failures = s.agent_circuit_failures - 1
            return True
        return False


def record(tool: str, ok: bool, transient: bool) -> None:
    with _lock:
        st = _states.setdefault(tool, _State())
        if ok:
            st.failures, st.opened_at = 0, None
        elif transient:
            st.failures += 1
            if st.failures >= get_settings().agent_circuit_failures:
                if st.opened_at is None:
                    from app.core import metrics

                    metrics.circuit_open.inc(component=tool)
                st.opened_at = time.monotonic()


def state(tool: str) -> str:
    with _lock:
        st = _states.get(tool)
        return "open" if st and st.opened_at is not None else "closed"


def reset() -> None:
    with _lock:
        _states.clear()
