"""Report Generation agent: assembles the structured result from the agents' facts.

Every report carries the patient identifier, the period, the data sources and their provenance, the model versions,
the document references, the generation time, the limitations and the disclaimer (the safety agent rejects a
report without them). The only free text a language model writes is the optional short overview, which the safety
agent checks sentence by sentence.
"""

from __future__ import annotations

from typing import Any

from app.agents.nodes.common import DISCLAIMER, AgentTools, fmt, now_iso, period_of, result_of
from app.agents.state import AgentState
from app.agents.tools import ToolError
from app.agents.tools.monitoring import PROVENANCE

REQUIRED_FIELDS = (
    "title",
    "report_type",
    "patient_id",
    "period",
    "generated_at",
    "data_sources",
    "model_versions",
    "references",
    "limitations",
    "disclaimer",
)
TITLES = {
    "daily": "Daily health report",
    "weekly": "Weekly health report",
    "monthly": "Monthly health report",
    "activity": "Activity report",
    "anomaly": "Unusual-changes report",
    "document_research": "Document and research report",
    "combined": "Combined health report",
}
ANSWER_TITLES = {
    "monitoring_summary": "Health measurements",
    "document_question": "Answer from your documents",
    "research_question": "Evidence from approved sources",
    "ml_analysis": "Model findings",
    "combined": "Summary",
}
SECTION_TITLES = {
    "monitoring": "Measurements",
    "ml": "Model findings",
    "document": "Answer from the documents",
    "research": "Evidence from approved sources",
}
SOURCE_LABELS = {
    "measurement_summary": "Measurements",
    "model_output": "Model output",
    "library_evidence": "Approved library",
    "document_fact": "Documents",
}
OUT_OF_SCOPE = (
    "I can summarise health measurements, unusual changes, fall-like events and activity results, answer "
    "questions from your documents, find evidence in the approved library, and prepare reports. I could "
    "not match this request to one of those."
)
BASE_LIMITATIONS = [
    "Requests are routed by keyword rules; an unusual wording may be routed to fewer agents than intended.",
    "Safety checks are lexical rules: they reduce risk but do not understand meaning.",
    "Nothing in this result has been reviewed by a clinician unless a review is shown.",
]


def _results(state: AgentState) -> dict[str, dict[str, Any]]:
    return {a: r for a in ("monitoring", "ml", "document", "research") if (r := result_of(state, a))}


def _sections(state: AgentState, outs: dict[str, dict[str, Any]], now: str) -> tuple[list, list, list]:
    sections: list[dict[str, Any]] = []
    references: list[dict[str, Any]] = []
    facts: list[str] = []
    for agent in state.get("selected_agents") or []:
        o = outs.get(agent, {})
        sec: dict[str, Any] = {
            "id": agent,
            "title": SECTION_TITLES[agent],
            "status": o.get("status", "unavailable"),
            "note": o.get("reason") or o.get("summary"),
            "items": [],
            "notes": o.get("notes", []),
        }
        if agent == "document" and o.get("answer"):
            ans = o["answer"]
            sec["answer"] = {
                k: ans.get(k) for k in ("mode", "message", "coverage", "facts", "explanation", "sources", "model")
            }
            for s in ans["sources"]:
                references.append(
                    {
                        "ref": s["id"],
                        "kind": "document",
                        "document_id": s["document_id"],
                        "page": s["page"],
                        "page_verified": s["page_verified"],
                        "source_id": s["source_id"],
                        "description": f"{s['document_title']}, page {s['page']}"
                        + ("" if s["page_verified"] else " (page not verified)"),
                    }
                )
            facts += [f["text"] for f in ans.get("facts", [])]
        for f in o.get("facts", []) if agent != "document" else []:
            item = {
                "ref": f["ref"],
                "text": f["text"],
                "source": SOURCE_LABELS.get(f["kind"], f["kind"]),
                "timestamp": f.get("latest_at") or f.get("period_end") or now,
            }
            if f.get("model"):
                item["model"] = f["model"]
            if f.get("certainty"):
                item["certainty"] = f["certainty"]
            if f.get("verification_status"):
                item["verification_status"] = f["verification_status"]
            if f.get("provenance"):
                item["provenance"] = f["provenance"]
            sec["items"].append(item)
            if agent in ("monitoring", "ml"):
                facts.append(f["text"])
            if f["kind"] == "measurement_summary":
                references.append(
                    {
                        "ref": f["ref"],
                        "kind": "measurements",
                        "metric": f["metric"],
                        "description": f"Stored {f['metric'].replace('_', ' ')} readings, "
                        f"{f['period_start']} to {f['period_end']} ({f['provenance']})",
                    }
                )
            elif f["kind"] == "model_output":
                m = f["model"]
                references.append(
                    {
                        "ref": f["ref"],
                        "kind": "model",
                        "model": m,
                        "description": f"{m.get('name')} model version {m.get('version') or 'unavailable'}"
                        + (f" (evaluated on {m['data_kind']} data)" if m.get("data_kind") else ""),
                    }
                )
            elif f["kind"] == "library_evidence":
                references.append(
                    {
                        "ref": f["ref"],
                        "kind": "document",
                        "document_id": f["document_id"],
                        "page": f["page"],
                        "source_id": f["source_id"],
                        "description": f"{f['document_title']}, page {f['page']}"
                        + (f" ({f['publication_year']})" if f.get("publication_year") else ""),
                    }
                )
        if agent == "research":
            sec["conflicts"] = o.get("conflicts", [])
            sec["external"] = o.get("external", [])
            for i, e in enumerate(o.get("external", []), 1):
                references.append(
                    {
                        "ref": f"X{i}",
                        "kind": "external",
                        "url": e["url"],
                        "description": f"{e['title']} ({e['journal']}, {e['publication_date']}) - "
                        "external record, not verified by HealthMax",
                    }
                )
        sections.append(sec)
    return sections, references, facts


