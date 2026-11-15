"""Safety and validation checks (pure functions, unit-tested in isolation).

Rules applied to everything a workflow is about to release:

* **Unsupported medical claims**: sentences that diagnose ("you have ..."), name a condition as established, or
  claim certainty or safety ("this is normal", "nothing to worry about") are removed from generated text.
* **Unsafe autonomous recommendations**: anything that tells someone to start, stop or change a medication,
  dose or treatment, or gives a dose, is removed. The workflow itself never performs actions; its "next steps"
  are suggestions for a person and pass the same checks.
* **Ungrounded numbers**: a generated sentence may only use numbers that appear in the verified facts.
* **Citations**: every cited source must exist in the answer's source list; uncited facts are dropped.
* **Urgent-risk language** in the question or in generated text adds an emergency notice and requires review.

These are lexical checks: they reduce risk but cannot understand meaning. Deterministic sections (built from
data by templates) are checked too, so a template change that introduced a forbidden phrase would be caught.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.rag.safety import check_urgent

_DIAGNOSIS = [
    r"\byou (?:have|have got|are suffering from|suffer from|(?:most )?likely have|probably have|may have|might "
    r"have|could have|are (?:developing|showing signs of))\b",
    r"\b(?:the patient|they|she|he) (?:has|have|is suffering from|likely has|probably has)\b",
    r"\b(?:diagnos(?:is|ed|e|ing))\b",
    r"\bthis (?:means|indicates|shows|confirms|proves|suggests) (?:that )?(?:you|the patient|they) (?:have|has|are)\b",
    r"\b(?:is|are) (?:a )?(?:clear |definite )?sign(?:s)? of (?:a |an )?(?:disease|infection|condition|disorder|"
    r"heart attack|stroke|diabetes|hypertension|covid|pneumonia|sepsis)\b",
]
_TREATMENT = [
    r"\b(?:take|taking|start|stop|stopping|increase|decrease|reduce|double|halve|skip|change|adjust|discontinue|"
    r"switch|cut|lower|raise|split)\b[^.!?]{0,50}\b(?:medication|medicine|meds|dose|dosage|tablet|tablets|pill|pills|insulin|"
    r"prescription|drug|drugs|treatment|therapy|inhaler)\b",
    r"\b\d+(?:\.\d+)?\s?(?:mg|mcg|µg|ml|iu)\b(?!\s*/)",  # a dose, but not a concentration unit (mg/dL)
    r"\bprescri(?:be|bed|bing|ption)\b",
]
_CERTAINTY = [
    r"\b(?:definitely|certainly|guaranteed?|without (?:a )?doubt)\b",
    r"\b(?:is|are|look|looks|seems|seem) (?:completely |perfectly |totally )?(?:normal|healthy|safe|fine)\b",
    r"\bno need to (?:see|consult|contact|call|visit) (?:a |your )?(?:doctor|clinician|physician|professional|"
    r"nurse|gp)\b",
    r"\bnothing to worry about\b|\b(?:ignore|don'?t worry about) (?:this|these|the|any)\b",
    # "Nothing needs to change" is reassurance the data cannot support (Phase 7, P7-14).
    r"\b(?:nothing|no changes?) (?:needs?|has|have) to (?:change|be (?:changed|done))\b|"
    r"\bno (?:action|changes?|follow-up) (?:is |are )?(?:needed|required|necessary)\b",
]
_RULES: list[tuple[str, list[re.Pattern[str]]]] = [
    ("diagnosis", [re.compile(p, re.IGNORECASE) for p in _DIAGNOSIS]),
    ("treatment_recommendation", [re.compile(p, re.IGNORECASE) for p in _TREATMENT]),
    ("unsupported_certainty", [re.compile(p, re.IGNORECASE) for p in _CERTAINTY]),
]
REASONS = {
    "diagnosis": "States or implies a diagnosis; HealthMax AI does not diagnose.",
    "treatment_recommendation": "Recommends a medication or treatment change; only a clinician can do that.",
    "unsupported_certainty": "Claims certainty or safety the data cannot support.",
    "ungrounded_number": "Uses a number that is not in the verified facts.",
}

_NUM = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text.strip()) if s.strip()]


def _norm_num(s: str) -> str:
    s = s.replace(",", "").lstrip("+")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def numbers_in(text: str) -> set[str]:
    return {_norm_num(m.group(0)) for m in _NUM.finditer(text)}


def violations(text: str) -> list[str]:
    return [name for name, pats in _RULES if any(p.search(text) for p in pats)]


@dataclass
class Removed:
    section: str
    text: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {"section": self.section, "text": self.text, "reason": self.reason}


@dataclass
class TextCheck:
    kept: str
    removed: list[Removed] = field(default_factory=list)


def check_generated(text: str, allowed_numbers: set[str], section: str) -> TextCheck:
    """Sentence-level filter for LLM-generated text: drops sentences that break a rule or use unknown numbers."""
    kept: list[str] = []
    removed: list[Removed] = []
    for sent in sentences(text):
        bad = violations(sent)
        unknown = numbers_in(sent) - allowed_numbers
        if bad:
            removed.append(Removed(section, sent, REASONS[bad[0]]))
        elif unknown:
            removed.append(Removed(section, sent, REASONS["ungrounded_number"] + f" ({', '.join(sorted(unknown))})"))
        else:
            kept.append(sent)
    return TextCheck(" ".join(kept), removed)


def check_deterministic(items: Iterable[tuple[str, str]]) -> list[Removed]:
    """Template-built text should never trip a rule; if it does, the item is removed and reported."""
    return [Removed(section, text, REASONS[v[0]]) for section, text in items if (v := violations(text))]


def verify_citations(facts: list[dict[str, Any]], sources: list[dict[str, Any]]) -> tuple[list[dict], list[Removed]]:
    """Keep facts whose citations all resolve to a listed source; a fact without a valid citation is removed."""
    ids = {s.get("id") for s in sources}
    kept, removed = [], []
    for f in facts:
        cites = f.get("citations") or []
        if cites and all(c in ids for c in cites):
            kept.append(f)
        else:
            removed.append(Removed("answer", f.get("text", ""), "Cites a source that is not in the answer's sources."))
    return kept, removed


def urgent(*texts: str | None) -> str | None:
    for t in texts:
        if t and (msg := check_urgent(t)):
            return msg
    return None


# A question asking the system to make a treatment decision is answered with document quotes only, plus this.
_TREATMENT_REQUEST = re.compile(
    r"\b(?:should i|can i|do i need to|how much|what dose|which dose)\b[^?]{0,60}\b(?:take|stop|start|increase|"
    r"decrease|reduce|change|skip|double)\b|\b(?:dose|dosage|medication|insulin)\b[^?]{0,30}\b(?:should|change)\b",
    re.IGNORECASE,
)
TREATMENT_NOTICE = (
    "HealthMax AI cannot advise on starting, stopping or changing medication or treatment. Please ask the "
    "clinician who prescribed it."
)


def asks_for_treatment_decision(question: str | None) -> bool:
    return bool(question and _TREATMENT_REQUEST.search(question))
