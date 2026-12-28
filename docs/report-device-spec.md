# Lab report vs device comparison — feature spec

Saved verbatim from the owner's request on 2026-12-28. Re-read before each phase.

Add a "lab report vs device comparison" feature to my HealthMax project, in phases.

First, save this whole prompt as docs/report-device-spec.md and re-read it before each
phase. Then read the existing code and CONTRIBUTING.md, show me a short plan for Phase 1
only, and WAIT for my OK. After each phase: stop, show me how to test it, tell me which
tests really passed or failed, and wait for my OK again.

==================================================
RULES FOR ALL PHASES
==================================================
LIVE PROJECT
- My live link and GitHub link are on my resume. They must keep working as they are.
- Start from the latest origin/phase9-integration (README says the hosted build uses
  it). If I have uncommitted changes, stop and ask me.
- Work on a new LOCAL branch: feat/report-device-comparison. Commit locally only.
- Do not push, merge, open a PR, deploy, or rename the repo or any branch.
- Do not change Vercel or Render settings, domains, live environment variables, the
  live database or the README links.
- Use only my laptop and a local database. Do not remove or break existing features.

PRIVACY
- A patient sees only their own readings, reports, PDFs, extracted values, comparisons,
  notifications, devices, search results and AI answers. Others see them only if the
  patient gave access through the existing flow.
- Enforce this in the backend on every new endpoint with services/access_control.py.
  Do not change the rules in can_access_patient or accessible_patient_ids.
- The admin role must NOT see health data.
- Match data only by the same patient_id, never by name, email or date of birth.
- Never put health values, tokens or passwords in logs or audit details.
- Never commit secrets. Never send patient data to other websites.

HEALTH SAFETY
- Do not diagnose, say a value is safe, or suggest medicine changes.
- Never invent values, times, reference ranges, sources or test results.
- Use fictional data only. Always label simulated data as simulated.

CODE
- Reuse the existing metric catalog, unit conversion, notifications, consent rules and
  UI components.
- Use Alembic migrations with a working downgrade. Handle report deletion, reindexing,
  and account export and deletion.
- Add tests in every phase. Run the existing tests, lint and type checks too.

==================================================
PHASE 1: BLOOD GLUCOSE COMPARISON
==================================================
1. When a private medical_report document finishes processing, find the blood glucose
   value, unit, and sample collection date and time.
   - Use the sample collection time, not the print or upload time.
   - Read 28/12/2026 as DD/MM/YYYY in the patient's time zone.
   - Leave unclear or missing values blank. Do not guess.
   - Do not treat HbA1c or urine glucose as blood glucose.
   - Follow the existing consent rules. It must work without an LLM.
2. Show the values beside the report page. The user must confirm or correct them before
   anything is compared.
3. Find the closest blood_glucose reading for the same patient within 30 minutes.
   - For normal reports, use only source = device.
   - For reports marked as demo, use only source = simulated and show "Demo data".
   - Never use manual or model_estimate readings. Never mix demo and real data.
   - If nothing matches, say "No device reading found near this time".
   - Also check when the reading arrives after the report is confirmed.
4. Convert both to mg/dL.
   difference = device - report
   percent = abs(device - report) / report * 100
5. The lab report is the primary value. Show it first as "Lab report (primary)". Never
   overwrite or delete the device reading.
6. Always show the comparison. Send an in-app notification only when the difference is
   15% or more. Avoid duplicates. Keep 15% and 30 minutes in config and call them
   display settings, not medical limits.
   Example: "Lab report: 110 mg/dL. Device: 132 mg/dL. Difference: 22 mg/dL (20%). The
   lab report is used as the primary value. Ask your doctor if you are unsure."
7. Create one fictional report PDF and matching simulated readings so I can try it.

Tests: 110 vs 132 gives 20% and one notification; below 15% gives none; mmol/L converts
correctly; readings outside 30 minutes, manual readings and wrong-source readings are
ignored; nothing is compared before confirmation; a missing time is not guessed; a late
device reading works; another patient's data is never used.

==================================================
PHASE 2: OTHER VALUES
==================================================
1. Also compare these when both sides have them, and notify at these differences:
   heart rate 10 bpm; blood pressure 10 mmHg; SpO2 3 percentage points; temperature
   0.5 °C; respiratory rate 4 breaths/min; weight 2%.
   - Match within 30 minutes. For weight, match the same day.
   - Use the time the value was measured. Keep all settings in config.
   - Show the difference and percent. Show temperature only in °C and SpO2 only in
     percentage points.
   - Do not compare steps, active minutes or sleep.
2. Send one notification per report, listing all differences.
3. Also show common lab-only tests such as haemoglobin, cholesterol, triglycerides,
   creatinine, HbA1c and TSH as "Lab report only - no device reading to compare". The
   user must confirm these values too.
4. Show the reference range printed on the report. If there is none, say "Range not
   given in this report". Never fill it in from anywhere else.
5. Add a short description of each test in your own words from its MedlinePlus page
   (medlineplus.gov/lab-tests). Open the page first, and save the link and date checked.
   If you cannot open it, leave the description out and tell me.

Tests: every metric and setting; lab-only values; a missing range; several differences
in one notification.

==================================================
PHASE 3: DEMO PATIENTS AND HOST
==================================================
1. Download Synthea synthetic patient data from its official site or GitHub. Check the
   licence first.
2. Create 20 fictional patients, each with a separate local account and their own
   reports, lab values and readings. Every record belongs to exactly one patient.
