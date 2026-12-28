"""Read test values and the sample collection time from a lab report's extracted page text.

Rules only (no language model), and deliberately cautious: anything unclear is left blank with a note so the
person reviewing the report fills it in. In particular:

* only the *sample collection* time is used - never a printed, reported, received or upload time;
* dates are read as DD/MM/YYYY (e.g. 28/12/2026) in the patient's time zone; a date that is not valid as
  DD/MM/YYYY is not reinterpreted as MM/DD/YYYY;
* a date without a time is not given a time;
* two different results for the same test leave the value blank;
* HbA1c, estimated average glucose and urine glucose are never read as blood glucose.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from app.reports_compare.catalog import TESTS, ReportTest

_NUM = r"\d{1,4}(?:[.,]\d{1,3})?"

# "Sample collected: 28/12/2026 08:15", "Collection date/time - 28-12-2026 8:15 AM", "Specimen collected on ..."
_COLLECTED = re.compile(
    r"\b(?:sample|specimen)?\s*collect(?:ed|ion)\b"
    r"(?:\s+(?:date|time|on|at|and|&|/))*\s*(?:date\s*(?:and|&|/)\s*time)?\s*[:\-]?\s*"
    r"(?P<d>\d{1,2})[/.\-](?P<m>\d{1,2})[/.\-](?P<y>\d{4})"
    r"(?:[ \t,T]+(?:at[ \t]+)?(?P<H>\d{1,2})[:.](?P<M>\d{2})(?:[:.]\d{2})?[ \t]*(?P<ap>[AaPp]\.?[Mm]\.?)?)?",
    re.IGNORECASE,
)
_RANGE = re.compile(rf"(?<![\d.,])(?:{_NUM}\s*(?:-|–|to)\s*{_NUM}|(?:<|>|≤|≥|<=|>=)\s*{_NUM})", re.IGNORECASE)
_EAG = re.compile(r"estimated\s+average|\beag\b|mean\s+(?:blood\s+)?glucose", re.IGNORECASE)


@dataclass
class ExtractedValue:
    test_key: str
    value: float | None
    unit: str | None
    reference_range: str | None
    page: int | None
    note: str | None = None


@dataclass
class Extraction:
    collected_at: datetime | None = None  # UTC
    collected_at_text: str | None = None
    note: str | None = None
    values: list[ExtractedValue] = field(default_factory=list)


def _num(text: str) -> float:
    return float(text.replace(",", "."))


def _collection(pages: list[tuple[int, str]], tz: ZoneInfo) -> tuple[datetime | None, str | None, str | None]:
    found: dict[tuple[int, ...], str] = {}
    date_only: list[str] = []
    invalid: list[str] = []
    for _, text in pages:
        for m in _COLLECTED.finditer(text):
            raw = " ".join(m.group(0).split())[:120]
            d, mo, y = int(m["d"]), int(m["m"]), int(m["y"])
            if m["H"] is None:
                date_only.append(raw)
                continue
            hour, minute = int(m["H"]), int(m["M"])
            ap = (m["ap"] or "").lower().replace(".", "")
            if ap:
                if not 1 <= hour <= 12:
                    invalid.append(raw)
                    continue
                hour = hour % 12 + (12 if ap == "pm" else 0)
            try:
                if not 1900 <= y <= 2100:
                    raise ValueError
                datetime(y, mo, d, hour, minute)
            except ValueError:
                invalid.append(raw)
                continue
            found.setdefault((y, mo, d, hour, minute), raw)
    if len(found) == 1:
        (y, mo, d, hour, minute), raw = next(iter(found.items()))
        local = datetime(y, mo, d, hour, minute, tzinfo=tz)
        return local.astimezone(UTC), raw, None
    if len(found) > 1:
        return None, None, "More than one sample collection time is printed. Enter the one that applies."
    if invalid:
        return None, invalid[0], "The collection date could not be read as DD/MM/YYYY. Enter it."
    if date_only:
        return None, date_only[0], "The report shows a collection date but no time. Enter the time before comparing."
    return None, None, "No sample collection time was found on the report. Enter it before comparing."


def _unit_at(test: ReportTest, text: str) -> tuple[str | None, int]:
    """A unit printed right at the start of ``text`` (after spaces): (display unit, characters consumed)."""
    for printed, display in sorted(test.units.items(), key=lambda kv: -len(kv[0])):
        parts = [re.escape(ch) for ch in printed]
        pat = re.compile(r"\s*" + r"\s*".join(parts) + r"(?![a-z])", re.IGNORECASE)
        m = pat.match(text)
        if m:
            return display, m.end()
    return None, 0


_FLAG = re.compile(r"\s*(?:\(?\b[HL]\b\)?|\*{1,2}|↑|↓)?")
_RANGE_AT = re.compile(
    rf"\s*(?:(?:ref(?:erence)?\.?\s*(?:range|interval)?|range)\s*[:\-]?\s*)?({_RANGE.pattern})", re.IGNORECASE
)


def _excluded(test: ReportTest, text: str, start: int, label: str) -> bool:
    """Is this mention a different test (e.g. urine glucose, HbA1c, estimated average glucose)?"""
    before = text[max(0, start - 30) : start]
    words = re.findall(r"[A-Za-z0-9]+", before)
    # Only the two words right before the test name ("Urine", "Estimated average"), so the previous row of a table
    # (e.g. "Urine glucose Negative") does not leak into the next one.
    near = " ".join(words[-2:])
    return any(pat is not None and (pat.search(label) or pat.search(near)) for pat in (test.exclude, _EAG))


def _read_test(test: ReportTest, pages: list[tuple[int, str]]) -> ExtractedValue | None:
    hits: list[tuple[float, str | None, str | None, int]] = []
    unclear_page: int | None = None
    for page, text in pages:
        for m in test.label_pattern.finditer(text):
            if _excluded(test, text, m.start(), m.group(0)):
                continue
            rest = text[m.end() : m.end() + 120]
            v = re.match(rf"[ \t:|\-–=]*(?P<v>{_NUM})(?![\d/:])", rest)
            if v is None:
                unclear_page = unclear_page or page
                continue
            pos = v.end()
            flag = _FLAG.match(rest, pos)
            pos = flag.end() if flag else pos
            unit, used = _unit_at(test, rest[pos:])
            pos += used
            rng = _RANGE_AT.match(rest, pos)
            hits.append((_num(v["v"]), unit, rng.group(1).strip() if rng else None, page))
    if not hits:
        if unclear_page is not None:
            return ExtractedValue(
                test.key, None, None, None, unclear_page, f"{test.label} is mentioned but its value could not be read."
            )
        return None
    distinct = {(h[0], h[1]) for h in hits}
    if len(distinct) > 1:
        return ExtractedValue(
            test.key,
            None,
            None,
            None,
            hits[0][3],
            f"Several {test.label.lower()} results were found. Enter the one to use.",
        )
    value, unit, printed_range, page = hits[0]
    note = None if unit else "The unit could not be read. Enter it."
    return ExtractedValue(test.key, value, unit, printed_range, page, note)


def extract(pages: list[tuple[int, str]], tz: ZoneInfo) -> Extraction:
    """``pages``: (page number, extracted text). ``tz``: the patient's time zone."""
    collected_at, raw, note = _collection(pages, tz)
    out = Extraction(collected_at=collected_at, collected_at_text=raw, note=note)
    for test in TESTS.values():
        ev = _read_test(test, pages)
        if ev is not None:
            out.values.append(ev)
    return out
