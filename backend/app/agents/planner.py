"""Task planning: which agents run (only those the intent needs), in which order, and which action follows.

The data agents (research, document, monitoring, ml) do not depend on each other, so the planner runs them in one
parallel group (bounded by AGENT_MAX_PARALLEL_AGENTS; the one local LLM is shared through a semaphore). The report
and safety agents always run afterwards on the aggregated results.
"""

from __future__ import annotations

from typing import Any

from app.models.agents import ApprovalAction, ReportType

PATIENT_AGENTS = {"monitoring", "ml"}
ORDER = ("monitoring", "ml", "document", "research")  # deterministic order for traces and reports


def plan(intent: dict[str, Any], options: dict[str, Any], has_patient: bool, urgent: bool, task: str) -> dict[str, Any]:
    notes: list[str] = []
    if urgent:
        return {
            "mode": "urgent",
            "agents": [],
            "parallel": False,
            "report_type": None,
            "action": None,
            "notes": ["Urgent symptoms mentioned: emergency guidance is given first and no analysis runs."],
        }
    name = intent["name"]
    if name == "out_of_scope":
        return {
            "mode": "out_of_scope",
            "agents": [],
            "parallel": False,
            "report_type": None,
            "action": None,
            "notes": [],
        }
    action: dict[str, Any] | None = None
    if name == "share_report":
        action = {
            "type": ApprovalAction.SHARE_REPORT.value,
            "report_id": options.get("report_id"),
            "recipient_id": options.get("recipient_id"),
        }
        return {"mode": "share", "agents": [], "parallel": False, "report_type": None, "action": action, "notes": []}

    agents = [a for a in ORDER if a in set(intent.get("domains", []))]
    if not has_patient:
        dropped = [a for a in agents if a in PATIENT_AGENTS]
        agents = [a for a in agents if a not in PATIENT_AGENTS]
        if dropped:
            notes.append("No patient was selected, so measurements and model results were not included.")
    report_type = intent.get("report_type")
    if name == "report" and report_type == ReportType.DOCUMENT_RESEARCH and not agents:
        agents = ["research", "document"]
    record = options.get("record_to_patient_record")  # None: the task decides; False: a draft only
    if has_patient and (record or (record is None and task == "report")):
        action = {"type": ApprovalAction.RECORD_REPORT.value}
    if options.get("notify"):
        action = {"type": ApprovalAction.EXTERNAL_NOTIFICATION.value}
    return {
        "mode": "report" if name == "report" else "answer",
        "agents": agents,
        "parallel": len(agents) > 1,
        "report_type": report_type,
        "period_days": intent.get("period_days", 30),
        "ml_models": intent.get("ml_models", []),
        "action": action,
        "notes": notes,
    }
