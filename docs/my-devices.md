# My Devices

The **My Devices** page (`/devices`, patients only) brings readings from a patient's own phone, watch or other
devices into **their own account**. It has two parts:

1. **Upload a device file** (Phase 4): a CSV file, or the Apple Health export (`export.zip`, or the `export.xml`
   inside it).
2. **Linked devices** (Phase 5): a per-device key that lets an app or device *add* readings, for example the
   HealthMax Sync Android app (see [android-sync.md](android-sync.md)).

iPhone users: Apple does not let a web app read Apple Health directly. Use **Health app → your picture → Export All
Health Data** and upload the `export.zip` here.

## Who can do what

| Action | Patient (own account) | Caregiver / professional / demo host | Admin |
|---|---|---|---|
| Upload a device file | yes | **no** (403) | **no** (403) |
| Link, list or unlink a device | yes, only their own | **no** (403) | **no** (403) |
| See another patient's device | no: it is "not found" (404) | no | no |

The account that receives readings is always the signed-in patient (upload) or the patient who created the key
(linked device). A `patient_id` in the file, the query string or the request body is ignored.

## Upload a device file

* **Preview first.** Choosing a file sends it to `POST /api/v1/devices/import/preview`. That shows how many readings
  of each type were found, the date range, how many were rejected (and why, for the first 20) and how many records
  are of a type HealthMax does not support. **Nothing is saved.**
* **Import.** "Import these readings" sends the file again to `POST /api/v1/devices/import`. The result shows
  **added / skipped / rejected**. Skipped = already saved + not supported + (for totals) from another app.
* **Same file twice = no duplicates.** One reading per patient, metric, time and source (the existing duplicate-safe
  insert), so the second import adds 0.
* **Streaming.** The browser sends the raw file (`application/octet-stream`). The server writes it in 64 KB pieces
  to a temporary file, stopping as soon as it passes the size limit, and **deletes the file when the request ends**
  (also on errors). The XML is read with a streaming parser, so memory use stays small even for a big export.
* **Supported Apple Health types** (everything else is skipped and counted):

  | Apple Health type | HealthMax metric | Units accepted |
  |---|---|---|
  | HeartRate | Heart rate | count/min |
  | OxygenSaturation | SpO₂ | % (Apple stores 0.97 → 97 %) |
  | BloodPressureSystolic / Diastolic | Blood pressure | mmHg |
  | RespiratoryRate | Respiratory rate | count/min |
  | BodyTemperature | Body temperature | degC, degF (converted to °C) |
  | BloodGlucose | Blood glucose | mg/dL, mmol/L (converted with the catalogue factor 18.016) |
  | BodyMass | Body weight | kg, lb |
  | StepCount | Steps | count |
  | AppleExerciseTime | Active minutes | min |

  **Sleep is not imported.** Apple stores sleep as overlapping stages from several apps; adding them up could count
  the same night twice, and we do not want to invent a total.
* **Totals counted once.** Steps and active minutes are often recorded by both the phone and the watch for the same
  minutes. Only the app with the most samples of that metric is imported; the preview names it and says how many
  samples from other apps are skipped.
* Readings are stored with source **device** and `device_id = apple-health`. Values are converted to the catalogue's
  units and checked against its plausible ranges; future dates and dates before 1900 are rejected.

### File safety

| Risk | What happens |
|---|---|
| File too big | Refused with 413 as soon as the upload passes `DEVICE_IMPORT_MAX_MB` (default 250 MB). CSV files: `DEVICE_IMPORT_MAX_CSV_MB` (5 MB, as before). |
| Zip bomb | Every entry's declared size is checked against `DEVICE_IMPORT_MAX_UNCOMPRESSED_MB` (2048) and its compression ratio against `DEVICE_IMPORT_MAX_RATIO` (200) **before** reading. While reading, the bytes actually unpacked are counted, so a zip with a false header cannot get past the limit. |
| Unsafe paths ("zip slip") | Any entry with an absolute path, `..`, a drive letter, a backslash or a NUL byte → the whole file is refused. Nothing is ever unpacked to disk anyway. |
| XML entity attacks (billion laughs, XXE) | Any `<!ENTITY>` declaration → refused. External entities and external DTDs are never loaded (expat with parameter-entity parsing off). Apple's own inline DTD (elements and attributes only) is allowed. |
| Wrong file type | The extension must be .csv, .zip or .xml **and** the content must match (zip magic bytes, XML starts with `<`). |
| Encrypted zip, several export.xml files, not an Apple export | Refused with a clear message. |

