"""Urgent-risk language detection for questions (a first line of defence; Phase 5 adds a safety agent)."""

from __future__ import annotations

import re

_URGENT = [
    (r"\bchest (pain|pressure|tightness)\b", "chest pain"),
    (r"\b(can'?t|cannot|unable to|struggling to|hard to) breathe\b|\bshort(ness)? of breath\b", "difficulty breathing"),
    (r"\b(suicid\w*|kill (myself|himself|herself)|end (my|his|her) life|self[- ]harm)\b", "thoughts of self-harm"),
    (r"\boverdos\w*\b", "possible overdose"),
    (r"\b(face (is )?droop\w*|slurred speech|stroke)\b", "possible stroke signs"),
    (r"\b(unconscious|not breathing|unresponsive|passed out)\b", "loss of consciousness"),
    (r"\b(seizure|convuls\w*)\b", "seizure"),
    (r"\b(anaphyla\w*|throat (is )?(closing|swelling))\b", "severe allergic reaction"),
    (r"\b(severe|heavy|uncontrolled) bleeding\b", "severe bleeding"),
]

URGENT_MESSAGE = (
    "Your question mentions {what}. If this is happening now, call your local emergency number or seek urgent "
    "care immediately. HealthMax AI cannot assess emergencies. If you are thinking about harming yourself, contact "
    "a crisis line or emergency services now."
)


def check_urgent(text: str) -> str | None:
    found = [label for pattern, label in _URGENT if re.search(pattern, text, re.IGNORECASE)]
    if not found:
        return None
    return URGENT_MESSAGE.format(what=", ".join(dict.fromkeys(found)))
