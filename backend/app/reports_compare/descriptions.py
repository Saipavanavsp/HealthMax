"""Short, plain-language descriptions of lab tests, in our own words, based on MedlinePlus (medlineplus.gov/lab-tests).

Each entry records the page it was based on and the date it was checked. A test without an entry shows no
description: nothing is written without having opened the source page. Pages opened on 2026-12-28; no MedlinePlus
lab-test page was opened for heart rate, blood pressure, body temperature, respiratory rate or body weight, so
those tests have no description. Descriptions explain what a test measures; they never interpret a result.
"""

from __future__ import annotations

from dataclasses import dataclass

CHECKED = "2026-12-28"


@dataclass(frozen=True, slots=True)
class Description:
    text: str
    url: str
    checked_on: str  # YYYY-MM-DD


def _d(text: str, slug: str) -> Description:
    return Description(text, f"https://medlineplus.gov/lab-tests/{slug}/", CHECKED)


DESCRIPTIONS: dict[str, Description] = {
    "blood_glucose": _d(
        "Measures how much sugar (glucose) is in the blood at the time of the sample. It is often used to look for or "
        "keep track of diabetes and prediabetes.",
        "blood-glucose-test",
    ),
    "spo2": _d(
        "Pulse oximetry estimates how much oxygen the blood is carrying, using a small clip, usually on a fingertip.",
        "pulse-oximetry",
    ),
    "haemoglobin": _d(
        "Measures haemoglobin, the iron-containing protein in red blood cells that carries oxygen around the body. It "
        "is often part of a complete blood count and is used to check for anaemia.",
        "hemoglobin-test",
    ),
    "total_cholesterol": _d(
        "Measures the amount of cholesterol in the blood. Cholesterol tests are usually part of a lipid panel used to "
        "estimate the risk of heart disease.",
        "cholesterol-levels",
    ),
    "triglycerides": _d(
        "Measures triglycerides, a type of fat in the blood. It is often part of a lipid panel used to look at the "
        "risk of heart and blood vessel disease.",
        "triglycerides-test",
    ),
    "creatinine": _d(
        "Measures creatinine, a waste product made by working muscles and removed by the kidneys. It is used to check "
        "how well the kidneys are working, for example in an eGFR estimate.",
        "creatinine-test",
    ),
    "hba1c": _d(
        "Shows the average blood sugar level over roughly the past two to three months. It is different from a "
        "blood glucose test, which measures sugar at a single moment.",
        "hemoglobin-a1c-hba1c-test",
    ),
    "tsh": _d(
        "Measures thyroid-stimulating hormone, which the pituitary gland makes to tell the thyroid how much hormone to "
        "produce. It is used to check how well the thyroid is working.",
        "tsh-thyroid-stimulating-hormone-test",
    ),
}