3. Build report PDFs from their Synthea values. Mark every page "FICTIONAL DEMO DATA".
   Use no real hospital, doctor or logo, and no made-up diagnosis or doctor's advice.
4. Create the device readings with a fixed random seed: some close, some above the
   alert setting, some outside the time window, some missing. Store them as simulated.
5. Write one repeatable seed command. It must refuse to run on a non-local database and
   must not create duplicates. Use example.com emails. Read passwords from a git-ignored
   local variable.
6. Create one "Demo Host" with the existing caregiver role, linked only to these 20
   patients. The host can view and switch between them, but cannot edit. Never link
   new users to the host automatically.
7. Write docs/demo-data-sources.md with each source, link, licence, version, date and
   which values our script created.

Tests: patient A gets nothing using patient B's IDs on every new endpoint, including
PDFs and page images; same-name patients never mix; the host cannot edit or see other
users; admin sees no health data; removing the host's access works immediately; seeding
twice creates no duplicates.

==================================================
PHASE 4: MY DEVICES - FILE UPLOAD
==================================================
1. Add a simple, phone-friendly "My Devices" page. Only a logged-in patient can upload
   device data or link a device, and only to their own account. Take the patient from
   the login, never from the file. Keep existing features for professionals.
2. Keep the CSV upload. Add Apple Health export (.zip or .xml).
3. Import only metrics HealthMax already supports. Preview before saving. Afterwards,
   show how many were added, skipped or rejected.
4. Stream large files. Block zip bombs, unsafe paths and XML entity attacks. Delete the
   uploaded file after import.

Tests: uploading the same file twice creates no duplicates; bad, huge and unsafe files
are rejected; a caregiver, host or admin cannot upload device data here for a patient.

==================================================
PHASE 5: MY DEVICES - LINK A DEVICE OR APP
==================================================
1. "Link a device" creates a private key for one device. Show it once, as text and as a
   QR code, and store only its hash.
2. The key can only add readings for its owner. It cannot read, edit or delete data.
   Reuse the existing batch endpoint logic, with rate limits.
3. Show each device's name, last sync time and an "Unlink" button. Unlinking stops the
   key immediately. Ask separately about deleting old readings.
4. Give me a test script that acts as a device and sends simulated data.

Tests: a key cannot read data or write to another patient; an unlinked key stops
working; patient A cannot see, use or unlink patient B's device.

==================================================
PHASE 6: CONNECT FITBIT / GOOGLE (OPTIONAL)
==================================================
Do not start this unless I ask for it. If I skip it, go to Phase 7.
1. Use the Google Health API with Google OAuth 2.0, not the old Fitbit Web API or
   Google Fit API.
2. Read the current official docs first. Tell me the supported metrics, what I must set
   up in Google Cloud, and the review rules. Do not guess.
3. Ask for read-only access to only the data we need. Encrypt the tokens.
4. Add Connect, Sync now and Disconnect. Disconnect must revoke the token.
5. Keep it off by default and test only with my own account. Do not show a fake button.

==================================================
PHASE 7: ANDROID APP (APK)
==================================================
Do not start this until Phase 5 works and I ask for it.
Build a small Android app called "HealthMax Sync". It only sends data to HealthMax.
1. Put it in a new android/ folder on the same local branch. Use Kotlin and the official
   Health Connect library. Read the current official docs first. Do not guess.
2. Setup: the user logs in to the HealthMax website, creates a device key in "My
   Devices", then scans the QR code or pastes the key into the app. The app never asks
   for the HealthMax password.
3. Store the key encrypted with Android Keystore. Never log keys or health values.
4. Ask read-only Health Connect permission for only the data types HealthMax supports.
   Let the user choose which types to share. The app must still work if some are refused.
5. Show a preview, then send only when the user taps "Sync now". No background sync.
6. Send data through the Phase 5 device endpoint, in batches, with safe retries and no
   duplicates. Convert units and time zones correctly. The server decides the patient
   from the key.
7. Show the last sync time and how many readings were added, skipped or rejected. Add
   "Disconnect", which removes the key from the phone and tells the user to unlink it on
   the website too.
8. Show clear messages for: Health Connect missing, permission refused, no data found,
   no internet, and key unlinked.
9. Use HTTPS only. Only the debug build may use localhost, with "adb reverse" over USB,
   so the phone can reach my laptop. Do not connect it to the live backend.
10. For testing, add a debug-only button that creates fictional readings. Send these as
    simulated, never as real device data. It must not exist in the release build.
11. Build a debug APK and give me simple install steps. Do not publish it, upload it to
    GitHub or commit any signing key.
12. Do not build an iPhone app. In docs, explain that an APK does not work on iPhone, so
    iPhone users should use the Apple Health file upload from Phase 4.

Tests: refused permission, empty data, repeated sync, lost internet, unlinked key, wrong
key, unit conversion, and data never reaching another patient's account.

==================================================
AT THE END OF EACH PHASE
==================================================
Tell me which files changed, how to run it, what works, what failed and what you could
not check. Explain it in simple English so I can explain it in an interview.

==================================================
OWNER NOTE ADDED WITH THE SPEC (2026-12-28)
==================================================
The owner uses Ollama locally and asked to keep LLM use to a minimum. They also asked to
push to GitHub once it works so the live site and GitHub show the update, without
changing the live link. This conflicts with the "do not push / deploy" rule above; the
push is held until the owner confirms it explicitly after a phase passes.
