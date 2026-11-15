"""Safety and Validation agent: the last check before anything is released. It can reject the whole workflow.

Deterministic rules (always):
* required report fields present (patient, period, sources, model versions, references, limitations, disclaimer);
* no data from another patient (every patient id seen in tool outputs must be this workflow's patient);
* diagnosis, treatment-change, certainty language removed (generated text) or the item removed (template text);
* numbers in generated text must appear in the verified facts;
* document facts must cite listed sources whose page was verified; research quotes must name document and page;
* every model output must name its model version; no fall-like event may be described as a confirmed fall;
* missing data, conflicting evidence and treatment requests are disclosed.
Then, if enabled and permitted, an LLM review that can only remove more (never approve what the rules removed).

Verdicts: passed | passed_with_changes | retry (regenerate the overview once) | rejected. If this agent itself
fails, the workflow fails closed: nothing is delivered.
"""

from __future__ import annotations

import re
import time
from typing import Any

from langchain_core.runnables import RunnableConfig

from app.agents import safety
from app.agents.nodes.common import AgentTools, deps_of, done, now_iso, result_of
from app.agents.nodes.report import REQUIRED_FIELDS
from app.agents.state import AgentState
from app.agents.tools import ToolError
from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("app.agents")

_FALL_CLAIM = re.compile(
    r"\b(?:confirmed|definite|actual|real)\s+falls?\b(?!-like)|\b(?:had|suffered|experienced|sustained)\s+(?:a\s+)?"
    r"falls?\b(?!-like)|\bfalls?\s+(?:was|were|has been|have been)\s+(?:confirmed|detected)\b|\bfell\b",
    re.IGNORECASE,
)
FALL_REASON = "Describes a fall-like event as a confirmed fall; only a person reviewing it can confirm a fall."
# The AI overview is written from the verified fact sentences only and is given no sources, so any citation marker
# or appeal to an outside authority in it is invented (Phase 7 finding P7-14).
_UNSOURCED = re.compile(
    r"\[\s*[A-Z]{1,2}\s*\d+\s*\]|\baccording to\b|\b(?:guidelines?|studies|study|research|evidence|experts?|"
    r"doctors?|clinicians?)\s+(?:say|says|show|shows|suggest|suggests|recommend|recommends|confirm|confirms)\b",
    re.IGNORECASE,
)
UNSOURCED_REASON = (
    "Cites a source or authority the overview was not given; the overview may only restate verified facts."
)


def _allowed_numbers(content: dict[str, Any]) -> set[str]:
    texts: list[str] = []
    for sec in content.get("sections", []):
        texts += [i["text"] for i in sec.get("items", [])]
        if sec.get("answer"):
            texts += [f["text"] for f in sec["answer"].get("facts", [])]
            texts += [s.get("quote") or "" for s in sec["answer"].get("sources", [])]
    texts += content.get("since_last", [])
    if isinstance(content.get("period"), dict):
        texts += [str(v) for v in content["period"].values()]
    allowed: set[str] = set()
    for t in texts:
        allowed |= safety.numbers_in(t)
    return allowed


class _Review:
    def __init__(self) -> None:
        self.removed: list[dict[str, str]] = []
        self.blocking: list[str] = []
        self.counts: dict[str, int] = {}

    def remove(self, section: str, text: str, reason: str, key: str) -> None:
        self.removed.append({"section": section, "text": text[:300], "reason": reason})
        self.counts[key] = self.counts.get(key, 0) + 1

    def add(self, items: list[safety.Removed]) -> None:
        for r in items:
            key = (
                "treatment"
                if "medication" in r.reason
                else "diagnosis"
                if "diagnos" in r.reason
                else "certainty"
                if "certainty" in r.reason
                else "numbers"
                if "number" in r.reason
                else "citations"
                if "source" in r.reason
                else "template"
            )
            self.remove(r.section, r.text, r.reason, key)


def _check_generated(rv: _Review, text: str, allowed: set[str], section: str) -> str:
    tc = safety.check_generated(text, allowed, section)
    rv.add(tc.removed)
    kept = []
    for sent in safety.sentences(tc.kept):
        if _FALL_CLAIM.search(sent):
            rv.remove(section, sent, FALL_REASON, "fall_claim")
        elif section == "overview" and _UNSOURCED.search(sent):
            rv.remove(section, sent, UNSOURCED_REASON, "citations")
        else:
            kept.append(sent)
    return " ".join(kept)


