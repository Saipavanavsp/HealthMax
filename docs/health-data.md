# Health data

## Metrics

All values are stored in one canonical unit per metric. Alternative input units are converted on the way in.
Values outside the *plausibility range* are rejected as likely entry or unit errors. Plausibility ranges are
not clinical ranges.

| Metric (`metric_type`) | Canonical unit | Also accepted | Plausible range | Default highlight thresholds | Daily value |
| --- | --- | --- | --- | --- | --- |
| `heart_rate` | bpm | – | 20–250 | 50 / 110 | mean |
| `spo2` | % | – | 50–100 | 92 / – | mean |
| `systolic_bp` | mmHg | – | 50–260 | 90 / 140 | mean |
| `diastolic_bp` | mmHg | – | 30–160 | 60 / 90 | mean |
| `respiratory_rate` | breaths/min | – | 4–60 | 10 / 24 | mean |
| `body_temperature` | °C | °F, degF, F, degC, C | 30–45 | 35.5 / 38.0 | mean |
| `blood_glucose` | mg/dL | mmol/L | 20–600 | 70 / 180 | mean |
| `weight` | kg | lb, lbs | 1–400 | – | mean |
| `steps` | steps | – | 0–100,000 per record | – | sum |
| `active_minutes` | min | – | 0–1,440 | – | sum |
| `sleep_duration` | h | min, hours, hr | 0–24 | – | sum |

The source of truth is `backend/app/monitoring/catalog.py`, also served at `GET /api/v1/health/metrics`.

**Default thresholds** are commonly quoted adult reference values. They only decide which readings get
highlighted and counted. They are not diagnostic criteria. Patients (and professionals with access) can change
them per metric. Caregivers can view them but not change them.

## Data sources

Every reading carries a `source`, and every API response includes a human-readable `source_label`. The UI shows
the source next to each value.

| `source` | Meaning | How it is created |
| --- | --- | --- |
| `device` | Actual measurement from a device | Device batch API, or a CSV marked as a device export |
| `manual` | Entered by a person | Manual entry form or API, or a CSV marked as hand-recorded |
| `simulated` | Synthetic demonstration data, not a real person | The simulator endpoint, or the device API with `source=simulated_device` |
| `model_estimate` | Produced by a model, not measured | Reserved for ML services (Phase 3). Clients cannot write it |

Readings are unique per `(patient, metric, measured_at, source)`. Re-importing the same file or re-sending a
device batch skips duplicates instead of creating them.

## CSV import

`POST /api/v1/health/measurements/import` (multipart: `file`, `source` = `device` | `manual`). UTF-8 only,
5 MB maximum, and at most 50,000 rows. A template is available from
`GET /api/v1/health/measurements/import/template`.

```csv
measured_at,metric_type,value,unit,notes,device_id
2026-01-15T08:00:00Z,heart_rate,72,bpm,,
2026-01-15 07:30,weight,165.4,lb,,
```

- `measured_at`: ISO 8601. A value without a UTC offset is read in the patient's profile time zone.
- Rows are validated one by one. Valid rows are imported, and invalid rows come back as
  `{"row": <line number>, "error": "..."}` (the first 200 are kept with the import record).
- Every import is recorded (`GET /api/v1/health/imports`) with total, imported, duplicate and rejected counts.

## Device and wearable integration

`POST /api/v1/health/measurements/batch` accepts up to 1,000 readings per request:

```json
{
  "device_id": "watch-7f3a",
  "source": "device",
  "measurements": [
    {"metric_type": "heart_rate", "value": 64, "measured_at": "2026-01-15T08:00:00Z"},
    {"metric_type": "steps", "value": 412, "measured_at": "2026-01-15T08:59:00Z"}
  ]
}
```

The response is `{created, duplicates, rejected, errors: [{index, error}]}`. The call is idempotent, so it is
safe to retry. A device gateway authenticates with a bearer token for the patient, or for a professional with
access and `?patient_id=`.

To connect a vendor platform (Fitbit, Withings, Apple HealthKit export, etc.), write an adapter that maps the
vendor's types to the metric table above, converts to ISO 8601 UTC timestamps, and posts batches. Per-device
credentials (scoped API keys) are planned. Until then, adapters run with a user's token.

## Simulated demonstration data

`POST /api/v1/health/simulate {"days": 1-180, "seed"?}` (patients only, own account) replaces that patient's
previous simulated data with a new deterministic series. It covers every metric, with a circadian heart-rate
pattern, exercise bouts, nightly sleep and twice-daily blood pressure. **One episode is deliberately injected:**
three days of raised heart rate, temperature and breathing rate about nine days before the end of the period.
The response reports its dates, so the anomaly detector added in Phase 3 can be checked against a known answer.
`DELETE /api/v1/health/simulate` removes only simulated readings.

Simulated readings are labelled in every place they appear: the source badges, a banner on the trend view, and
the response fields `includes_simulated` and `notice`.

## Trends

`GET /api/v1/health/trends?metric_type=&days=` groups readings by **calendar day in the patient's time zone**.
It returns:

- the daily mean, min and max (point metrics) or daily total (cumulative metrics), with days that have no
  readings as gaps (`count: 0`);
- a summary of the period, plus the mean of the previous period of the same length and the percentage change;
- counts of readings below and above the thresholds (per reading for point metrics, per daily total for
  cumulative ones);
- counts by data source, and a notice that the trend is informational.

## Access and audit

The care-relationship policy governs every endpoint. Patients have full access to their own data. Caregivers
can read. Professionals can read and write, but can only delete readings they recorded themselves. Writes are
always audited. Reads are audited when someone other than the patient reads. Audit details hold metric names
and counts, never values.
