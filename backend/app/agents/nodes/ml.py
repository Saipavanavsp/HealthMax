"""ML agent: runs or reads the Phase 3 models through their services and reports each output with the model's
version, training data provenance and limitations.

* never bypasses checksum validation (the services load verified artifacts only) and never invents results:
  a model that is not installed, lacks consent or has no valid input is reported as unavailable;
* new activity / fall-like predictions run only on a recording the user chose (``options.activity_recording_id``
  / ``options.fall_recording_id``); fall-like detection from an agent never records events;
* never presents a fall-like event as a confirmed fall: every one needs a person to review it.
"""

from __future__ import annotations

from typing import Any

from app.agents.nodes.common import AgentTools, fmt
from app.agents.state import AgentState
from app.agents.tools import ToolError

MODEL_IDS = {"anomaly": "anomaly", "fall": "fall", "activity": "har"}
SYNTHETIC_FALL_NOTE = (
    "The fall-like event classifier was trained and evaluated on synthetic signals only. Its real-world accuracy "
    "is unknown, and every fall-like event needs a person to review it."
)
NO_REAL_FALL_VALIDATION = "Real-world validation of fall-like event detection has not been performed."


def _model_ref(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": p.get("model"),
        "version": p.get("version"),
        "variant": p.get("variant"),
        "data_kind": (p.get("evaluation") or {}).get("data_kind"),
        "dataset": (p.get("training_data") or {}).get("dataset"),
        "synthetic_training_data": p.get("synthetic_training_data"),
        "real_world_validation": p.get("real_world_validation"),
    }


