# Phase 9 — Production readiness report

Date: 2026-11-18. Scope: Phase 9 (production engineering, deployment, observability, reliability).

## Verdict

**HealthMax is not production-ready for real patient data.** Phase 9 built and verified much of the operational
foundation:
* a least-privilege database;
* backups with tested restores;
* TLS at the edge;
* metrics, alerts and runbooks;
* hardened containers;
* gated deployment workflows.

Several blockers remain, and some of them are outside engineering (clinical validation and review of the
evaluation labels). Passing CI, which **has not yet run on GitHub**, would not change this verdict.

### Blockers before real data

1. Encryption at rest for the database, object-store and host volumes (P7-13). Backup **archives** are now age-encrypted (verified with test keys), but the operator must still generate the real keys offline, configure the recipients and provide the **off-host destination** (bucket, separate account, credentials). Until then no off-host copy exists.
   (P7-13, backup gaps).
2. **E10**: the Internet-facing proxy still carries one HIGH (`go-jose` CVE-2026-116587) with **no upstream fix**. The fixable one was removed by a patched build. Re-scan before going public and accept or mitigate the remaining one explicitly.
3. Run CI on GitHub at least once. A repository administrator must configure the GitHub environments, secrets, hosts and required production reviewers exactly as in docs/phase9-github-environments.md. The deploy workflows' preflight refuses to run without them. Then rehearse staging with a real ACME certificate. **No deployment has been attempted.**
   the host. **Rehearse the deploy workflows on a real staging host** with a real ACME certificate.
4. Schedule `backup.py --encrypt` plus `offsite.py --latest`, and connect e-mail alerts to the operator's SMTP server and recipients. Both are implemented and tested locally; the real values are needed.
5. Clinical and ML blockers carried over unchanged:
   * AI safety clinical review;
   * fall and anomaly model validity (UP-Fall, consented real data);
   * the draft evaluation labels (30 RAG and 92 agent cases), which need independent review.
6. Product gaps carried over: password reset and e-mail verification (P7-10), and the professional verification
   workflow (P7-03).
7. An independent penetration test. **None has been performed.** docs/phase9-security-review.md is an internal
   review.

## Requirement status

Legend:
* **Verified**: implemented and shown to work by an executed test or measurement in this phase.
* **Implemented, unverified**: code or config exists but was not executed end to end.
* **Partial**: some of the requirement is done.
* **Not implemented**.
* **Blocked**: needs a decision, access or resources outside this work.