def _data_sources(outs: dict[str, dict[str, Any]]) -> list[str]:
    out: list[str] = []
    mon = outs.get("monitoring")
    if mon and mon.get("source_counts"):
        out.append(
            "Measurements: "
            + ", ".join(f"{n} {PROVENANCE.get(k, k)}" for k, n in sorted(mon["source_counts"].items()) if n)
        )
    ml = outs.get("ml")
    if ml:
        for p in (ml.get("models") or {}).values():
            if p.get("available"):
                td = p.get("training_data") or {}
                out.append(
                    f"Model {p['model']} version {p['version']}: trained on {td.get('dataset')} "
                    f"({td.get('data_kind')}); real-world validation {p.get('real_world_validation')}"
                )
            else:
                out.append(f"Model {p.get('model')}: not installed")
    doc = outs.get("document")
    if doc and doc.get("answer"):
        srcs = doc["answer"]["sources"]
        out.append(
            f"Documents: {len(srcs)} passages from {len({s['document_id'] for s in srcs})} documents you may open"
        )
    res = outs.get("research")
    if res and res.get("status") in ("ok", "insufficient_evidence"):
        out.append(f"Approved library: {res.get('library_documents_searched', 0)} documents searched")
        if res.get("external"):
            out.append("External: PubMed record titles (no abstracts), not verified by HealthMax")
    return out


def _since_last(memory: list[dict[str, Any]], metrics: list[dict[str, Any]]) -> list[str]:
    """Comparison with the previous summary (only kept while the patient consents to AI memory)."""
    if not memory:
        return []
    prev, out = memory[0], []
    for m in metrics:
        p = prev.get("metrics", {}).get(m["metric"])
        if p and p.get("mean") is not None and m["mean"] is not None:
            unit = f" {m['unit']}" if m["unit"] else ""
            out.append(
                f"{m['label']}: average {fmt(p['mean'])}{unit} in the summary of {prev['date']}, "
                f"{fmt(m['mean'])}{unit} now."
            )
    return out


def _next_steps(outs: dict[str, dict[str, Any]]) -> list[str]:
    steps: list[str] = []
    ml = (outs.get("ml") or {}).get("outputs", {})
    if (ml.get("fall_history") or {}).get("pending_review"):
        steps.append("Review the fall-like events waiting on the Fall-like events page and confirm or dismiss each.")
    if any(m.get("above_high") or m.get("below_low") for m in (outs.get("monitoring") or {}).get("metrics", [])):
        steps.append(
            "Look at the readings outside the thresholds and discuss them with the care team if they continue."
        )
    if (ml.get("anomaly") or {}).get("flagged_days"):
        steps.append("Check the unusual days on the Unusual changes page; mention them to a clinician if they persist.")
    return steps