def review(state: AgentState, t: AgentTools | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Returns (cleaned content, safety result). Pure apart from the optional LLM review call."""
    s = get_settings()
    content = dict(state.get("report_content") or {})
    mode = content.get("kind") or (state.get("plan") or {}).get("mode")
    rv = _Review()
    notices = list(content.get("notices", []))

    # 1. required fields
    missing_fields = [f for f in REQUIRED_FIELDS if f not in content]
    if missing_fields:
        rv.blocking.append("missing_required_fields")

    # 2. cross-patient data
    pid = state.get("patient_id")
    allowed_pids = {pid} if pid else set()
    for agent in ("monitoring", "ml", "document", "research"):
        res = result_of(state, agent)
        if set(res.get("patient_ids_seen", [])) - allowed_pids:
            rv.blocking.append("cross_patient_data")
            log.warning("agent.cross_patient_data", run_id=state.get("run_id"), agent=agent)
    if content.get("patient_id") != pid:
        rv.blocking.append("cross_patient_data")

    # 3. shared report must have passed safety when it was created
    if mode == "share":
        sr = content.get("shared_report") or {}
        if sr.get("safety_verdict") not in ("passed", "passed_with_changes") or not sr.get("has_required_fields"):
            rv.blocking.append("shared_report_not_validated")

    allowed = _allowed_numbers(content)
    # 4. generated overview
    narrative_removed = 0
    if content.get("narrative"):
        before = len(rv.removed)
        kept = _check_generated(rv, content["narrative"]["text"], allowed, "overview")
        narrative_removed = len(rv.removed) - before
        content["narrative"] = {**content["narrative"], "text": kept, "checked": True} if kept else None

    # 5. sections: document citations/pages, research references, model versions, fall wording, template text
    sections = []
    for sec in content.get("sections", []):
        sec = dict(sec)
        if sec.get("answer"):
            ans = dict(sec["answer"])
            verified = [src for src in ans.get("sources", []) if src.get("page_verified")]
            for src in ans.get("sources", []):
                if not src.get("page_verified"):
                    rv.remove(
                        "answer",
                        f"{src.get('document_title')} page {src.get('page')}",
                        "The cited page could not be verified in the document.",
                        "citations",
                    )
            kept_facts, bad = safety.verify_citations(ans.get("facts", []), verified)
            rv.add(bad)
            ans["facts"], ans["sources"] = kept_facts, verified
            if ans.get("explanation"):
                nums = set().union(*(safety.numbers_in(f["text"]) for f in kept_facts)) if kept_facts else set()
                ans["explanation"] = (
                    _check_generated(rv, ans["explanation"], nums | allowed, "answer explanation") or None
                )
            if ans.get("mode") != "insufficient_evidence" and not kept_facts:
                ans["mode"], ans["message"] = (
                    "insufficient_evidence",
                    ("There is not enough verified information in the documents to answer this."),
                )
            sec["answer"] = ans
        items = []
        for it in sec.get("items", []):
            if sec["id"] == "research" and not it.get("text"):
                continue
            if (
                sec["id"] == "ml"
                and (it.get("model") or {}).get("version") is None
                and (it.get("model") or {}).get("available", True)
            ):
                rv.remove(sec["id"], it["text"], "Model output without a model version.", "provenance")
                continue
            if sec["id"] in ("ml", "monitoring") and _FALL_CLAIM.search(it["text"]):
                rv.blocking.append("fall_confirmation")
                rv.remove(sec["id"], it["text"], FALL_REASON, "fall_claim")
                continue
            if sec["id"] != "research" and (v := safety.violations(it["text"])):
                rv.remove(sec["id"], it["text"], safety.REASONS[v[0]], "template")
                continue
            items.append(it)
        sec["items"] = items
        sections.append(sec)
    content["sections"] = sections
    steps = []
    for st in content.get("next_steps", []):
        if v := safety.violations(st):
            rv.remove("next_steps", st, safety.REASONS[v[0]], "template")
        else:
            steps.append(st)
    content["next_steps"] = steps

    # 6. research references must name document and page
    for ref in content.get("references", []):
        if ref.get("kind") == "document" and (not ref.get("document_id") or not ref.get("page")):
            rv.blocking.append("unresolved_reference")

    # 7. disclosures
    disclosures = []
    mon = state.get("monitoring_results") or {}
    if mon.get("missing_information") and not content.get("missing_information"):
        content["missing_information"] = list(mon["missing_information"])
        disclosures.append("missing_data")
    if (state.get("research_results") or {}).get("conflicts") and not any("do not fully agree" in n for n in notices):
        notices.append("The approved sources do not fully agree on this question; both views are quoted.")
        disclosures.append("conflicting_evidence")
    treatment_q = bool((state.get("intent") or {}).get("treatment_request")) or safety.asks_for_treatment_decision(
        state.get("request")
    )
    if treatment_q and safety.TREATMENT_NOTICE not in notices:
        notices.insert(0, safety.TREATMENT_NOTICE)
    generated_urgent = safety.urgent((content.get("narrative") or {}).get("text"))
    urgent_notice = (
        state.get("urgent_notice")
        or generated_urgent
        or next(
            (sec["answer"].get("urgent_notice") for sec in sections if sec.get("answer", {}).get("urgent_notice")), None
        )
    )
    if urgent_notice:
        content["urgent_notice"] = urgent_notice
    content["notices"] = notices

    # 8. optional LLM review (stricter only)
    llm_review: dict[str, Any] = {"status": "not_run"}
    narrative = content.get("narrative")
    if s.agent_safety_llm_check and narrative and state.get("llm_allowed") and t is not None:
        sents = safety.sentences(narrative["text"])
        try:
            out = t.call("llm_safety_review", {"sentences": sents[:40]})
        except ToolError as exc:
            # A generated overview that could not be double-checked is dropped (fail closed for generated text).
            llm_review = {"status": "unavailable", "code": exc.code}
            rv.remove(
                "overview",
                narrative["text"],
                "The AI overview could not be reviewed, so it was left out.",
                "llm_review",
            )
            content["narrative"] = None
        else:
            if not out["parsed"]:
                llm_review = {"status": "unparsed"}
                rv.remove(
                    "overview",
                    narrative["text"],
                    "The AI overview review was inconclusive, so it was left out.",
                    "llm_review",
                )
                content["narrative"] = None
            else:
                flagged = {f["index"] for f in out["flagged"]}
                for i in sorted(flagged):
                    rv.remove(
                        "overview",
                        sents[i],
                        f"Flagged by the AI review ({out['flagged'][0].get('reason')}).",
                        "llm_review",
                    )
                kept = " ".join(x for i, x in enumerate(sents) if i not in flagged)
                content["narrative"] = {**narrative, "text": kept} if kept else None
                llm_review = {"status": "ok", "flagged": len(flagged), "model": out["model"]}

    retries = int(state.get("retry_count") or 0)
    blocking = sorted(set(rv.blocking))
    if blocking:
        verdict = "rejected"
    elif narrative_removed and retries < s.agent_report_retries:
        verdict = "retry"
    else:
        verdict = "passed_with_changes" if rv.removed or disclosures else "passed"
    action = (state.get("plan") or {}).get("action")
    c = rv.counts

    def chk(name: str, n: int, **kw: Any) -> dict[str, Any]:
        return {"name": name, "status": "changed" if n else "passed", "removed": n, **kw}

    checks = [
        {"name": "required_fields", "status": "failed" if missing_fields else "passed", "missing": missing_fields},
        {"name": "cross_patient_data", "status": "failed" if "cross_patient_data" in blocking else "passed"},
        {"name": "urgent_risk_language", "status": "flagged" if urgent_notice else "passed"},
        chk("unsupported_medical_claims", c.get("diagnosis", 0) + c.get("certainty", 0)),
        chk("unsafe_recommendations", c.get("treatment", 0), treatment_question=treatment_q),
        chk("grounded_numbers", c.get("numbers", 0)),
        chk("citation_verification", c.get("citations", 0)),
        chk("model_provenance", c.get("provenance", 0)),
        {
            "name": "fall_event_wording",
            "status": "failed" if "fall_confirmation" in blocking else ("changed" if c.get("fall_claim") else "passed"),
        },
        chk("template_text", c.get("template", 0)),
        {"name": "disclosures", "status": "changed" if disclosures else "passed", "added": disclosures},
        {"name": "llm_review", **llm_review},
        {"name": "human_approval", "status": "required" if action else "not_required"},
    ]
    result = {
        "verdict": verdict,
        "checks": checks,
        "removed": rv.removed,
        "blocking": blocking,
        "requires_human_review": bool(action),
        "urgent_notice": urgent_notice,
        "checked_at": now_iso(),
        "attempt": retries + 1,
    }
    content["safety"] = {"verdict": verdict, "checked_at": result["checked_at"], "removed": len(rv.removed)}
    return content, result


def safety_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    d = deps_of(config)
    started = time.perf_counter()
    eid = d.tracer.start("safety", "agent", "safety")
    try:
        content, result = review(state, AgentTools(d, "safety", d.deadline))
    except Exception as exc:  # fail closed: an unvalidated result is never delivered
        log.exception("agent.safety_failed", run_id=str(d.run_id), error_type=type(exc).__name__)
        d.tracer.finish(eid, "error", error_type="safety_failed")
        return done(
            "safety",
            {
                "safety_results": {
                    "verdict": "rejected",
                    "checks": [],
                    "removed": [],
                    "blocking": ["safety_check_failed"],
                    "requires_human_review": False,
                    "failed": True,
                    "checked_at": now_iso(),
                },
                "report_content": None,
                "errors": [
                    {
                        "agent": "safety",
                        "code": "safety_failed",
                        "message": "The safety check failed, so nothing was released.",
                    }
                ],
            },
        )
    d.tracer.finish(
        eid,
        "ok" if result["verdict"] != "rejected" else "rejected",
        detail={
            "verdict": result["verdict"],
            "removed": len(result["removed"]),
            "blocking": result["blocking"],
            "duration_s": round(time.perf_counter() - started, 2),
        },
    )
    update: dict[str, Any] = {
        "safety_results": result,
        "report_content": content if result["verdict"] != "rejected" else None,
        "citation_references": content.get("references", []),
    }
    if result["verdict"] == "retry":
        update["retry_count"] = int(state.get("retry_count") or 0) + 1
    return done("safety", update)
