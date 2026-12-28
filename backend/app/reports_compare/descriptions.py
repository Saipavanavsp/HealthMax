"""Short, plain-language descriptions of lab tests, in our own words, based on MedlinePlus (medlineplus.gov/lab-tests).

Each entry records the page it was based on and the date it was checked. A test without an entry shows no
description: nothing is written without having read the source page.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Description:
    text: str
    url: str
    checked_on: str  # YYYY-MM-DD


DESCRIPTIONS: dict[str, Description] = {}