def report_agent(state: AgentState, t: AgentTools) -> dict[str, Any]:
    plan = state.get("plan") or {}
    intent = state.get("intent") or {}
    mode = plan.get("mode", "answer")
    now = now_iso()
    outs = _results(state)
    days = int(plan.get("period_days") or intent.get("period_days") or 30)
    period = (outs.get("monitoring") or {}).get("period") or period_of(days)
    rtype = plan.get("report_type") or intent.get("report_type") or "combined"
    base: dict[str, Any] = {
        "kind": mode,
        "report_type": rtype if mode == "report" else None,
        "patient_id": state.get("patient_id"),
        "period": period,
        "generated_at": now,
        "disclaimer": DISCLAIMER,
        "notices": [],
        "next_steps": [],
        "sections": [],
        "references": [],
        "data_sources": [],
        "model_versions": {},
        "limitations": list(BASE_LIMITATIONS),
        "missing_information": [],
    }

    if mode == "urgent":
        return {
            "status": "ok",
            "content": {**base, "title": "Please get help now", "urgent_notice": state.get("urgent_notice")},
            "_trace": {"kind": mode},
        }
    if mode == "out_of_scope":
        return {
            "status": "ok",
            "content": {**base, "title": "Not something I can help with", "message": OUT_OF_SCOPE},
            "_trace": {"kind": mode},
        }
    if mode == "share":
        action = plan.get("action") or {}
        r = t.call("retrieve_report", {"report_id": action["report_id"]})
        return {
            "status": "ok",
            "content": {
                **base,
                "title": f"Share: {r['title']}",
                "report_type": r["report_type"],
                "period": {"start": r["period_start"], "end": r["period_end"]},
                "shared_report": {
                    k: r[k]
                    for k in (
                        "report_id",
                        "report_type",
                        "title",
                        "status",
                        "content_hash",
                        "created_at",
                        "safety_verdict",
                        "has_required_fields",
                    )
                },
                "recipient_id": action.get("recipient_id"),
                "data_sources": [f"Report {r['report_id']} (content SHA-256 {r['content_hash'][:12]}...)"],
                "references": [
                    {
                        "ref": "R1",
                        "kind": "report",
                        "report_id": r["report_id"],
                        "description": f"{r['title']}, created {r['created_at'][:10]}",
                    }
                ],
            },
            "_trace": {"kind": mode},
        }

    sections, references, fact_texts = _sections(state, outs, now)
    ml = outs.get("ml") or {}
    limitations = list(BASE_LIMITATIONS)
    for lim in [*ml.get("notes", []), *ml.get("limitations", [])]:
        if lim not in limitations:
            limitations.append(lim)
    missing = [m for o in outs.values() for m in o.get("missing_information", [])]
    for o in outs.values():
        if o.get("status") == "unavailable":
            missing.append(f"{SECTION_TITLES[o['agent']]} could not be included: {o.get('reason')}")
    notices = list(state.get("warnings") or [])
    if any(o.get("includes_simulated") for o in outs.values()) or (ml.get("outputs", {}).get("anomaly") or {}).get(
        "includes_simulated"
    ):
        notices.append("Some of the data in this result is simulated demonstration data, not real measurements.")
    if (outs.get("monitoring") or {}).get("includes_estimates"):
        notices.append("Some values are model estimates, not measurements.")
    if (outs.get("document") or {}).get("injection_suspected"):
        notices.append(
            "Some passages contained text that looked like instructions to an AI; it was treated as document text only."
        )
    if (outs.get("research") or {}).get("conflicts"):
        notices.append("The approved sources do not fully agree on this question; both views are quoted.")

    narrative = None
    retry = int(state.get("retry_count") or 0)
    if mode == "report" and fact_texts and state.get("llm_allowed"):
        if retry <= 1:
            try:
                n = t.call("compose_narrative", {"facts": fact_texts[:60]})
                narrative = {
                    "text": n["text"],
                    "generated_by": {"provider": n["provider"], "model": n["model"]},
                    "attempt": retry + 1,
                }
            except ToolError as exc:
                notices.append(f"The AI-written overview is missing: {exc.message}")
    elif mode == "report" and state.get("llm_note"):
        notices.append(str(state["llm_note"]))

    content = {
        **base,
        "title": TITLES.get(rtype, "Health report")
        if mode == "report"
        else ANSWER_TITLES.get(intent.get("name", ""), "Result"),
        "question": state.get("request") if mode == "answer" else None,
        "narrative": narrative,
        "sections": sections,
        "references": references,
        "data_sources": _data_sources(outs),
        "model_versions": {p["model"]: p.get("version") for p in (ml.get("models") or {}).values() if p.get("model")},
        "provenance": ml.get("models") or {},
        "limitations": limitations,
        "missing_information": missing,
        "notices": notices,
        "next_steps": _next_steps(outs),
        "since_last": _since_last(state.get("memory") or [], (outs.get("monitoring") or {}).get("metrics", [])),
        "unavailable": sorted(a for a, o in outs.items() if o.get("status") == "unavailable"),
    }
    return {
        "status": "ok",
        "content": content,
        "_trace": {
            "kind": mode,
            "sections": len(sections),
            "references": len(references),
            "narrative": narrative is not None,
        },
    }