def ml_agent(state: AgentState, t: AgentTools) -> dict[str, Any]:
    plan = state.get("plan") or {}
    opts = state.get("options") or {}
    wanted = [m for m in plan.get("ml_models") or ["anomaly"] if m in MODEL_IDS]
    consent = bool((state.get("consent_status") or {}).get("ai_processing"))
    models = {m: t.call("get_model_metadata", {"model_id": MODEL_IDS[m]}) for m in wanted}
    facts: list[dict[str, Any]] = []
    notes: list[str] = []
    outputs: dict[str, Any] = {}

    def fact(text: str, model: str, **kw: Any) -> None:
        p = models.get(model, {})
        facts.append(
            {
                "ref": f"P{len(facts) + 1}",
                "kind": "model_output",
                "text": text,
                "model": _model_ref(p)
                if p.get("available")
                else {"name": MODEL_IDS[model], "version": None, "available": False},
                **kw,
            }
        )

    if "anomaly" in wanted:
        try:
            run = t.call(
                "analyze_health_anomaly", {"analysis_days": min(30, max(3, int(plan.get("period_days") or 14)))}
            )
        except ToolError as exc:
            outputs["anomaly"] = {"status": "unavailable", "code": exc.code, "reason": exc.message}
            notes.append(f"Unusual-change analysis was not available: {exc.message}")
        else:
            flagged = [x for x in run["days"] if x["flagged"]]
            outputs["anomaly"] = {
                "status": "ok",
                "analysis_start": run["analysis_start"],
                "analysis_end": run["analysis_end"],
                "days_analysed": len(run["days"]),
                "flagged_days": len(flagged),
                "methods_run": run["methods_run"],
                "methods_skipped": run["methods_skipped"],
                "includes_simulated": run["includes_simulated"],
            }
            if not run["methods_run"]:
                fact(
                    "Unusual-change analysis could not run because there is not enough earlier data for a baseline.",
                    "anomaly",
                )
            elif flagged:
                dates = ", ".join(x["date"] for x in flagged[:5])
                first = "; ".join(x["deviations"][0]["text"] for x in flagged[:2] if x["deviations"])
                fact(
                    f"{len(flagged)} of {len(run['days'])} recent days stood out from this person's own baseline "
                    f"({dates}). {first}".strip(),
                    "anomaly",
                    confidence=[x["confidence"] for x in flagged],
                )
            else:
                fact(
                    f"No day between {run['analysis_start']} and {run['analysis_end']} stood out from this "
                    "person's own baseline.",
                    "anomaly",
                )
            if not consent:
                notes.append(
                    "Only the statistical check ran: the machine-learning checks need the patient's AI "
                    "analysis consent."
                )

    if "fall" in wanted:
        fp = models["fall"]
        if not fp.get("available"):
            notes.append(
                "No fall-model metadata is installed; fall-like events come from the rule-based detector only."
            )
        elif fp.get("synthetic_training_data"):
            notes.append(SYNTHETIC_FALL_NOTE)
        notes.append(NO_REAL_FALL_VALIDATION)
        try:
            ev = t.call("get_fall_event_history", {"limit": 20})
        except ToolError as exc:
            outputs["fall_history"] = {"status": "unavailable", "code": exc.code, "reason": exc.message}
        else:
            outputs["fall_history"] = {
                "status": "ok",
                "pending_review": ev["pending_review"],
                "total_events": ev["total_events"],
                "requires_human_review": True,
            }
            if ev["pending_review"]:
                fact(
                    f"{ev['pending_review']} fall-like events are waiting for a person to review them (most recent "
                    f"{ev['pending'][0]['occurred_at'][:10]}). The agents cannot confirm or dismiss fall-like "
                    "events.",
                    "fall",
                    confidence=[p["confidence"] for p in ev["pending"]],
                    verification_status="pending_review",
                )
            else:
                fact(f"No fall-like events are waiting for review ({ev['total_events']} recorded in total).", "fall")
        rec = opts.get("fall_recording_id")
        if rec:
            try:
                r = t.call("detect_fall_like_event", {"recording_id": str(rec)})
            except ToolError as exc:
                outputs["fall_detection"] = {"status": "unavailable", "code": exc.code, "reason": exc.message}
                notes.append(f"Fall-like event detection did not run: {exc.message}")
            else:
                outputs["fall_detection"] = {
                    "status": "ok",
                    **{
                        k: r[k]
                        for k in (
                            "recording_id",
                            "method",
                            "candidates",
                            "fall_like_candidates",
                            "max_confidence",
                            "verification_status",
                            "events_created",
                        )
                    },
                }
                fact(
                    f"On the chosen demonstration recording, the detector found {r['fall_like_candidates']} "
                    f"fall-like pattern(s) among {r['candidates']} candidate window(s) (method {r['method']}). "
                    "This is not a confirmed fall; nothing was recorded and a person must review any event.",
                    "fall",
                    verification_status="not_recorded",
                )

    if "activity" in wanted:
        if not models["activity"].get("available"):
            notes.append("No activity-recognition model is installed.")
        try:
            act = t.call("get_activity_history", {"limit": 5})
        except ToolError as exc:
            outputs["activity_history"] = {"status": "unavailable", "code": exc.code, "reason": exc.message}
        else:
            outputs["activity_history"] = {"status": "ok", "total": act["total"]}
            if act["items"]:
                a = act["items"][0]
                label = (a["dominant_activity"] or "unknown").replace("_", " ")
                fact(
                    f"Latest stored activity analysis ({a['recorded_at'][:10]}, {fmt(a['duration_s'])} s): mostly "
                    f"{label}, by model {a['model_variant']} version {a['model_version']}.",
                    "activity",
                    confidence=a.get("mean_confidence"),
                )
            else:
                fact("No activity-recognition results are stored.", "activity")
        rec = opts.get("activity_recording_id")
        if rec and models["activity"].get("available"):
            try:
                r = t.call("predict_activity", {"recording_id": str(rec)})
            except ToolError as exc:
                outputs["activity_prediction"] = {"status": "unavailable", "code": exc.code, "reason": exc.message}
                notes.append(f"Activity recognition did not run: {exc.message}")
            else:
                outputs["activity_prediction"] = {
                    "status": "ok",
                    **{
                        k: r[k]
                        for k in (
                            "recording_id",
                            "source",
                            "windows",
                            "dominant_activity",
                            "mean_confidence",
                            "low_confidence_windows",
                        )
                    },
                }
                fact(
                    f"On the chosen recording ({r['source'].replace('_', ' ')}, {fmt(r['duration_s'])} s), the "
                    f"activity model labelled most of {r['windows']} windows as "
                    f"{(r['dominant_activity'] or 'unknown').replace('_', ' ')}.",
                    "activity",
                    confidence=r.get("mean_confidence"),
                )

    limitations: list[str] = []
    for p in models.values():
        for lim in p.get("limitations", []):
            if lim not in limitations:
                limitations.append(lim)
    statuses = [o["status"] for o in outputs.values()]
    status = (
        "ok"
        if facts
        else ("unavailable" if statuses and all(s == "unavailable" for s in statuses) else "insufficient_evidence")
    )
    res: dict[str, Any] = {
        "status": status,
        "facts": facts,
        "notes": notes,
        "limitations": limitations,
        "outputs": outputs,
        "models": {
            m: {
                k: p.get(k)
                for k in (
                    "model",
                    "available",
                    "version",
                    "variant",
                    "task",
                    "training_data",
                    "evaluation",
                    "real_world_validation",
                    "synthetic_training_data",
                    "reason",
                )
            }
            for m, p in models.items()
        },
        "_trace": {
            "models_available": [m for m, p in models.items() if p.get("available")],
            **{k: v["status"] for k, v in outputs.items()},
        },
    }
    if status == "unavailable":
        res.update(code="models_unavailable", reason="No model output was available.")
    return res
