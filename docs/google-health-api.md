# Google Health API (Phase 6): research, not built

Phase 6 was optional: "Connect / Sync / Disconnect with Google, read-only, off by default, no fake button, test
only with the owner's account". **It is not built.** This page records what Google's official documentation says,
and why it was left out instead of shipping a button that cannot work.

Pages read on 2026-12-28 (all HTTP 200):
<https://developers.google.com/health>, <https://developers.google.com/health/get-started>,
<https://developers.google.com/health/about>, <https://developers.google.com/health/data-types>,
<https://developers.google.com/health/migration>, <https://developers.google.com/fit>,
<https://developers.google.com/fit/overview>.

## What the docs say

* **Status.** Stable channel `v4` (`https://health.googleapis.com/v4`, "production-ready") and public beta `v4beta`
  (may change without notice; not for production).
* **Accounts.** Personal Google accounts only; Google Workspace accounts are not supported. The user must first link
  a Google Health profile in the Google Health mobile app, otherwise calls fail with `ACCOUNT_NOT_LINKED`.
* **Scopes.** Read-only scopes exist (for example `…health_metrics_and_measurements.readonly`,
  `…activity_and_fitness.readonly`, `…sleep.readonly`). **"All Google Health API scopes are categorized as
  Restricted, necessitating a privacy and security review for access."**
* **Data types that match HealthMax metrics:** `heart-rate`, `oxygen-saturation`, `respiratory-rate-sleep-summary` /
  `daily-respiratory-rate`, `core-body-temperature`, `blood-glucose`, `weight`, `steps`, `active-minutes`, `sleep`.
  **Blood pressure was not in the data-types table.**
* **Google Fit:** new developers could not sign up from 1 May 2024, and Google says it will consolidate around the
  Google Health app during 2027. The old Fitbit Web API was turned off on 2 November 2026.

## Why it was not built

1. **Review needed.** Restricted scopes need Google's privacy and security review before real users can connect.
   That is an application from the project owner's own Google Cloud account, not something code can do.
2. **Owner's account needed.** Even testing needs an OAuth client in the owner's Google Cloud project, the owner's
   personal Google account added as a test user, and a Google Health profile linked on the owner's phone. None of
   these were available in this session, and the brief said to test only with the owner's account.
3. **Not fully checked.** I did not read the exact endpoint paths, paging, full scope URIs or the revoke endpoint
   for this API on Google's pages, and the brief says not to invent them.
4. **No fake button.** Leaving it out is better than a "Connect Google" button that cannot connect.

## Covered today without it

* **Android:** the HealthMax Sync app reads Health Connect on the phone ([android-sync.md](android-sync.md)). Health
  Connect is also where Google's own apps write data on Android.
* **iPhone:** upload the Apple Health export on My Devices ([my-devices.md](my-devices.md)).

## If it is built later

Off by default (`GOOGLE_HEALTH_ENABLED=false`). Read-only scopes only. Tokens encrypted at rest. Connect, Sync and
Disconnect, where Disconnect also revokes the token at Google. Readings go through the same duplicate-safe batch
writer as linked devices, with source `device`. Check the setup, endpoints and scopes pages first.
