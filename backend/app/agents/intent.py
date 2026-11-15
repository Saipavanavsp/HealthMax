"""Intent classification: which kind of request this is, which data domains it needs, which period.

Rule-based first (deterministic, explainable, no LLM call); an optional LLM fallback (``AGENT_INTENT_LLM_FALLBACK``)
is consulted only when the rules find nothing clear. An explicit ``task`` from the client overrides both.

Intents: monitoring_summary, document_question, research_question, ml_analysis, report, share_report, combined,
out_of_scope. Domains (agents): monitoring, document, research, ml.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_MONITORING = [
    r"heart ?rate",
    r"\bpulse\b",
    r"blood pressure",
    r"\bbp\b",
    r"systolic",
    r"diastolic",
    r"\bspo2\b",
    r"oxygen",
    r"saturation",
    r"temperature",
    r"\bfever\b",
    r"respiratory",
    r"breathing rate",
    r"\bweight\b",
    r"\bsteps?\b",
    r"\bsleep",
    r"readings?",
    r"measurements?",
    r"\bvitals?\b",
    r"\btrends?\b",
    r"glucose",
    r"blood sugar",
    r"monitoring",
    r"\bdata\b",
]
_DOCUMENT = [
    r"\bdocuments?\b",
    r"\bletter\b",
    r"discharge",
    r"uploaded",
    r"\bpdf\b",
    r"\bfiles?\b",
    r"my records?",
    r"(what|where) does (my|the) .{0,30}(say|mention|state)",
    r"according to (my|the) (letter|document|record|report)",
    r"\bleaflet\b",
    r"\bhandbook\b",
    r"\bprotocol\b",
]
_RESEARCH = [
    r"\bresearch\b",
    r"\bevidence\b",
    r"\bstud(y|ies)\b",
    r"guidelines?",
    r"literature",
    r"\btrials?\b",
    r"what is known",
    r"recommended by",
    r"\bsources?\b say",
]
_ML = {
    "anomaly": [r"anomal", r"\bunusual\b", r"abnormal", r"out of (the )?ordinary", r"stood out", r"outlier"],
    "fall": [r"\bfalls?\b", r"\bfell\b", r"fall-like", r"falling"],
    "activity": [r"\bactivity\b", r"\bactive\b", r"sedentary", r"how much .{0,20}(walk|move)", r"walking time"],
}
_ML_GENERIC = [r"\bmodels?\b", r"predict", r"\bml\b", r"machine learning", r"detect(ion|ed)?\b"]
_REPORT = [r"\breport\b", r"\bsummar(y|ise|ize)\b", r"\boverview\b", r"\brecap\b"]
_SHARE = [
    r"\b(share|send|forward)\b.{0,60}\b(report|summary|results?)\b",
    r"\b(share|send)\b.{0,40}\b(caregiver|carer|doctor|nurse|care team|gp|daughter|son|wife|husband)\b",
]
_TREATMENT = [
    r"\b(should|can|do) i (take|stop|start|increase|decrease|reduce|change|skip|double)\b",
    r"\b(what|which) (dose|dosage|medication|medicine|drug)\b",
    r"\bprescri(be|ption)\b",
    r"\bdosage\b",
]
_PERIODS: list[tuple[str, int]] = [
    (r"\b(today|yesterday|daily|last 24 hours|this morning)\b", 1),
    (r"\b(fortnight|two weeks|2 weeks|last 14 days)\b", 14),
    (r"\b(three months|3 months|quarter|90 days)\b", 90),
    (r"\b(month|monthly|30 days|four weeks|4 weeks)\b", 30),
    (r"\b(week|weekly|7 days|seven days)\b", 7),
]
_LAST_N = re.compile(r"\b(?:last|past|previous)\s+(\d{1,3})\s+days?\b")

ALL_MODELS = ("anomaly", "fall", "activity")
INTENTS = (
    "monitoring_summary",
    "document_question",
    "research_question",
    "ml_analysis",
    "report",
    "share_report",
    "combined",
    "out_of_scope",
)
SINGLE = {
    "monitoring": "monitoring_summary",
    "document": "document_question",
    "research": "research_question",
    "ml": "ml_analysis",
}
EXPLICIT = {
    "monitoring": "monitoring_summary",
    "document": "document_question",
    "question": "document_question",
    "research": "research_question",
    "ml_analysis": "ml_analysis",
    "ml_check": "ml_analysis",
    "report": "report",
    "health_summary": "report",
    "share_report": "share_report",
    "combined": "combined",
}


@dataclass(slots=True)
class Intent:
    name: str
    domains: list[str]
    report_type: str | None
    period_days: int
    confidence: float
    method: str
    matched: list[str] = field(default_factory=list)
    treatment_request: bool = False
    ml_models: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "domains": self.domains,
            "report_type": self.report_type,
            "period_days": self.period_days,
            "confidence": self.confidence,
            "method": self.method,
            "matched": self.matched[:12],
            "treatment_request": self.treatment_request,
            "ml_models": self.ml_models,
        }


def _hits(patterns: list[str], text: str) -> list[str]:
    return [p for p in patterns if re.search(p, text)]


def period_days(text: str, default: int = 30) -> int:
    if m := _LAST_N.search(text):
        return max(1, min(int(m.group(1)), 366))
    for pattern, days in _PERIODS:
        if re.search(pattern, text):
            return days
    return default


def _report_type(t: str, domains: set[str], ml_models: list[str], days: int) -> str:
    if "activity" in ml_models and domains <= {"ml", "monitoring"}:
        return "activity"
    if "anomaly" in ml_models and domains <= {"ml", "monitoring"}:
        return "anomaly"
    if domains and domains <= {"document", "research"}:
        return "document_research"
    if len(domains) > 2:
        return "combined"
    return {1: "daily", 7: "weekly", 30: "monthly"}.get(days, "combined" if len(domains) > 1 else "weekly")


def classify(request: str, task: str = "auto", options: dict[str, Any] | None = None) -> Intent:
    t = " ".join((request or "").lower().split())
    options = options or {}
    treatment = bool(_hits(_TREATMENT, t))
    ml_models = [m for m, pats in _ML.items() if _hits(pats, t)]
    hits = {
        "monitoring": _hits(_MONITORING, t),
        "document": _hits(_DOCUMENT, t),
        "research": _hits(_RESEARCH, t),
        "ml": [m for m in ml_models] + _hits(_ML_GENERIC, t),
    }
    # "fall" alone is a model question; "steps" alone is monitoring; "activity" with steps is both.
    domains = {d for d, h in hits.items() if h}
    matched = [p for h in hits.values() for p in h]
    days = int(options.get("days") or period_days(t, 7 if _hits(_REPORT, t) else 30))

    if task and task != "auto":
        name = EXPLICIT.get(task, "combined")
        dom = {
            "monitoring_summary": ["monitoring"],
            "document_question": ["document"],
            "research_question": ["research"],
            "ml_analysis": ["ml"],
            "share_report": [],
            "combined": sorted(domains) or ["monitoring", "ml"],
        }.get(name)
        if name == "report":
            dom = sorted(domains) if domains else ["monitoring", "ml"]
            if task == "health_summary":
                dom = sorted(domains | {"monitoring", "ml"})
        rtype = options.get("report_type") or (
            _report_type(t, set(dom or []), ml_models, days) if name == "report" else None
        )
        if name == "report" and rtype in ("daily", "weekly", "monthly", "combined"):
            dom = sorted(set(dom or []) | {"monitoring", "ml"})
        if name == "report" and rtype == "document_research":
            dom = sorted(set(dom or []) & {"document", "research"} or {"research", "document"})
        return Intent(name, dom or [], rtype, days, 1.0, "explicit", matched, treatment, ml_models or list(ALL_MODELS))

    if _hits(_SHARE, t):
        return Intent("share_report", [], None, days, 0.9, "rules", [*matched, "share"], treatment, ml_models)
    if options.get("document_ids"):  # the user pointed at specific documents: answer from them
        return Intent(
            "document_question", ["document"], None, days, 0.95, "rules", [*matched, "document_ids"], treatment, []
        )
    if treatment:  # documents may be quoted, but no advice is given (the safety agent adds the notice)
        return Intent("document_question", ["document"], None, days, 0.8, "rules", matched, True, [])
    if _hits(_REPORT, t):
        rdom: set[str] = domains or {"monitoring", "ml"}
        rtype = _report_type(t, rdom, ml_models, days)
        if rtype in ("daily", "weekly", "monthly"):
            rdom = rdom | {"monitoring", "ml"}
        return Intent("report", sorted(rdom), rtype, days, 0.85, "rules", matched, False, ml_models or list(ALL_MODELS))
    if not domains:
        return Intent("out_of_scope", [], None, days, 0.0, "rules", [], False, [])
    if len(domains) == 1:
        (d,) = domains
        strong = len(hits[d]) >= 2 or (d == "ml" and ml_models)
        models = ml_models or (list(ALL_MODELS) if d == "ml" else [])
        return Intent(SINGLE[d], [d], None, days, 0.9 if strong else 0.6, "rules", matched, False, models)
    return Intent("combined", sorted(domains), None, days, 0.75, "rules", matched, False, ml_models or list(ALL_MODELS))


LLM_PROMPT = (
    "Classify the request into exactly one label: monitoring_summary (the person's own health measurements), "
    "document_question (what their uploaded documents say), research_question (evidence or guidelines), "
    "ml_analysis (unusual changes, fall-like events, activity recognition), report (a summary report), "
    "share_report (share a report with someone), out_of_scope. Reply with the label only.\n\nRequest: "
)


def classify_with_fallback(request: str, task: str, options: dict[str, Any], llm_allowed: bool) -> Intent:
    from app.core.config import get_settings

    intent = classify(request, task, options)
    if intent.method != "rules" or intent.confidence >= 0.5 or not llm_allowed:
        return intent
    if not get_settings().agent_intent_llm_fallback:
        return intent
    from app.rag import llm as llm_mod

    chat = llm_mod.get_chat_model()
    if chat is None:
        return intent
    from app.agents.tools.executor import llm_semaphore

    sem = llm_semaphore()
    if not sem.acquire(timeout=get_settings().llm_timeout_seconds):
        return intent
    try:
        label = str(chat.invoke(LLM_PROMPT + request[:1000]).content).strip().lower().split()[0]
    except Exception:  # noqa: BLE001 - the rule result stands
        return intent
    finally:
        sem.release()
    if label in SINGLE.values() or label in ("report", "share_report"):
        dom = {v: [k] for k, v in SINGLE.items()}.get(label, ["monitoring", "ml"] if label == "report" else [])
        return Intent(
            label,
            dom,
            "weekly" if label == "report" else None,
            intent.period_days,
            0.6,
            "rules+llm",
            intent.matched,
            intent.treatment_request,
            list(ALL_MODELS) if "ml" in dom else [],
        )
    return intent
