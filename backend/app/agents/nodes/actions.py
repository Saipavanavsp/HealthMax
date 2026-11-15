"""Actions: storing the validated report, the human approval gate and finalisation.

An approval is bound to one approver (the patient or the responsible professional, never "anyone"), the patient,
the action, the recipient, the report and the SHA-256 of its exact content, and an expiry. The workflow pauses
(LangGraph interrupt; the checkpoint survives restarts) until that approver decides. When it resumes, the decision
is re-read from the database and every binding is checked again; an expired approval is never treated as approved.
Before an approved action runs, the requester's access is re-authorised and the report hash re-verified.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from sqlalchemy import delete, select

from app.agents import authz
from app.agents.nodes.common import AgentTools, as_uuid, aware, deps_of, done, now_iso
from app.agents.nodes.orchestration import MEMORY_KIND
from app.agents.state import AgentState
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.models.agents import AgentApproval, AgentMemory, AgentReport, ApprovalAction, ApprovalStatus
from app.models.user import User
from app.services import audit_service, notification_service, report_service
from app.services.access_control import Access, can_access_patient

MEMORY_KEEP = 5
REASONS = {
    ApprovalAction.RECORD_REPORT.value: "Adding a report to the patient's record makes it visible to the care team.",
    ApprovalAction.SHARE_REPORT.value: "Sharing a report discloses the patient's health information to another "
    "person; only the patient can approve it.",
    ApprovalAction.EXPORT_REPORT.value: "Exporting a report discloses the patient's health information.",
}


def _date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def prepare_action(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Stores a report (as a draft) and, if the plan includes an action, opens the bound approval request."""
    d = deps_of(config)
    started = time.perf_counter()
    plan = state.get("plan") or {}
    content = state.get("report_content") or {}
    action = plan.get("action")
    t = AgentTools(d, "prepare_action", d.deadline)
    report_id: str | None = None
    data_hash: str | None = None
    if plan.get("mode") == "report":
        period = content.get("period") or {}
        r = t.call(
            "create_report",
            {
                "report_type": content.get("report_type") or "combined",
                "title": content.get("title") or "Health report",
                "content": content,
                "period_start": _date(period.get("start")),
                "period_end": _date(period.get("end")),
            },
        )
        report_id, data_hash = r["report_id"], r["content_hash"]
    elif plan.get("mode") == "share" and action:
        r = t.call("retrieve_report", {"report_id": action["report_id"]})
        report_id, data_hash = r["report_id"], r["content_hash"]
    if not action:
        d.tracer.step(
            "prepare_action",
            "agent",
            "prepare_action",
            "ok",
            started=started,
            detail={"report_stored": bool(report_id), "approval": False},
        )
        return done(
            "prepare_action",
            {"proposed_action": {"type": None, "report_id": report_id}, "human_approval_status": "not_required"},
        )

    s = get_settings()
    expires = datetime.now(UTC) + timedelta(hours=s.agent_approval_ttl_hours)
    kind = action["type"]
    with get_sessionmaker()() as db:
        ap = db.scalar(select(AgentApproval).where(AgentApproval.run_id == d.run_id))
        if ap is None:  # (a re-executed node after a crash reuses the same row)
            ap = AgentApproval(run_id=d.run_id, reasons=[])
            db.add(ap)
        ap.action = ApprovalAction(kind)
        ap.approver_user_id = as_uuid(action.get("approver_id"))
        ap.patient_id = as_uuid(state.get("patient_id"))
        ap.recipient_user_id = as_uuid(action.get("recipient_id"))
        ap.report_id = as_uuid(report_id)
        ap.data_hash = data_hash
        ap.reason = REASONS.get(kind)
        ap.reasons = [REASONS.get(kind, "This action needs a person's approval.")]
        ap.status, ap.requested_at, ap.expires_at = ApprovalStatus.PENDING, datetime.now(UTC), expires
        ap.decided_by_id = ap.decided_at = ap.note = None
        db.flush()
        notification_service.on_approval_requested(db, ap, d.requester_id)
        db.commit()
        approval_id = str(ap.id)
    proposed = {
        "type": kind,
        "approval_id": approval_id,
        "approver_id": action.get("approver_id"),
        "recipient_id": action.get("recipient_id"),
        "report_id": report_id,
        "data_hash": data_hash,
        "expires_at": expires.isoformat(),
    }
    d.tracer.step(
        "prepare_action",
        "approval",
        "approval_requested",
        "waiting",
        started=started,
        detail={"action": kind, "report_stored": bool(report_id)},
    )
    return done(
        "prepare_action",
        {"proposed_action": proposed, "human_approval_status": "pending", "execution_status": "awaiting_approval"},
    )


