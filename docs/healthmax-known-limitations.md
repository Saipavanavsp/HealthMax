# HealthMax — Known limitations (2026-11-23)

## Product and clinical

* **Not a medical device, diagnostic tool, alarm or emergency system.** Notifications are in-app only; nothing
  contacts anyone automatically.
* **Fall-like event model: synthetic data only.** It has not been validated on real falls (UP-Fall download
  incomplete, 519/561). Every event needs human review.
* **Activity model:** trained on 30 adults aged 19–48, with a waist-worn phone. It collapses with other wear
  positions (WISDM macro-F1 0.102). Older adults, mobility aids and other gaits are unrepresented.
* **Anomaly detection and thresholds** are developer defaults, not clinically validated limits.
* **Evaluation labels** (30 RAG, 92 agent cases) are developer drafts, not independent review.
* **Body explorer:** brain, heart, lungs and legs only (parts without measurements were removed in Phase 9.4). The 3D
  models are educational illustrations, not a personal scan.

## Accounts and operations

* **No e-mail verification and no password reset** (P7-10).
* **Single backend process:** about 10 active users per process (P7-19); workflow recovery assumes one process
  (P7-23); no multi-replica design.
* **Real time:** an open stream can deliver event signals (ids only) for up to 30 s after a session ends. Data access
  ends immediately.
* **Patient-existence oracle:** patients get 403 for another patient's id and 404 for an unknown one. Ids are random
  UUIDs.
* **Per-client rate limits** depend on the proxy's `X-Forwarded-For` hop; to be confirmed on the first deployment.

## Infrastructure and supply chain

* No staging or production deployment yet.
* No encryption at rest for live data; only backups are encrypted.
* ~~CI has never run on GitHub~~ **Update 2026-11-24:** CI has run on GitHub for PR #1. Run 45361382801 on
  `a8b0d8f`: all 5 jobs green, with 2 end-to-end tests passing only on retry (see
  [pr1-ci-failure-analysis.md](pr1-ci-failure-analysis.md) §7). The keyless signing path is still unproven: the
  deploy workflows have never run.
* **Open vulnerability exceptions** (no upstream fix; see the register):
  * E10, the proxy's go-jose HIGH, which is Internet-facing;
  * E11, monitoring images;
  * E13, Grafana;
  * E14, cosign;
  * E3 and E4, the Debian and pgvector images.
* Lockfiles are pinned by version, not by hash (E8).
* **Evidence and test material:**
  * raw scanner evidence lives only in the working copy until an external archive is chosen;
  * nine plaintext **synthetic** development backups sit in `backups/` (git-ignored) and should be deleted before any
    real data;
  * the visual-regression baselines are Windows-specific and not run in CI.
