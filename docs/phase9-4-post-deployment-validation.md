# Phase 9.4 — Post-deployment validation (Stage 10)

Date: 2026-11-23. Status: **NOT TESTED on staging.** There is no staging deployment (see
docs/phase9-4-staging-deployment-report.md). The table records which local evidence exists for each item, so the
staging run can repeat the same probes. **Local results are not external verification.**

| Area | Item | Staging | Latest local evidence (synthetic data) |
|---|---|---|---|
| Authentication | Patient, caregiver, professional, administrator | NOT TESTED | Authorization probe 78/78; Instant Navigation probe on 4 roles × 21 pages (2026-11-23) |
| Authorization | Ownership; cross-patient denial | NOT TESTED | 24 cross-tenant checks denied |
| Authorization | Consent grant and revocation | NOT TESTED | Care-team grant gives read access; revocation denies on the next request |
| Authorization | Session expiry and revocation | NOT TESTED | Logout, remote revoke and deactivation take effect immediately |
| Authorization | Unauthorized list access | NOT TESTED | Caller-scoped lists empty with records present (backend test) |
| Privacy | No patient data in server HTML | NOT TESTED | 79/79 (22 pages identical with and without a session) |
| Privacy | No sensitive values in logs | NOT TESTED | 9 containers, about 11,500 lines, 0 findings (this phase) |
| Privacy | No health values in monitoring labels | NOT TESTED | Route templates and status codes only (backend test) |
| Privacy | No secrets in browser bundles | NOT TESTED | 0 of 11 secrets in the frontend image (this phase) |
| Privacy | Document access | NOT TESTED | Document ids of other users denied (backend authorization suite) |
| AI and ML | RAG citations, refusals | NOT TESTED | E2E `documents.spec` (cited answers, honest refusals) |
| AI and ML | Agent permissions and approval workflow | NOT TESTED | E2E `agents.spec`; backend agent safety and bypass suites |
| AI and ML | Model-unavailable fallback | NOT TESTED | Backend tests (quote-only answers); `HealthMaxLLMUnavailable` alert |
| AI and ML | ML inference safeguards; no unsupported clinical claims | NOT TESTED | Backend ML and safety suites; checksum-verified models |
| Operations | Restart recovery; database, Redis, store and AI outages | NOT TESTED | Phase 9 reliability suite and recovery drill (local) |
| Operations | Alert firing and resolution | NOT TESTED | promtool 18 rules and tests; e-mail BLOCKED |
| Operations | Backup and restore readiness | NOT TESTED | Encrypted drill passed (local) |

All rows become PASS or FAIL only when run against the deployed staging URL with synthetic accounts.
