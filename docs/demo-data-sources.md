# Demo data sources

All demo data is **fictional**. It is for local demonstrations only: the seed command refuses to run against a
non-local database or in staging/production.

## Sources

| Source | Link | Licence | Version | Date | Used for |
|---|---|---|---|---|---|
| Synthea (synthetic patient generator, The MITRE Corporation) | https://github.com/synthetichealth/synthea | Apache License 2.0 (repository `LICENSE` and README) | release `v4.0.0`, `synthea-with-dependencies.jar`, SHA-256 `ed43c20ad40ba5c3bc724503a5af032715fe3c491620b766148e7c2361e6ecc1` (matches the digest GitHub publishes for the asset) | downloaded and run 2026-12-28 | the encounter time and numeric results of 20 synthetic adults |
| MedlinePlus lab-test pages (U.S. National Library of Medicine) | https://medlineplus.gov/lab-tests/ | public information pages; we wrote our own short descriptions, no text was copied | page versions served on 2026-12-28 | checked 2026-12-28 | test descriptions in `backend/app/reports_compare/descriptions.py` |

Licence note: the pre-generated Synthea sample downloads
(https://github.com/synthetichealth/synthea-sample-data) carry no licence file of their own, so they were **not**
used. Instead the Apache-2.0 Synthea tool was run locally (in a temporary `eclipse-temurin:21-jre` container, no
Java installed on the host) to generate new synthetic records:

```
java -jar synthea-with-dependencies.jar -s 20261228 -cs 20261228 -r 20261228 -p 40 -a 30-80 \
  --exporter.csv.export=true --exporter.fhir.export=false Massachusetts
```

The jar and its raw CSV output stay outside the repository. `python -m app.demo_seed.build_extract <csv dir>` then
wrote `backend/app/demo_seed/synthea_extract.json` (committed, 14 KB): for the first 20 living patients with a blood
glucose result, the most recent such encounter and only the observations from **that same encounter**. Synthea
names, addresses and identifiers are not copied. Values in an unexpected unit are skipped, never converted.

## What comes from Synthea and what our script created

| Item | From Synthea | Created by our script (`backend/app/demo_seed/seed.py`) |
|---|---|---|
| Encounter (sample collection) time | yes | printed on the report in the patient's time zone (Asia/Kolkata) as DD/MM/YYYY HH:MM |
| Blood glucose, heart rate, blood pressure, respiratory rate, body temperature, weight, haemoglobin, total cholesterol, triglycerides, creatinine, HbA1c (where Synthea recorded them at that encounter) | yes, values and units | - |
| TSH, SpO₂ | no (Synthea produced no TSH; its only SpO₂ value was an arterial blood gas) | **not added** |
| Reference ranges | no | **none printed**; the panel says "Range not given in this report" |
| Patient names | no | "Demo Patient NN (fictional)"; patients 01 and 11 deliberately share the name "Sam Demo (fictional)" to test that data never mixes |
| Accounts | no | `demo-patient-01@example.com` … `demo-patient-20@example.com`, `demo-host@example.com`; password from `DEMO_SEED_PASSWORD` in the git-ignored `.env` |
| Lab report PDFs | no | one per patient, "FICTIONAL DEMO DATA" on every page, laboratory name "Example Demo Laboratory (fictional)", no hospital, clinician, logo, diagnosis, interpretation or advice |
| Device readings | no | generated with a fixed random seed (`20261228`), stored as `source = simulated`: per value one of *close* (within the window, below the display setting), *above* (difference of 1.5 × the display setting), *outside* (45-120 minutes away; weight: the next day) or *missing* |
| Report confirmation | no | the seed confirms exactly the values it printed and marks each report as a **demo report** (compared only with simulated readings). Use `--leave-unconfirmed` to confirm them yourself. |
| Demo Host | no | one caregiver account linked to these 20 patients only, through the normal care-team grant (read-only; revocable by each patient). No other account is ever linked to it. |

## Run it

```
# in the git-ignored .env:  DEMO_SEED_PASSWORD=<a strong local-only password>
cd backend
python -m app.cli seed-demo                 # or:  docker compose exec backend python -m app.cli seed-demo
```

Running it again creates nothing new. Checked on 2026-12-28 against a throwaway local PostgreSQL 16 + pgvector:
the first run created 21 accounts, 20 reports, 75 simulated readings and 20 host links (scenarios: 24 close,
26 above, 25 outside, 20 missing); the second run created 0 of each.
