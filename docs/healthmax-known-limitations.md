# HealthMax - Known limitations (2026-11-26)

## Product and clinical

* **Not a medical device, diagnostic tool, alarm or emergency system.** Notifications are in-app only; nothing
  contacts anyone automatically.
* **Fall-like event model: synthetic data only.** It has not been validated on real falls (UP-Fall download
  incomplete, 519/561). Every event needs human review.
* **Activity model:** trained on 30 adults aged 19-48, with a waist-worn phone. It collapses with other wear
  positions (WISDM macro-F1 0.102). Older adults, mobility aids and other gaits are unrepresented.
* **Anomaly detection and thresholds** are developer defaults, not clinically validated limits.
* **Evaluation labels** (30 RAG, 92 agent cases) are developer drafts, not independent review. A blind-review
  protocol is prepared ([external-validation/rag-agent-blind-review.md](external-validation/rag-agent-blind-review.md)).
* **Body explorer:** brain, heart, lungs and legs only. The 3D models are educational illustrations, not a personal
  scan.

## Accounts and operations

* ~~No e-mail verification and no password reset~~ **Implemented 2026-11-25 (P7-10)**, tested in CI and over real SMTP with STARTTLS against a local sink
  (2026-11-26). Limits: no e-mail has been sent through a real provider (none configured); registration still answers 409 for an existing address (enumeration
  through sign-up, rate-limited); there is no e-mail-change flow. Local development keeps verification off.
* **Multi-replica:** work leases, takeover and shared limits are implemented (P7-23 mitigated in code), and were
  verified locally with two separate API processes on shared PostgreSQL and Redis (2026-11-26, 34/34), but not behind a
  load balancer, load-tested or deployed; capacity measured for one process is about 10
  active users (P7-19). Live-connection caps are per replica. See [multi-replica.md](multi-replica.md).
* **Rate limits** are now sliding-window (PR1-05 fixed). If Redis is down, each replica limits on its own.
* **Real time:** an open stream can deliver event signals (ids only) for up to 30 s after a session ends. Data access
  ends immediately.
* **Patient-existence oracle:** patients get 403 for another patient's id and 404 for an unknown one. Ids are random
  UUIDs.
* **Per-client rate limits** depend on the proxy's `X-Forwarded-For` hop; to be confirmed on the first deployment.

## Infrastructure and supply chain

* No staging or production deployment yet; the deploy workflows and the weekly re-scan have **never run** (they
  register only on `main`).
* No encryption at rest for live data; only backups are encrypted. The preflight now blocks until evidence exists.
* **CI:** all 5 jobs green on `6c48772` (run 45587503573). Later commits need their own green runs.
* `main` has no enforceable branch protection on the current GitHub plan (PR1-04).
* **Open vulnerability exceptions** (no upstream fix; see the register and the 2026-11-25 re-scan):
  * E10, the proxy's go-jose HIGH (Internet-facing; decision record prepared, owner decision pending; a build without
    the affected module is not feasible - record §9);
  * E11, monitoring images; E13, Grafana; E3 and E4, the Debian and pgvector images.
  * E14 (cosign) was fixed by re-pinning to v3.1.5.
* Backend lockfiles are hash-pinned (E8); the offline ML training lock is not.
* **Evidence and test material:**
  * raw scanner evidence lives only in the working copy until an external archive is chosen;
  * nine plaintext **synthetic** development backups sit in `backups/` (git-ignored) and should be deleted before any
    real data;
  * the visual-regression baselines are Windows-specific and not run in CI.