| # | Requirement | Status | Evidence / gap |
|---|---|---|---|
| 1 | Infrastructure audit | Verified | docs/phase9-infrastructure-audit.md (A-01 to A-19) |
| 2 | Production architecture, diagrams, proxy/TLS, monitoring; Compose kept, no Kubernetes | Verified (local staging rehearsal) | docs/phase9-production-architecture.md; `docker-compose.prod.yml`; `infrastructure/proxy/Caddyfile` validated in both TLS modes; 14/14 external checks. **A real ACME certificate has not been issued** (no public host). |
| 3a | Environment separation (dev/test/staging/prod) | Verified | `.env.example`, `infrastructure/env/{staging,production}.env.example`; staging validation exercised for real (the migrate job was refused without `REDIS_URL` until fixed) |
| 3b | Validate required variables, fail safely | Verified | Validator unit tests; a superuser login is refused in a real process (exit 3) |
| 3c | No secrets in the frontend | Verified | Built client assets contain no server setting names; CI step added |
| 3d | Never log secrets | Verified (unit level) | Key and URL-credential redaction test; Caddy log filter; backup/restore output redaction; secret scan of backup metadata found none of 8 values |
| 3e | `.env.example` placeholders only; rotation docs | Verified / documented | docs/phase9-deployment-guide.md §2 |
| 4a | Pooling, timeouts, health checks, graceful shutdown, readiness | Verified | Pool settings, connect and statement timeouts (role `statement_timeout` 1 min); readiness with a 3 s concurrent deadline (measured 3.0 s during a storage outage); graceful stop shows the drain sequence and `app.shutdown` |
| 4b | Least-privilege runtime role; separate migration permissions | Verified | Scratch DB, dev DB (34 tables re-owned, e2e 18/18), staging, CI step (not yet run on GitHub) |
| 4c | No destructive migrations | Verified | No migrations added in Phase 9; the roles job only changes owners and grants |
| 5a | Backup and restore scripts, explicit confirmation, isolated restore, integrity and row counts | Verified | Two drills passed; four negative safety tests |
| 5b | RTO/RPO | Targets documented; restore step measured (26.2 s at about 10 MB) | Full host rebuild and cut-over not timed |
| 5c | Backup encryption, off-host copy, schedule | Implemented, verified locally; **not configured** | age encryption with two recipients (encrypted drill passed: recovery key decrypts, wrong key and tampering rejected). Off-host upload with versioning, object lock and retention checks plus re-download verification (refusals and a locked test bucket verified with a synthetic archive). Blocked on: real keys, destination, credentials, schedule. |
| 6a | Actions pinned to SHAs, least-privilege permissions | Implemented, unverified on GitHub | actionlint clean locally; CI has never run on GitHub |
| 6b | SBOM, secret scan, dependency and container scans, migration validation | Implemented, partly verified locally | Trivy scans and promtool, amtool, caddy and compose checks run locally; SBOM and Gitleaks steps not executed in Phase 9 |
| 6c | Separate staging and production deploy workflows, production approval, no auto deploy | Implemented, unverified | `deploy-*.yml` are `workflow_dispatch` only; staging-first, typed confirmation and environment reviewers. **Never executed** (Blocked: GitHub environments, secrets and hosts need repository-admin action and approval) |
| 7 | Container hardening: non-root, read-only, cap drop, limits, healthchecks, pinned images, signal handling | Verified, with documented exceptions | `docker inspect` matrix; three drills on fresh volumes. All services run non-root (the object store since 2026-11-18, after a volume `chown`). Exceptions: proxy `NET_BIND_SERVICE`; node-exporter has no healthcheck. |
| 8a | Structured JSON logs with the required fields | Verified | timestamp, level, service, environment, request_id, route, status, duration_ms, error_category; trace_id when a span is active. Staging JSON output inspected. |
| 8b | No health values, document content or secrets in logs or metrics | Verified (tests and inspection) | Route templates only (unit test); no bodies or query strings |
| 8c | Metrics: requests, latency, errors, DB/Redis/storage, jobs, AI inference, model load, RAG, agent durations | Verified | Prometheus scraped the live API; values present |
| 8d | Ops dashboard separate from patient dashboards | Verified | Grafana 13.2.6 run locally: auth, provisioning, ingestion (18 panel queries with data), persistence across restart, hardened container (uid 472, read-only, no capabilities, 127.0.0.1 only), Trivy + SBOM; plugin downloads disabled (finding fixed) |
| 9a | Centralized errors, retries, timeouts, circuit breakers, graceful AI degradation | Verified | Existing handlers and retries; new RAG LLM circuit breaker (test); quote-only fallback (test) |
| 9b | Alert rules for every listed condition, documented and tested, no patient info | Verified | 15 rules; promtool unit tests incl. negative and mutation checks; live end-to-end storage alert in Alertmanager; runbooks in docs/phase9-observability.md |
| 9c | Alert delivery to people | Implemented, verified locally; **not configured** | E-mail receiver: firing and resolved e-mails delivered to a local SMTP capture; content rules passed; injection refused. Needs the operator's SMTP host, sender, recipients and credentials. Chat and pager optional. |
| 10 | AI/ML reliability: checksums, load failures, timeouts, GPU/CPU, health, versions; safety unchanged | Verified | Tamper test (visible rules fallback + metric); model version metric; safety, approval and consent suites pass unchanged |
| 11 | Performance testing with measured results | Verified | docs/phase9-performance-report.md: 10/25/50 users, 0 failures, no regression vs Phase 7 |
| 12 | Security reassessment keeping E1–E9 | Verified | docs/phase9-security-review.md; register updated; E10–E13 added |
| 13 | Deployment guide, readiness report | Done | This file; docs/phase9-deployment-guide.md |

### Audit findings

| Finding | Status |
|---|---|
| A-01 backups | Partial (procedure and drills done; encryption, off-host copy and schedule missing) |
| A-02 superuser | Verified fixed |
| A-03 TLS/proxy | Verified locally (internal CA); ACME on a real host pending |
| A-04 encryption at rest | Not implemented (blocker) |
| A-05 metrics/alerts | Verified (delivery channel blocked) |
| A-06 CI pins, SBOM, deploy separation | Implemented, unverified on GitHub |
| A-07 single process | Unchanged (documented scaling path) |
| A-08 runtime DDL | Verified fixed (`prepare-runtime` in the migrate job; runtime fallbacks are read-only) |
| A-09 pool config | Verified |
| A-10 readiness storage/LLM | Verified (LLM in metrics, intentionally not in readiness) |
| A-11 validator gaps | Verified |
| A-12 log fields | Verified |
| A-13 container capabilities | Verified (E12 resolved) |
| A-14 LLM circuit breaker | Verified |
| A-15 rotation docs / storage admin identity | Verified fixed | Rotation documented; app identity scoped to object operations in the HealthMax bucket; admin identity only in `storage-init`; migration and rollback documented |
| A-16 graceful shutdown | Verified |
| A-17 hash-pinned lockfiles | Not implemented (E8) |
| A-18 ML image root | Unchanged (E7) |
| A-19 readiness model error text | Unchanged (kept to preserve an existing test contract) |

