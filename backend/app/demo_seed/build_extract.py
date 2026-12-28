"""Build ``synthea_extract.json`` from a Synthea CSV export (run once; the JSON is committed so seeding is repeatable).

    python -m app.demo_seed.build_extract <synthea output/csv dir> [--patients 20]

For each living Synthea patient (sorted by Synthea id), the most recent encounter that has a blood glucose result is
taken, and only observations recorded at that SAME encounter are kept, so every value on a demo report comes from
one Synthea encounter and belongs to exactly one patient. Names, addresses and identifiers from Synthea are not
copied: patients are numbered. Nothing is added that Synthea did not produce (Synthea does not produce TSH, so the
demo reports have no TSH).
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

# LOINC code -> (our test key, unit as it will be printed on the report)
CODES = {
    "2339-0": ("blood_glucose", "mg/dL"),
    "8867-4": ("heart_rate", "bpm"),
    "8480-6": ("systolic_bp", "mmHg"),
    "8462-4": ("diastolic_bp", "mmHg"),
    "9279-1": ("respiratory_rate", "/min"),
    "8310-5": ("body_temperature", "Ã‚Â°C"),
    "29463-7": ("weight", "kg"),
    "718-7": ("haemoglobin", "g/dL"),
    "2093-3": ("total_cholesterol", "mg/dL"),
    "2571-8": ("triglycerides", "mg/dL"),
    "38483-4": ("creatinine", "mg/dL"),
    "4548-4": ("hba1c", "%"),
}
EXPECTED_UNITS = {
    "2339-0": "mg/dL",
    "8867-4": "/min",
    "8480-6": "mm[Hg]",
    "8462-4": "mm[Hg]",
    "9279-1": "/min",
    "8310-5": "Cel",
    "29463-7": "kg",
    "718-7": "g/dL",
    "2093-3": "mg/dL",
    "2571-8": "mg/dL",
    "38483-4": "mg/dL",
    "4548-4": "%",
}


def build(csv_dir: Path, n: int) -> dict[str, object]:
    living = []
    with (csv_dir / "patients.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not r.get("DEATHDATE"):
                living.append(r["Id"])
    living.sort()
    wanted = set(living)
    by_encounter: dict[tuple[str, str], dict[str, tuple[float, str]]] = defaultdict(dict)
    stamp: dict[tuple[str, str], str] = {}
    with (csv_dir / "observations.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            code = r["CODE"]
            if r["PATIENT"] not in wanted or code not in CODES or not r["ENCOUNTER"]:
                continue
            if r["UNITS"] != EXPECTED_UNITS[code] or r["TYPE"] != "numeric":
                continue  # never convert silently: skip anything in an unexpected unit
            key = (r["PATIENT"], r["ENCOUNTER"])
            by_encounter[key][CODES[code][0]] = (float(r["VALUE"]), CODES[code][1])
            stamp[key] = r["DATE"]
    patients: list[dict[str, object]] = []
    for pid in living:
        encounters = [k for k in by_encounter if k[0] == pid and "blood_glucose" in by_encounter[k]]
        if not encounters:
            continue
        best = max(encounters, key=lambda k: stamp[k])
        values = by_encounter[best]
        patients.append(
            {
                "index": len(patients) + 1,
                "collected_at_utc": stamp[best],
                "values": {k: {"value": v, "unit": u} for k, (v, u) in sorted(values.items())},
            }
        )
        if len(patients) == n:
            break
    return {
        "source": "Synthea v4.0.0 (synthea-with-dependencies.jar), Apache License 2.0",
        "generated_with": "java -jar synthea-with-dependencies.jar -s 20261228 -cs 20261228 -r 20261228 -p 40 -a 30-80 "
        "--exporter.csv.export=true Massachusetts",
        "note": "Synthetic records. Only the encounter time and the numeric values listed are used.",
        "patients": patients,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_dir", type=Path)
    ap.add_argument("--patients", type=int, default=20)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("synthea_extract.json"))
    a = ap.parse_args()
    data = build(a.csv_dir, a.patients)
    a.out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(data['patients'])} patients to {a.out}")  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