The audit log records counts only (`device.import`: added / skipped / rejected, file type), never values.

## Linked devices (device keys)

* **Link a device** (`POST /api/v1/devices/linked`, name only) creates a key such as `hmd_…` (256 random bits).
  The key is shown **once**, as text and as a QR code (`healthmax://link?v=1&server=<this site>&key=<key>`). The QR
  code is drawn in the browser; the key is not sent anywhere else. **Only the SHA-256 hash is stored.**
* **The key can only add readings, only for its owner.** It is accepted by exactly one endpoint:

  ```http
  POST /api/v1/devices/ingest
  X-Device-Key: hmd_...
  Content-Type: application/json

  {"source": "device", "measurements": [{"metric_type": "heart_rate", "value": 72, "measured_at": "2026-12-20T03:00:00Z"}]}
  ```

  It reuses the batch endpoint logic (up to 1000 readings, units converted, plausibility checks, duplicates
  skipped so retries are safe, threshold and lab-report notifications). It is not a login: every other endpoint
  answers 401 to it. A `patient_id` or `device_id` in the body or query is ignored.
* **Rate limits:** 60 requests a minute per key, and 120 a minute per address. A too-fast device gets 429 with
  `Retry-After`.
* **List** (`GET /api/v1/devices/linked`): name, last sync time, number of readings it sent, and whether it is still
  linked. At most 10 linked devices at a time.
* **Unlink** (`POST /api/v1/devices/linked/{id}/unlink`) stops the key at once (the next request gets 401). The page
  then asks **separately** whether to delete the readings it sent (`DELETE /api/v1/devices/linked/{id}/readings`,
  allowed only after unlinking). Readings from a linked device carry `device_id = linked:<device id>`, so only that
  device's readings are deleted.
* Account export lists the devices (name, key prefix, dates) and never the key or its hash. Account deletion
  removes the devices, so their keys stop working.

### Device test script

`scripts/device/send_simulated_readings.py` sends **simulated** readings (heart rate, SpO₂, steps; fixed seed, made
up, labelled `simulated`) with a device key. Standard library only.

```powershell
$env:HEALTHMAX_DEVICE_KEY = "hmd_..."   # from My Devices -> Link a device
python scripts/device/send_simulated_readings.py --server http://localhost:3000 --hours 24
```

Plain `http://` is refused except for localhost. The key is never printed.

## Tests

| File | What it proves |
|---|---|
| `backend/app/tests/test_device_import.py` | preview saves nothing; counts and unit conversions; same file twice (zip, then xml) adds nothing; zip slip paths; zip bomb; unpacked-size limit; four XML entity attacks; eight bad files; 413 for a huge upload and the temporary file is deleted; future dates / unknown units / bad numbers rejected; CSV still works; caregiver and admin get 403; readings never go to another patient |
| `backend/app/tests/test_device_links.py` | key shown once and only the hash stored; key adds readings, safe retry; key cannot read, edit or delete anything (401 on other endpoints); key cannot write to another patient; unlinked key stops at once and readings are deleted only when asked; patient B cannot see, use or unlink A's device; caregiver/admin get 403; bad keys; per-device rate limit; account export/deletion; device limit; the test script's simulated readings |
| `frontend/tests/unit/devices.test.tsx` | preview then import with added/skipped/rejected; refused file message; key shown once as text + QR; unlink, then a separate question before deleting readings |

## Limits

* On the live site the upload passes through the hosting proxy, which may have its own request-size limit. Very
  large exports may need to be uploaded as the `export.xml` alone or imported locally.
* A very large export (hundreds of MB) can take minutes to import in one request.