def route_after_prepare(state: AgentState) -> str:
    return "human_approval" if state.get("human_approval_status") == "pending" else "finalize"


def human_approval(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Pauses until the bound approver decides. The resume value is only a wake-up signal: the decision itself is
    read from the approval row and validated against every binding."""
    pa = state.get("proposed_action") or {}
    interrupt({"approval_id": pa.get("approval_id"), "action": pa.get("type"), "expires_at": pa.get("expires_at")})
    d = deps_of(config)
    with get_sessionmaker()() as db:
        ap = db.get(AgentApproval, as_uuid(pa.get("approval_id")))
        status, reason = "rejected", "invalid_approval"
        if ap is not None and ap.run_id == d.run_id:
            expires, decided = aware(ap.expires_at), aware(ap.decided_at)
            if ap.status is ApprovalStatus.EXPIRED or (
                ap.status is ApprovalStatus.PENDING and expires is not None and expires <= datetime.now(UTC)
            ):
                status, reason = "expired", "expired"
            elif ap.status is ApprovalStatus.REJECTED:
                status, reason = "rejected", "declined"
            elif (
                ap.status is ApprovalStatus.APPROVED
                and ap.decided_by_id is not None
                and ap.decided_by_id == ap.approver_user_id
                and str(ap.approver_user_id) == pa.get("approver_id")
                and ap.data_hash == pa.get("data_hash")
                and str(ap.report_id) == str(pa.get("report_id"))
                and decided is not None
                and (expires is None or decided <= expires)
            ):
                status, reason = "approved", "approved"
        approval = {
            "decision": status,
            "reason": reason,
            "decided_by": str(ap.decided_by_id) if ap and ap.decided_by_id else None,
            "decided_at": ap.decided_at.isoformat() if ap and ap.decided_at else None,
            "note": ap.note if ap else None,
        }
    d.tracer.step(
        "human_approval",
        "approval",
        "decision",
        "ok" if status == "approved" else "rejected",
        error_type=None if status == "approved" else reason,
        detail={"decision": status},
    )
    return done("human_approval", {"human_approval_status": status, "approval": approval})


def _snapshot(state: AgentState) -> dict[str, Any] | None:
    mon = state.get("monitoring_results") or {}
    if mon.get("status") != "ok":
        return None
    ml = (state.get("ml_results") or {}).get("outputs", {})
    return {
        "date": datetime.now(UTC).date().isoformat(),
        "period": mon.get("period"),
        "metrics": {
            m["metric"]: {"label": m["label"], "unit": m["unit"], "mean": m["mean"]} for m in mon.get("metrics", [])
        },
        "pending_fall_events": (ml.get("fall_history") or {}).get("pending_review"),
        "flagged_days": (ml.get("anomaly") or {}).get("flagged_days"),
    }


def _execute_action(db: Any, d: Any, state: AgentState, pa: dict[str, Any]) -> str | None:
    """Runs an approved action. Returns an error code if it must not run."""
    pid = as_uuid(state.get("patient_id"))
    requester = db.get(User, d.requester_id)
    action = {"type": pa["type"], "report_id": pa.get("report_id"), "recipient_id": pa.get("recipient_id")}
    if pa["type"] == ApprovalAction.RECORD_REPORT.value:
        action = {"type": pa["type"]}
    if authz.authorize(db, requester, pid, "", action).status != "granted":
        return "access_revoked"
    report = db.get(AgentReport, as_uuid(pa.get("report_id")))
    if report is None or report.patient_id != pid:
        return "report_missing"
    if report.content_hash != pa.get("data_hash") or report_service.content_hash(report.content) != pa.get("data_hash"):
        return "content_changed"
    if pa["type"] == ApprovalAction.RECORD_REPORT.value:
        report_service.record(db, report)
    elif pa["type"] == ApprovalAction.SHARE_REPORT.value:
        report_service.share(
            db, report, uuid.UUID(str(pa["recipient_id"])), d.requester_id, uuid.UUID(str(pa["approval_id"]))
        )
        notification_service.on_report_shared(db, report, uuid.UUID(str(pa["recipient_id"])))
    else:
        return "action_unavailable"
    audit_service.record(
        db,
        f"agent.{pa['type']}",
        ctx=d.cc.ctx,
        actor_id=d.requester_id,
        resource_type="agent_report",
        resource_id=report.id,
        details={"run_id": str(d.run_id), "approval_id": pa.get("approval_id")},
    )
    return None


def finalize(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    d = deps_of(config)
    started = time.perf_counter()
    sr = state.get("safety_results") or {}
    pa = state.get("proposed_action") or {}
    outcome, final, err = "completed", None, None
    if state.get("authorization_status") != "granted":
        outcome = "denied"
    elif sr.get("verdict") not in ("passed", "passed_with_changes"):
        outcome = "safety_failed" if sr.get("failed") or not sr else "blocked"
    elif state.get("human_approval_status") in ("rejected", "expired"):
        outcome = str(state["human_approval_status"])
    else:
        pid = as_uuid(state.get("patient_id"))
        with get_sessionmaker()() as db:
            requester = db.get(User, d.requester_id)
            if (
                requester is None
                or not requester.is_active
                or (pid and not can_access_patient(db, requester, pid, Access.READ))
            ):
                outcome, err = "access_revoked", "access_revoked"
            elif state.get("human_approval_status") == "approved":
                err = _execute_action(db, d, state, pa)
                if err:
                    outcome = "access_revoked" if err == "access_revoked" else "rejected"
                    db.rollback()
                else:
                    db.commit()
            if outcome == "completed":
                final = {
                    **(state.get("report_content") or {}),
                    "released_at": now_iso(),
                    "report_id": pa.get("report_id"),
                }
                if state.get("human_approval_status") == "approved":
                    ap = state.get("approval") or {}
                    final["review"] = {
                        "decision": "approved",
                        "action": pa.get("type"),
                        "reviewer_id": ap.get("decided_by"),
                        "decided_at": ap.get("decided_at"),
                        "note": ap.get("note"),
                        "recipient_id": pa.get("recipient_id"),
                    }
                consent = state.get("consent_status") or {}
                if pid and consent.get("ai_memory") and (snap := _snapshot(state)):
                    db.add(
                        AgentMemory(
                            user_id=d.requester_id, patient_id=pid, run_id=d.run_id, kind=MEMORY_KIND, content=snap
                        )
                    )
                    db.flush()
                    old = db.scalars(
                        select(AgentMemory.id)
                        .where(AgentMemory.user_id == d.requester_id, AgentMemory.patient_id == pid)
                        .order_by(AgentMemory.created_at.desc())
                        .offset(MEMORY_KEEP)
                    ).all()
                    if old:
                        db.execute(delete(AgentMemory).where(AgentMemory.id.in_(old)))
                    db.commit()
    d.tracer.step(
        "finalize",
        "agent",
        "finalize",
        "ok" if outcome == "completed" else "rejected",
        started=started,
        error_type=err,
        detail={"outcome": outcome},
    )
    return done("finalize", {"final": final, "outcome": outcome, "execution_status": "finished"})
