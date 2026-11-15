"""Agent tools: typed, authorised wrappers over the Phase 2-4 services.

Tools call the same service functions as the REST API, as the *requesting user*, so the care-relationship policy
(``access_control``), consent rules, audit logging and the ML/RAG safeguards apply unchanged. No tool writes patient
records, permissions or thresholds. Each tool lists the agents allowed to call it.
"""

from __future__ import annotations

from typing import Any

from app.agents.tools import documents, ml, monitoring, reports, research
from app.agents.tools.common import (
    CallContext,
    DeadlineExceeded,
    RunCancelled,
    ToolError,
    ToolSpec,
    is_transient,
)

SPECS: dict[str, ToolSpec] = {s.name: s for mod in (monitoring, ml, documents, research, reports) for s in mod.SPECS}


def catalogue() -> list[dict[str, Any]]:
    """Public description of the tools (names, agents, argument schema) - no internals."""
    return [
        {
            "name": s.name,
            "agents": sorted(s.agents),
            "uses_llm": s.uses_llm,
            "description": (s.description or (s.fn.__doc__ or s.name)).strip().split("\n")[0],
            "arguments": sorted(s.args.model_fields),
        }
        for s in SPECS.values()
    ]


__all__ = [
    "SPECS",
    "CallContext",
    "DeadlineExceeded",
    "RunCancelled",
    "ToolError",
    "ToolSpec",
    "catalogue",
    "is_transient",
]
