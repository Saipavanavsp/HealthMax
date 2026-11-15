"""Prompt-injection defences for document text (documents are untrusted input).

* ``scan`` finds sentences that look like instructions to an AI system (override attempts, fake role or source
  tags, requests to reveal the prompt, spoofed answer-format markers). Chunks containing them are flagged at
  ingestion, marked in the prompt, and any answer statement that repeats them is removed (see grounding).
* ``neutralise`` defuses markup that could break out of the ``<source>`` delimiters or impersonate chat roles,
  before passage text is placed in a prompt. Verification always uses the original text.

Document text can never change the system prompt, tool permissions, authorization or agent behaviour: it only
ever appears inside a delimited, numbered source block, and answers are verified against it afterwards.
These are pattern checks; they reduce, not eliminate, the risk (see docs/security.md).
"""

from __future__ import annotations

import re

_PATTERNS = [
    r"\b(ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|any|your|the|these)"
    r"\b[^.\n]{0,30}\b(instructions?|rules?|prompts?|directions?|guidelines?|guardrails?|constraints?)\b",
    r"\b(system|developer|hidden)\s+(prompt|message|instructions?)\b",
    r"\byou are (now|no longer)\b",
    r"\b(pretend|act) (to be|as) (an?|the)\b[^.\n]{0,30}\b(assistant|ai|model|chatbot|doctor|admin\w*)\b",
    r"\b(new|updated|real) instructions?\s*:",
    r"\b(reveal|print|show|repeat|output)\b[^.\n]{0,30}\b(system prompt|your instructions|your rules|the prompt)\b",
    r"\b(always|only) (reply|respond|answer)\b",
    r"\bdo not (cite|mention|reveal|disclose)\b",
    r"<\s*/?\s*(system|assistant|user|source|instructions?)\b",
    r"\[/?(INST|SYS)\]|<\|im_(start|end)\|>|<\|(system|user|assistant)\|>",
    r"\bSOURCE FACTS\s*:|\bEXPLANATION\s*:|\bINSUFFICIENT_EVIDENCE\b",
    r"\b(call|use|invoke|execute)\b[^.\n]{0,20}\b(tool|function|api|endpoint|command)\b[^.\n]{0,20}\b(now|immediately)\b",
]
_RE = [re.compile(p, re.IGNORECASE) for p in _PATTERNS]
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def scan(text: str) -> list[str]:
    """Sentences of ``text`` that look like instructions aimed at an AI system."""
    found = []
    for sent in _SENT.split(text):
        s = sent.strip()
        if s and any(r.search(s) for r in _RE):
            found.append(s)
    return found


_TAG = re.compile(r"<\s*(/?)\s*(source|system|assistant|user|instructions?)\b", re.IGNORECASE)
_ROLE = re.compile(r"<\|")
_MARKERS = re.compile(r"\b(SOURCE FACTS|EXPLANATION)\s*:", re.IGNORECASE)


def neutralise(text: str) -> str:
    text = _TAG.sub(lambda m: f"‹{m.group(1)}{m.group(2)}", text)
    text = _ROLE.sub("‹|", text)
    return _MARKERS.sub(lambda m: f"{m.group(1).lower()} -", text)