### Follow-up evidence (2026-11-18 decisions)

| Decision | Result |
|---|---|
| 1. Grafana | Verified locally, 18/18 checks (see docs/phase9-observability.md, "Grafana verification") |
| 2. Backup encryption + off-host | Implemented and verified with test keys and a local test bucket. **No real backup has been uploaded**: no destination or credentials were provided. |
| 3. E-mail alerts | Implemented and verified with a local SMTP capture. Not connected to a real mail server. |
| 4. GitHub environments | Exact configuration documented (docs/phase9-github-environments.md); preflight added. Nothing configured; no deployment attempted. |
| 5. Object-store identity | Verified on isolated and live stores. Migration and rollback documented. |
| 6. E10 / E11 | Retained; weekly re-scan workflow added; nothing suppressed |
| Additional | Readiness fails if the object store accepts invalid credentials. A filer IAM signing key was added (defence in depth; exploitability not demonstrated). Grafana plugin downloads disabled. |

## Evidence: test and check results (final runs, 2026-11-18)

| Suite | Result |
|---|---|
| Backend, PostgreSQL | ruff, format and mypy clean; **298 passed** (272 before Phase 9 + 26 new), exit 0 |
| Backend, SQLite | **296 passed, 2 skipped** (PostgreSQL-only tests), exit 0 |
| Working-tree secret scan (Gitleaks) | 7 findings, all in the git-ignored local `.env` (real local secrets); none in trackable files |
| Frontend | eslint clean, `tsc` clean, Vitest **64/64**; production build in the Docker image succeeded |
| Playwright e2e (Docker stack: least-privilege role, hardened containers, monitoring running) | **18/18** |
| Alert rules | promtool check: 16 rules; promtool unit tests: pass (a mutated expectation fails as it should); e-mail delivery: local SMTP capture test passed |
| Alertmanager / Caddy / Compose (base, monitoring, production overlay) | valid |
| Workflows | actionlint 1.7.12: clean (ci, deploy-reusable with preflight, deploy-staging, deploy-production, security-rescan) |
| Backup/restore drill | passed five times, including an **encrypted** drill (age, ephemeral test keys) and the scoped storage identities, on fresh volumes |
| Staging rehearsal (production overlay) | 14/14 external checks; internal checks: metrics token, host header, no infrastructure secrets in the API, app role, non-root read-only container, graceful stop |
| Load test | 10/25/50 users: 0 failures; p95 1.2 / 2.8 / 5.6 s |
| Image scan (Trivy 0.69.3) | backend 1 CRITICAL / 133 HIGH, none fixable (E3); frontend 0; Redis 0; backup-tools 0; patched proxy 1 HIGH without a fix (E10); pgvector, SeaweedFS and the monitoring images with fixable upstream HIGHs (E4, E5, E11); Grafana 19 fixable HIGH (E13). SBOMs in `security-reports/phase9/`. |

Test-reliability notes:
* `test_ai_safety.py::test_fabricated_citations_and_numbers_in_document_answers_are_removed` failed once because
  the check `"140" not in out` matched the microseconds of a timestamp. The helper now masks ISO timestamps before
  the content checks; the checks themselves are unchanged.
* `test_notifications_stream.py::test_stream_delivers_only_authorised_events` failed once in a full run and passed
  in isolation and in every later full run. The probable cause is the same class of bug:
  * `"150" not in dump` was checked against JSON containing random UUIDs;
  * a UUID contains "150" about 0.5% of the time (measured over 200,000 UUIDs).

  The failure output was not captured, so this cause is likely but not confirmed.
* A shared helper `mask_ids_and_times` (in `conftest.py`) now masks UUIDs and timestamps before such checks. It is
  used in the stream, privacy (`"142"`) and AI-safety (`"140"`) tests. The identity checks still run on the
  unmasked output.

## Not done, on purpose

* Nothing was committed or pushed.
* No external cloud infrastructure was created or changed.
* No deployment to any public environment.
* No real patient data was used: all tests, drills and load runs used synthetic accounts.
* No evaluation label was marked as reviewed.
* No clinical, regulatory or independent-pentest claim is made.
