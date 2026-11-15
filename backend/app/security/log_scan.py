"""Scan captured logs for data that must not be logged (Phase 7 privacy check).

    docker compose logs --no-color backend > /tmp/backend.log
    python -m app.security.log_scan /tmp/backend.log

Patterns: passwords, bearer/JWT tokens, refresh cookies, e-mail addresses, LLM prompts and answers, document text
markers from the test fixtures, and health values. Prints counts per pattern and up to three redacted samples.
"""

from __future__ import annotations

import re
import sys

PATTERNS = {
    "password field": re.compile(r"password\"?\s*[:=]\s*\"?[^\s\",}]{4,}", re.IGNORECASE),
    "JWT": re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    "Bearer header": re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
    "refresh cookie": re.compile(r"hm_refresh=[A-Za-z0-9_-]{10,}"),
    "e-mail address": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "LLM prompt/answer": re.compile(
        r"SOURCE FACTS|EXPLANATION:|You write a short, plain-language overview|Facts:\\n- "
    ),
    "document text (fixtures)": re.compile(
        r"Zentara|resting heart rate between 55 and 85|discharge letter says", re.IGNORECASE
    ),
    "health value": re.compile(
        r"\b(value|heart_rate|spo2|systolic|glucose)\b[\"']?\s*[:=]\s*[\"']?\d+(\.\d+)?", re.IGNORECASE
    ),
    "query string": re.compile(r"path=\S*\?\S+"),
}
ALLOWED_EMAIL = re.compile(r"@(deleted\.invalid)$")


def scan(text: str) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {k: [] for k in PATTERNS}
    for line in text.splitlines():
        for name, pat in PATTERNS.items():
            for m in pat.finditer(line):
                s = m.group(0)
                if name == "e-mail address" and ALLOWED_EMAIL.search(s):
                    continue
                hits[name].append(s)
    return hits


def main(path: str) -> int:
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    hits = scan(text)
    print(f"{len(text.splitlines())} log lines scanned")
    bad = 0
    for name, found in hits.items():
        bad += len(found)
        samples = ", ".join(repr(s[:6] + "…") for s in found[:3])
        print(f"{'FOUND' if found else 'clean'}  {name}: {len(found)}{'  e.g. ' + samples if found else ''}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
