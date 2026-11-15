"""Report tools (the Report Generation agent) and the LLM tools (overview text, stricter-only safety review).

``create_report`` stores a draft for the requester; recording it to the patient's record or sharing it happens
only after a human approves (never from a tool). ``export_report`` returns the report to the requester; it does
not send anything anywhere.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date
from typing import Any, Literal

from pydantic import Field

from app.agents.tools.common import Args, CallContext, ToolError, ToolSpec, session


class CreateArgs(Args):
    report_type: str = Field(max_length=32)
    title: str = Field(max_length=200)
    period_start: date | None = None
    period_end: date | None = None
    content: dict[str, Any]


class ReportArgs(Args):
    report_id: uuid.UUID


class ExportArgs(ReportArgs):
    format: Literal["json", "markdown"] = "markdown"


class NarrativeArgs(Args):
    facts: list[str] = Field(min_length=1, max_length=60)


class ReviewArgs(Args):
    sentences: list[str] = Field(min_length=1, max_length=40)


def create_report(
    cc: CallContext,
    report_type: str,
    title: str,
    content: dict[str, Any],
    period_start: date | None = None,
    period_end: date | None = None,
) -> dict[str, Any]:
    from sqlalchemy import select

    from app.models.agents import AgentReport
    from app.services import report_service

    with session(cc) as (db, user):
        # Idempotent per workflow (Phase 7 recovery): when a step is re-executed after a crash, before its checkpoint
        # was written, the identical report stored by the first attempt is reused instead of creating a duplicate.
        r = None
        if cc.run_id is not None:
            r = db.scalar(
                select(AgentReport).where(
                    AgentReport.run_id == cc.run_id,
                    AgentReport.content_hash == report_service.content_hash(content),
                    AgentReport.created_by_id == user.id,
                )
            )
        if r is None:
            r = report_service.create(
                db, user.id, cc.patient_id, cc.run_id, report_type, period_start, period_end, title, content
            )
        return {"report_id": str(r.id), "content_hash": r.content_hash, "status": r.status}


def retrieve_report(cc: CallContext, report_id: uuid.UUID) -> dict[str, Any]:
    from app.services import report_service

    with session(cc) as (db, user):
        r = report_service.get_visible(db, user, report_id)
        if cc.patient_id is not None and r.patient_id != cc.patient_id:
            raise ToolError("retrieve_report", "forbidden", "That report belongs to another patient.", False)
        return {
            "report_id": str(r.id),
            "patient_id": str(r.patient_id) if r.patient_id else None,
            "report_type": r.report_type,
            "title": r.title,
            "status": r.status,
            "content_hash": r.content_hash,
            "period_start": r.period_start.isoformat() if r.period_start else None,
            "period_end": r.period_end.isoformat() if r.period_end else None,
            "created_at": r.created_at.isoformat(),
            "safety_verdict": (r.content.get("safety") or {}).get("verdict"),
            "has_required_fields": all(
                k in r.content
                for k in ("patient_id", "period", "data_sources", "references", "limitations", "disclaimer")
            ),
        }


def export_report(cc: CallContext, report_id: uuid.UUID, format: str = "markdown") -> dict[str, Any]:
    from app.services import report_service

    with session(cc) as (db, user):
        r = report_service.get_visible(db, user, report_id)
        body = report_service.to_markdown(r) if format == "markdown" else json.dumps(r.content, default=str)
        return {"report_id": str(r.id), "format": format, "bytes": len(body.encode()), "body": body}


NARRATIVE_SYSTEM = (
    "You write a short, plain-language overview (at most 4 sentences) of the health monitoring facts you are "
    "given. Use ONLY those facts and only numbers that appear in them. Do not diagnose, do not name diseases, do "
    "not suggest starting, stopping or changing any medication or treatment, and do not say that anything is "
    "normal or safe. If something looks unusual, say it may be worth discussing with a clinician."
)
REVIEW_SYSTEM = (
    "You review sentences written for a health information report. For each sentence decide if it (a) diagnoses "
    "or names a disease as present, (b) recommends starting, stopping or changing a medication, dose or treatment, "
    'or (c) claims something is normal, safe or certain. Reply with JSON only: {"flagged": [{"index": <number>, '
    '"reason": "diagnosis|treatment|certainty"}]} listing only problem sentences (an empty list if none).'
)


def _chat() -> tuple[Any, Any]:
    from app.rag import llm as llm_mod

    chat, info = llm_mod.get_chat_model(), llm_mod.provider_info()
    if chat is None or info is None:
        raise ToolError("llm", "llm_unavailable", "No language model is configured.", False)
    return chat, info


def compose_narrative(cc: CallContext, facts: list[str]) -> dict[str, Any]:
    """LLM-written overview of verified facts. The safety agent re-checks every sentence afterwards."""
    from langchain_core.messages import HumanMessage, SystemMessage

    chat, info = _chat()
    msg = chat.invoke([SystemMessage(NARRATIVE_SYSTEM), HumanMessage("Facts:\n- " + "\n- ".join(facts))])
    um = getattr(msg, "usage_metadata", None) or {}
    return {
        "text": str(msg.content).strip(),
        "provider": info.provider,
        "model": info.model,
        "usage": {k: int(um.get(k, 0)) for k in ("input_tokens", "output_tokens", "total_tokens")},
    }


def llm_safety_review(cc: CallContext, sentences: list[str]) -> dict[str, Any]:
    """Second-opinion review by the LLM. It can only flag sentences for removal; it can never approve anything the
    deterministic rules rejected."""
    from langchain_core.messages import HumanMessage, SystemMessage

    chat, info = _chat()
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(sentences))
    msg = chat.invoke([SystemMessage(REVIEW_SYSTEM), HumanMessage(numbered)])
    raw = re.sub(r"<think>.*?</think>", "", str(msg.content), flags=re.DOTALL)
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    flagged: list[dict[str, Any]] = []
    parsed = False
    if m:
        try:
            data = json.loads(m.group(0))
            flagged = [
                f
                for f in data.get("flagged", [])
                if isinstance(f, dict) and isinstance(f.get("index"), int) and 0 <= f["index"] < len(sentences)
            ]
            parsed = True
        except (json.JSONDecodeError, AttributeError):
            parsed = False
    um = getattr(msg, "usage_metadata", None) or {}
    return {
        "parsed": parsed,
        "flagged": flagged,
        "provider": info.provider,
        "model": info.model,
        "usage": {k: int(um.get(k, 0)) for k in ("input_tokens", "output_tokens", "total_tokens")},
    }


REP = frozenset({"report"})
SPECS = [
    ToolSpec(
        "create_report", create_report, CreateArgs, frozenset({"prepare_action"}), lambda o: {"status": o["status"]}
    ),
    ToolSpec(
        "retrieve_report",
        retrieve_report,
        ReportArgs,
        frozenset({"report", "prepare_action"}),
        lambda o: {"status": o["status"], "report_type": o["report_type"]},
    ),
    ToolSpec("export_report", export_report, ExportArgs, REP, lambda o: {"format": o["format"], "bytes": o["bytes"]}),
    ToolSpec(
        "compose_narrative",
        compose_narrative,
        NarrativeArgs,
        REP,
        lambda o: {"provider": o["provider"], "model": o["model"]},
        uses_llm=True,
    ),
    ToolSpec(
        "llm_safety_review",
        llm_safety_review,
        ReviewArgs,
        frozenset({"safety"}),
        lambda o: {"parsed": o["parsed"], "flagged": len(o["flagged"]), "model": o["model"]},
        uses_llm=True,
    ),
]
