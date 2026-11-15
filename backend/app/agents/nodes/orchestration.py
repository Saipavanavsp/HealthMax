"""Orchestration nodes: authorization, intent classification, task planning, routing, aggregation, report."""

from __future__ import annotations

import time
from typing import Any

from langchain_core.runnables import RunnableConfig
from sqlalchemy import delete, select

from app.agents import authz, planner, safety
from app.agents.intent import classify_with_fallback
from app.agents.nodes.common import as_uuid, deps_of, done, result_of, run_agent
from app.agents.nodes.report import report_agent
from app.agents.state import AGENT_NAMES, AgentState
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.models.agents import AgentMemory
from app.models.user import User
from app.rag import llm as llm_mod
from app.services.activity_service import has_ai_consent

MEMORY_KIND = "health_snapshot"


def llm_policy(patient: User | None) -> tuple[bool, str | None]:
    """Whether any language model may see this workflow's data: a model is configured, the patient consents to AI
    processing, and an external provider is used only with the existing external-processing approval."""
    s = get_settings()
    if llm_mod.provider_info() is None:
        return False, "No language model is configured, so the result contains no AI-written text."
    if patient is not None and not has_ai_consent(patient):
        return False, "No AI-written text: the patient has not consented to AI analysis."
    if s.llm_is_external and not s.llm_external_processing_approved:
        return False, "No AI-written text: the configured AI provider is external and not approved for health data."
    return True, None


def authorize(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    d = deps_of(config)
    started = time.perf_counter()
    pid = as_uuid(state.get("patient_id"))
    memory: list[dict[str, Any]] = []
    with get_sessionmaker()() as db:
        requester = db.get(User, d.requester_id)
        auth = authz.authorize(db, requester, pid, "", None)
        patient = db.get(User, pid) if pid else None
        llm_allowed, llm_note = llm_policy(patient)
        if auth.status == "granted" and pid is not None:
            if auth.consent.get("ai_memory"):
                rows = db.scalars(
                    select(AgentMemory)
                    .where(
                        AgentMemory.user_id == d.requester_id,
                        AgentMemory.patient_id == pid,
                        AgentMemory.kind == MEMORY_KIND,
                    )
                    .order_by(AgentMemory.created_at.desc())
                    .limit(1)
                ).all()
                memory = [r.content for r in rows]
            else:  # consent withdrawn (or never given): nothing is kept about this patient
                db.execute(delete(AgentMemory).where(AgentMemory.patient_id == pid))
                db.commit()
    urgent_notice = safety.urgent(state.get("request"))
    d.tracer.step(
        "supervisor",
        "router",
        "authorize",
        "ok" if auth.status == "granted" else "rejected",
        started=started,
        error_type=None if auth.status == "granted" else "not_authorized",
        detail={
            "authorization": auth.status,
            "ai_consent": auth.consent.get("ai_processing", False),
            "llm_allowed": llm_allowed,
            "memory_items": len(memory),
            "urgent": urgent_notice is not None,
        },
    )
    return done(
        "authorize",
        {
            "authorization_status": auth.status,
            "authorization_reason": auth.reason,
            "consent_status": auth.consent,
            "llm_allowed": llm_allowed,
            "llm_note": llm_note,
            "urgent_notice": urgent_notice,
            "memory": memory,
            "execution_status": "running",
            "retry_count": 0,
        },
    )


def after_authorize(state: AgentState) -> str:
    return "classify_intent" if state.get("authorization_status") == "granted" else "finalize"


def classify_intent(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    d = deps_of(config)
    started = time.perf_counter()
    intent = classify_with_fallback(
        state.get("request") or "",
        state.get("task") or "auto",
        state.get("options") or {},
        bool(state.get("llm_allowed")),
    )
    d.tracer.step(
        "supervisor",
        "router",
        "classify_intent",
        "ok",
        started=started,
        detail={
            "intent": intent.name,
            "method": intent.method,
            "confidence": intent.confidence,
            "domains": intent.domains,
        },
    )
    return done("classify_intent", {"intent": intent.as_dict()})


def plan_tasks(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    d = deps_of(config)
    started = time.perf_counter()
    pid = as_uuid(state.get("patient_id"))
    intent = state.get("intent") or {}
    p = planner.plan(
        intent,
        state.get("options") or {},
        pid is not None,
        bool(state.get("urgent_notice")),
        state.get("task") or "auto",
    )
    update: dict[str, Any] = {"plan": p, "selected_agents": p["agents"], "warnings": p["notes"]}
    if p.get("action"):  # actions are authorised before any work is done for them
        with get_sessionmaker()() as db:
            auth = authz.authorize(db, db.get(User, d.requester_id), pid, intent.get("name", ""), p["action"])
        if auth.status != "granted":
            update.update(authorization_status="denied", authorization_reason=auth.reason, selected_agents=[])
        else:
            p["action"]["approver_id"] = str(auth.approver_id)
    d.tracer.step(
        "supervisor",
        "router",
        "plan",
        "ok" if update.get("authorization_status") != "denied" else "rejected",
        started=started,
        detail={
            "mode": p["mode"],
            "agents": p["agents"],
            "parallel": p["parallel"],
            "action": (p.get("action") or {}).get("type"),
            "report_type": p.get("report_type"),
        },
    )
    return done("plan", update)


def route_after_plan(state: AgentState) -> list[str] | str:
    """Fan out to the selected data agents (one parallel step), or go straight to aggregation."""
    if state.get("authorization_status") != "granted":
        return "finalize"
    agents = [a for a in state.get("selected_agents") or [] if a in AGENT_NAMES]
    return agents or "aggregate"


def aggregate(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    d = deps_of(config)
    started = time.perf_counter()
    statuses = {a: result_of(state, a).get("status") for a in state.get("selected_agents") or []}
    facts = sum(len(result_of(state, a).get("facts", [])) for a in statuses)
    agg = {
        "agents": statuses,
        "facts": facts,
        "unavailable": sorted(a for a, s in statuses.items() if s == "unavailable"),
        "insufficient": sorted(a for a, s in statuses.items() if s == "insufficient_evidence"),
    }
    d.tracer.step(
        "supervisor",
        "router",
        "aggregate",
        "ok",
        started=started,
        detail={"facts": facts, "unavailable": agg["unavailable"]},
    )
    return done("aggregate", {"aggregated": agg, "execution_status": "reporting"})


def report(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    d = deps_of(config)
    res, _ = run_agent("report", state, d, report_agent)
    if res.get("status") != "ok":  # the report could not be built: the safety agent will reject the empty result
        return done(
            "report",
            {
                "report_content": {},
                "errors": [{"agent": "report", "code": res.get("code"), "message": res.get("reason")}],
            },
        )
    return done("report", {"report_content": res["content"], "execution_status": "validating"})


def route_after_safety(state: AgentState) -> str:
    verdict = (state.get("safety_results") or {}).get("verdict")
    if verdict == "retry":
        return "report"
    if verdict in ("passed", "passed_with_changes"):
        return "prepare_action"
    return "finalize"
