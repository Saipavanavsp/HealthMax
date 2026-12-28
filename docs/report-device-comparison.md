# Lab report vs device comparison

HealthMax can read test values from a patient's own lab report and compare them with the same patient's device
readings taken near the time the sample was collected. The lab report is always the primary value. Nothing here is
a diagnosis, and nothing says whether a value is healthy.

Specification: [report-device-spec.md](report-device-spec.md).

## How it works

1. A patient (or their verified professional) uploads a PDF as a **private `medical_report`**. Upload already
   requires the patient's AI-analysis consent, and the same consent is checked again before values are read.
2. When processing finishes, the report's page text is read **with rules only - no language model**
   (`backend/app/reports_compare/extract.py`):
   - the **sample collection** date and time ("Sample collected: 28/12/2026 08:15"); printed, reported, received
     and upload times are never used;
   - dates are read as **DD/MM/YYYY in the patient's time zone** (Settings → time zone); a date that is not valid as
     DD/MM/YYYY is not reinterpreted, and a date without a time is not given one;
   - each supported test's value, unit and the **reference range exactly as printed**;
   - HbA1c, estimated average glucose and urine glucose are never read as blood glucose;
   - anything unclear (two different results, no unit, no time) is left blank with a note.
3. The values appear in a **Lab report values** panel beside the report in the viewer. The patient confirms or
   corrects them. **Nothing is compared before confirmation.** Caregivers can see the panel but cannot confirm;
   administrators cannot see it at all.
4. Each confirmed value is compared with the **closest reading of the same metric for the same `patient_id`**
   (never matched by name, e-mail or date of birth) within the comparison window:
   - real reports use only `source = device` readings;
   - reports marked **"This is a demo report"** use only `source = simulated` readings and show **Demo data**;
   - manual entries and model estimates are never used; demo and real data are never mixed;
   - with no reading in the window: "No device reading found near this time".
5. Both values are converted with the existing metric catalogue (`app/monitoring/catalog.py`), e.g. mmol/L × 18.016
   → mg/dL, then: `difference = device - report`, `percent = abs(device - report) / report × 100`.
6. The comparison is always shown, lab report first as **"Lab report (primary)"**. When a difference reaches the
   display setting, one in-app notification (kind `report_comparison`) goes to the patient and their active care
   team. The same differences are never notified twice. A reading that arrives **after** confirmation is checked
   too. Device readings are never changed or deleted.

Example notification: "Lab report: 110 mg/dL. Device: 132 mg/dL. Difference: 22 mg/dL (20%). The lab report is used
as the primary value. Ask your doctor if you are unsure."

## Display settings (not medical limits)

These decide only **when a difference is pointed out**. Set them in `.env` (see `.env.example`):

| Setting | Default | Meaning |
|---|---|---|
| `REPORT_COMPARE_WINDOW_MINUTES` | 30 | a device reading must be within this many minutes of the measurement |
| `REPORT_COMPARE_GLUCOSE_PERCENT` | 15 | blood glucose: % difference |
| `REPORT_COMPARE_HEART_RATE_BPM` | 10 | heart rate: bpm |
| `REPORT_COMPARE_BLOOD_PRESSURE_MMHG` | 10 | systolic and diastolic: mmHg |
| `REPORT_COMPARE_SPO2_POINTS` | 3 | SpO₂: percentage points (no relative % is shown for SpO₂) |
| `REPORT_COMPARE_TEMPERATURE_C` | 0.5 | body temperature: °C (°F reports are converted; shown in °C only) |
| `REPORT_COMPARE_RESPIRATORY_RATE` | 4 | breaths/min |
| `REPORT_COMPARE_WEIGHT_PERCENT` | 2 | weight: % difference, matched on the **same local day** instead of the window |

Each value uses the time it was measured: the sample collection time, or a per-value "Measured at" time entered
during confirmation. Steps, active minutes and sleep are never compared. All differences on one report go into
**one** notification; a later new difference updates that same notification.

## Tests read from a report

| Compared with device readings | Lab report only ("Lab report only - no device reading to compare") |
|---|---|
| Blood glucose, heart rate / pulse, blood pressure (e.g. `128/82 mmHg`), SpO₂, body temperature, respiratory rate, body weight | Haemoglobin, total cholesterol, triglycerides, creatinine, HbA1c, TSH |

Lab-only values are confirmed like the others. The reference range is shown **exactly as printed**; when none is
printed the panel says "Range not given in this report". Ranges are never filled in from anywhere else.

Short descriptions (in our own words) come from MedlinePlus lab-test pages opened on 2026-12-28 and are stored with
their link and that date (`backend/app/reports_compare/descriptions.py`): blood glucose, pulse oximetry (SpO₂),
haemoglobin, cholesterol, triglycerides, creatinine, HbA1c and TSH. MedlinePlus has no lab-test page for heart rate,
body temperature, respiratory rate or body weight, and the blood-pressure page was not opened, so those tests show
no description.

## API

| Method | Path | Who |
|---|---|---|
| `GET` | `/api/v1/documents/{id}/lab-review` | patient, active care team (read) |
| `PUT` | `/api/v1/documents/{id}/lab-review` | patient, verified professional (write) |
| `POST` | `/api/v1/documents/{id}/lab-review/extract` | patient, verified professional; refused once confirmed |
| `GET` | `/api/v1/documents/lab-review/tests` | any signed-in user (test catalogue, no patient data) |

Every endpoint resolves the report's patient through `services/access_control.py` (`get_accessible_patient`); the
rules in `can_access_patient` / `accessible_patient_ids` are unchanged. Audit entries record counts only; health
values never go into logs or audit details.

## Data lifecycle

- Tables `report_reviews` and `report_lab_values` (migration `0012`, with a working downgrade).
- **Reindex** keeps values the person confirmed; unconfirmed values are read again.
- **Report deletion** removes the review and its values.
- **Account export** includes them (`lab_report_values`); **account deletion** removes them.

## Try it (local only)

```
cd backend
python -m app.cli demo-glucose --email you@example.com --out ../docs/demo/fictional-lab-report-glucose.pdf
```

This refuses to run unless `DATABASE_URL` points at a local database. It writes the fictional report (also committed
at [demo/fictional-lab-report-glucose.pdf](demo/fictional-lab-report-glucose.pdf)) and adds two **simulated** glucose
readings for that patient: 132 mg/dL 10 minutes after the sample, and 118 mg/dL 55 minutes after (outside the
window). Upload the PDF as a private *Medical report*, open it, tick **This is a demo report**, and confirm: you should
see Lab report 110 mg/dL, Device (simulated) 132 mg/dL, difference +22 mg/dL (20.0%), and one notification.
