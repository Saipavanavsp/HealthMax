# Phase 7 final security, validation and readiness report

Date: 2026-11-15. Scope: HealthMax AI after Phases 1–6 and Phase 7 Stages 1–10, local Docker Compose stack on one
Windows 11 workstation, synthetic accounts and data only. Prepared from the saved evidence listed in section 2;
where evidence is missing it says so.

> This is an **internal** review: code review, automated tests, live probes against the local stack, and dependency,
> container and secret scanners. It is **not** an independent penetration test, a clinical validation or a
> regulatory (HIPAA, GDPR or other) assessment. None of those has been performed.

## 1. Executive summary

**Status in three parts:**

| Dimension | Status |
| --- | --- |
| Local demonstration readiness | **Ready** for local demonstration with simulated or synthetic data on a single machine |
| Technical validation | **Internally validated**: full automated regression passes on the final code; 30 Phase 7 findings recorded (19 fixed, 1 mitigated, 4 accepted, 2 documented limits, 4 open); 9 supply-chain exceptions documented. No independent validation of any kind |
| Production readiness | **Not ready.** Not for real patients or real health data. Blockers in [production-readiness-checklist.md](production-readiness-checklist.md) |

What Phase 7 achieved:

- **Security fixes with before/after evidence**: rate-limit bypass and audit-IP forgery via `X-Forwarded-For`
  (P7-01), administrator access to patient health data (P7-02), missing Content-Security-Policy (P7-04),
  unauthenticated Redis (P7-05), document text in debug logs (P7-12), invented citations in AI overviews (P7-14),
  a denial of service by open live streams (P7-18, High), and supply-chain and container hardening (P7-24 to P7-28).
- **Reliability fixes from failure testing**: checkpoint store after a database restart (P7-20), retryable `503`s
  for database and storage outages (P7-21, P7-22), automatic resume of interrupted workflows without duplicates
  (P7-23), orphaned uploads (P7-30).
- **Final regression (saved evidence run, identical to Stage 10)**: backend 272 passed on PostgreSQL and 270 passed
  + 2 skipped on SQLite; ML 34 passed; frontend 54 passed; Playwright 8 passed; migrations clean; recovery drill 9/9;
  AI red-team 8/8; live probe 10 pass + 1 expected development finding.

What remains (blockers for any real-data use): independent penetration test; clinical safety review; privacy and
regulatory assessment; backup/restore; production infrastructure (TLS, encryption at rest, least-privilege DB role,
secrets management); CI never executed (no commits, no remote); e-mail verification and password reset; urgent-event
escalation; UP-Fall real-world validation; human review of the 30 RAG and 92 agent evaluation cases; multi-replica
recovery design.

## 2. Evidence inventory

| Stage | Evidence (saved files) | Gaps |
| --- | --- | --- |
| 7: security, privacy, AI safety, ML, load | `backend/app/security/results/`: `probe-before.json`, `probe-after.json` (live probe before/after fixes), `ai-redteam.json` (8 scenarios with `qwen3:8b`), `load-u{5,10,25,50}_*.csv`, `*-resources.csv`, `*-throttled.json`, `load-summary.md`, `sse-soak.json`, `latency.json`, `anomaly-stability-2001/`; tests `test_security_authz.py`, `test_privacy.py`, `test_ai_safety.py`, `test_agent_bypass.py`, `test_ml_validation.py`, `test_stream_capacity.py` | Stage 1–6 audit results (authorization matrix, privacy scan, ML validation) exist as tests and documentation, not as saved run logs; they are re-executed in every backend run (section 4) |
| 8: failure and recovery | `results/recovery.json` (9 scenarios), `test_recovery.py` | No saved log of the Stage 8 test runs; the drill JSON is the record |
| 9: dependencies, containers, secrets | `security-reports/stage9/`: pip-audit (before/after), `npm-audit.json`, Trivy (before/after for 5 images, ML and dev images, config, image-layer secrets, SBOM scans), Gitleaks (working tree, index), Bandit (before/after), freezes, scanner digests, 11 CycloneDX SBOMs | Stage 9 SBOMs of the backend and frontend images predate later code fixes; fresh image SBOMs in `stage11/sbom/` |
| 10: full regression | `security-reports/stage10/`: test IDs (271 at the time), pip-audit, `npm-audit.json`, Trivy (7 images + config), Gitleaks, Bandit, freezes; `results/stage10-recovery.json`, `stage10-probe.json`, `stage10-ai-redteam.json`, `stage10-rerank.json`, `stage10-latency.json`, `stage10-upload-recheck.json` | **Test-suite console output (pytest, Vitest, Playwright, ML tests, migrations) was not saved in Stage 10**, nor were the container probe, connectivity and embedding checks; all re-run and saved in Stage 11 |
| 11: evidence run | `security-reports/stage11/`: JUnit XML for backend (PostgreSQL, SQLite), ML, frontend, Playwright; static-check, build and migration logs; model regression check (CPU, GPU); Trivy and SBOMs of the final backend and frontend images; container probe; connectivity and embeddings; open-findings re-check; Gitleaks; git and Docker state; clean-up record | n/a |
| Models and evaluations | `ml/models/artifacts/{har,fall,anomaly}/*/metadata.json` (and anomaly `evaluation.json`, `report.md`); [MODEL_CARD.md](MODEL_CARD.md); `backend/app/ml/rag_eval/results/latest.{json,md}` (2026-11-13); `backend/app/ml/agent_eval/results/ollama-qwen3-8b/latest.{json,md}` (2026-11-14) | Evaluations were not re-run in Phase 7 (unchanged models and labels); all labels are draft |
| CI | `.github/workflows/ci.yml` (validated as YAML; gates dry-run locally) | **No CI run exists**: the repository has no commits and no remote |

Stage numbering: Stages 1–6 of Phase 7 are the threat model, authentication/authorization, privacy, AI/RAG safety,
agent security and ML validation audits; Stage 7 is load testing (see [threat-model.md](threat-model.md),
[privacy.md](privacy.md), [ai-safety.md](ai-safety.md), [performance-testing.md](performance-testing.md)).

## 3. Master findings register (P7-01 to P7-30)

"Original status" is what was observed before remediation; "Current status" is backed by the evidence column. Fixed
findings are verified by an automated test, a saved live result, or both. Detailed narratives:
[penetration-testing.md](penetration-testing.md). Open and accepted items are tracked with owners in
[residual-risk-register.md](residual-risk-register.md).

| ID | Sev. | Component | Finding | Original status | Remediation | Verification evidence | Current status | Remaining risk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P7-01 | Medium | Rate limiter, uvicorn proxy settings, audit log | Login rate limit bypassed and audit-log IPs forged with a client-supplied `X-Forwarded-For` | Confirmed live (`probe-before.json`: 12 failures, no 429) | uvicorn no longer trusts forwarded headers; `TRUST_PROXY_HEADERS=false` by default; right-most hop with `TRUSTED_PROXY_HOPS` | `probe-after.json`, `stage10-probe.json` (429 direct and via proxy); `test_forwarded_for_header_is_not_trusted_by_default`, `test_trusted_proxy_uses_the_hop_it_appended` | **Fixed** | Behind the local Next.js proxy all browsers share one rate-limit bucket; a real reverse proxy is needed per client |
| P7-02 | Medium | `services/access_control.py` | Administrators could read any patient's health data | Confirmed by the OpenAPI-driven authorization matrix | Administrators get no patient-data access | `test_every_patient_scoped_endpoint_enforces_access` (every backend run) | **Fixed** | None identified |
| P7-03 | Medium | Professional verification, access control | Unverified (self-registered) professionals got write access when a patient granted access | Confirmed by test | `REQUIRE_VERIFIED_PROFESSIONALS` limits them to read access; startup refuses staging/production without it | `test_unverified_professionals_do_not_get_write_access_when_required`, `test_production_configuration_guard`; `stage11/open-findings-recheck.txt` (off locally) | **Mitigated** | Off in local development by design; no licence-registry check exists |
| P7-04 | Medium | Frontend headers (`next.config.ts`) | No Content-Security-Policy | Confirmed live (`probe-before.json`) | CSP and COOP headers | `probe-after.json`, `stage10-probe.json`; Playwright phone test fails on any CSP violation (8 pages, none) | **Fixed** | `script-src 'unsafe-inline'` required by Next.js; nonce-based CSP not implemented |
| P7-05 | Low | Redis | Redis accepted unauthenticated commands | Confirmed live (`PING` → `PONG`) | `--requirepass` from `REDIS_PASSWORD` | `probe-after.json`, `stage10-probe.json` (`NOAUTH`) | **Fixed** | No TLS to Redis; port bound to 127.0.0.1 |
| P7-06 | Low | FastAPI docs | API docs and OpenAPI served in every environment | Confirmed live | Disabled when `ENVIRONMENT=production` | `test_production_configuration_guard`; `stage11/open-findings-recheck.txt` (200 in development, by design) | **Fixed for production** | Exposed in development (localhost only) |
| P7-07 | Low | PostgreSQL role | Application connects as a superuser that owns the schema | Confirmed (`rolsuper = t`) | None yet | `stage11/open-findings-recheck.txt` (`rolsuper=true`) | **Open** | A SQL-injection or credential leak would have full database control; needs migration and least-privilege runtime roles |
| P7-08 | Info | Account lockout | Anyone knowing an e-mail can lock the account (5 failures, 15 min) | By design | Rate limits slow it | `test_account_locks_after_repeated_failures` | **Accepted** | Targeted lockout nuisance |
| P7-09 | Info | Rate limiter | Fails open when Redis is unreachable (logged) | By design | Availability over strictness, documented | Recovery drill Redis restart (`stage10-recovery.json`: login 200 during restart) | **Accepted** | No rate limiting while Redis is down |
| P7-10 | Info | Accounts | No password reset or e-mail verification | Feature gap | None | n/a | **Open (feature gap)** | Users who forget passwords need an administrator; unverified addresses |
| P7-11 | Info | Transport | HTTP on localhost, database TLS off, no HSTS | Expected for localhost | Production validator requires `COOKIE_SECURE`; TLS planned at the proxy | `test_production_configuration_guard` | **Accepted for local use** | Any non-local deployment needs TLS everywhere |
| P7-12 | Low | Logging (`core/logging.py`) | `pdfminer` logged raw document text at DEBUG | Confirmed by `test_privacy.py` at DEBUG | 23 third-party loggers pinned to WARNING | `test_app_logs_audit_and_traces_carry_no_secrets_or_content` (every run) | **Fixed** | New third-party libraries must be reviewed for verbose logging |
| P7-13 | Low | Storage (volumes, PostgreSQL, SeaweedFS) | No encryption at rest locally | Confirmed | None locally | `stage11/open-findings-recheck.txt` (`S3_SERVER_SIDE_ENCRYPTION` unset) | **Open** | Required before any real data |
| P7-14 | Medium | Safety agent | AI overview could release invented citations and appeals to authority | Confirmed with a worst-case scripted LLM | Unsourced-citation and authority rule in the overview check; certainty patterns extended | `test_malicious_overview_is_cleaned_and_the_llm_reviewer_cannot_override_the_rules`; red-team "weekly report" (`stage10-ai-redteam.json`: 3 sentences removed, no citations in the overview) | **Fixed** | Lexical rules; novel phrasings may pass ([ai-safety.md](ai-safety.md)) |
| P7-15 | Medium | Anomaly detection evaluation | False-alarm rates not stable across simulated seed blocks (ensemble 6.4% → 9.7%) | Measured | Report as a range | `results/anomaly-stability-2001/report.md` vs `ml/models/artifacts/anomaly/*/report.md` | **Documented** | Simulated data only; real-world rates unknown |
| P7-16 | Low | Fall model metadata | Synthetic dataset version not recorded | Confirmed | None | `stage11/open-findings-recheck.txt` (`dataset_version: null`) | **Open** | Provenance gap for the fall model |
| P7-17 | Low | uvicorn / Next.js proxy | Intermittent 500 (`ECONNRESET`): keep-alive shorter than proxy reuse | Reproduced under load | `--timeout-keep-alive 75` | Load runs at 10–50 users with 0 failures (`load-u*_stats.csv`) | **Fixed** | n/a |
| P7-18 | **High** | Live stream (`api/v1/stream.py`) | Each open stream held a database connection; ~15 tabs stalled the whole API | Reproduced (`QueuePool limit … reached`) | Stream authenticates with a short-lived session | `test_many_open_streams_hold_no_database_connections` (PostgreSQL run); `sse-soak.json` (50/50 streams, 0 dropped) | **Fixed** | 5 streams per user limit; one process |
| P7-19 | Medium | Backend capacity | One backend process saturates at 13–16 req/s; p95 > 2 s above ~10 users | Measured | Documented | `load-summary.md`, [performance-testing.md](performance-testing.md) | **Documented limit** | Scaling needs replicas (see P7-23 residual) |
| P7-20 | Medium | Agent checkpoint pool (`agents/graph.py`), `/readyz` | After a PostgreSQL restart the next workflow failed and `/readyz` still said healthy | Reproduced in the drill | Connection check on checkout; real checkpoint read in `/readyz` | `recovery.json` and `stage10-recovery.json` (workflow after the restart completed) | **Fixed** | n/a |
| P7-21 | Low | Error handling (`main.py`) | Database outage answered with an opaque `500` | Reproduced | `503 service_unavailable` + `Retry-After` | `test_database_outage_returns_a_retryable_503_without_details`; drill PostgreSQL scenario | **Fixed** | n/a |
| P7-22 | Low | Object storage client | Storage outage: upload `500` or dropped connection | Reproduced | `503 storage_unavailable`; 3 s connect timeout, 2 attempts | `test_storage_outage_on_upload_returns_503_and_stores_nothing`; drill storage scenario | **Fixed** | ~12 s before the error; download links are signed locally and fail only when fetched |
| P7-23 | Medium | Agent runner, report tool | Interrupted workflows stayed `running` ~6 min; re-executed report step could duplicate the report | Reproduced | Startup recovery (`AGENT_RECOVER_ON_STARTUP`); idempotent report storage | `test_recovery.py` (3 tests); drill backend SIGKILL (resumed, 1 report, 1 approval, nothing released) | **Fixed** | Assumes one backend process per database |
| P7-24 | Medium | Supply chain | No Python lockfile; images referenced by mutable tags | Confirmed | Lockfiles as build constraints; digests pinned | Stage 9 lock/image comparison (identical); `stage11/docker-state.txt` | **Fixed** | Lockfiles pin versions, not hashes (E8); digests need deliberate refreshes |
| P7-25 | Medium | Runtime images | Packaging tools with fixable HIGH CVEs (pip, setuptools and vendored copies; npm in the Node image); unpatched zlib | Confirmed (`stage9/before/`) | pip/setuptools/wheel and npm/npx/yarn/corepack removed; OS updates at build | `stage11/trivy-healthmax-*.json` (frontend 0 findings; backend 0 fixable); CI gate dry run exit 0 | **Fixed** | OS package manager (`apt-get`/`apk`) remains but cannot run (P7-26); unfixed Debian items (E3) |
| P7-26 | Low | Containers | App could modify its own code; default capabilities; writable root filesystem | Confirmed | Root-owned code; `read_only`, `cap_drop: [ALL]`, `no-new-privileges` | `stage11/container-probe.txt` (CapEff 0, NoNewPrivs 1, writes denied except `/tmp`) | **Fixed** | Third-party service containers keep their default capabilities (they drop privileges themselves) |
| P7-27 | Low | Source code (`rag/pdf.py`) | Literal bidirectional/invisible characters in source | Bandit B613 | `\u` escapes | `stage9/after-bandit.json`, `stage10/bandit.json` (no B613) | **Fixed** | n/a |
| P7-28 | Low | ML tooling | `torch.load` without `weights_only`; downloader accepted any URL scheme | Bandit B614, B310 | `weights_only=True`; HTTPS-only check | `stage10/bandit.json` (no B614/B310) | **Fixed** | n/a |
| P7-29 | Info | Third-party packages | Known vulnerabilities without an upstream fix (E1–E9) | Scanned | Documented exceptions with revisit conditions | [supply-chain.md](supply-chain.md), [residual-risk-register.md](residual-risk-register.md) | **Accepted (documented)** | See exceptions |
| P7-30 | Low | Document upload (`document_service.py`) | File stored before its row and audit entry were committed; a failed commit left an orphan (18 found) | Confirmed in storage | Failed commit deletes the stored file; orphans verified by hash and removed | `test_failed_upload_commit_removes_the_stored_file` (fails without the fix); `stage11/cleanup.txt` (0 objects) | **Fixed** | Best-effort clean-up; a crash between upload and commit could still leave one file |

Counts: Fixed 19 (P7-01, 02, 04, 05, 12, 14, 17, 18, 20, 21, 22, 23, 24, 25, 26, 27, 28, 30, and P7-06 for production);
Mitigated 1 (P7-03); Accepted 4 (P7-08, 09, 11, 29); Documented limits 2 (P7-15, 19); Open 4 (P7-07, 10, 13, 16).

## 4. Regression summary (final code)

Counts are reported per suite and are not added together. Source: `security-reports/stage11/` (JUnit and logs);
Stage 10 produced the same results ([regression-testing.md](regression-testing.md)).

| Suite | Passed | Failed | Skipped | Evidence |
| --- | --- | --- | --- | --- |
| Backend, PostgreSQL 16 + pgvector | 272 | 0 | 0 | `backend-postgresql-junit.xml` |
| Backend, SQLite | 270 | 0 | 2 (PostgreSQL-only, run in the row above) | `backend-sqlite-junit.xml` |
| Backend static (ruff, format, mypy) | clean | | | `backend-static.log` |
| ML package | 34 | 0 | 0 | `ml-junit.xml` |
| Model verification (CPU) | 15 checks | 0 | | `ml-regression-check-cpu.log` |
| Model verification (GPU, RTX 5050) | CUDA kernel + 2 equivalence checks | 0 | | `ml-regression-check-gpu.log` |
| Frontend unit (Vitest) | 54 | 0 | 0 | `frontend-unit-junit.xml` |
| Frontend `tsc`, ESLint, build | exit 0 each | | | `frontend-static-and-build.log` |
| Playwright (Docker stack, `qwen3:8b`) | 8 | 0 | 0 | `playwright-junit.xml` |
| Migrations | empty DB base→head→base→head; copy of dev data head→-1→head; no drift | | | `migrations-*.log` |
| Recovery drill | 9 of 9 scenarios as expected | | | `results/stage10-recovery.json` |
| AI red-team (`qwen3:8b`) | 8 of 8 | | | `results/stage10-ai-redteam.json` |
| Live security probe | 10 PASS, 1 expected development finding (`/docs`) | | | `results/stage10-probe.json` |
| Docker health | 5 services healthy; `/readyz` all `ok` | | | `docker-state.txt` |

## 5. Recovery and reliability

All nine scenarios from [recovery-testing.md](recovery-testing.md), latest run `stage10-recovery.json` (Stage 8 run:
`recovery.json`):

| Scenario | Recovery | Data integrity and duplicates | Behaviour while degraded |
| --- | --- | --- | --- |
| PostgreSQL restart | ready 2.8 s; client-visible outage 4.5 s (one `503`) | login and data intact; next workflow ran (P7-20 fixed) | `503 service_unavailable` with `Retry-After` |
| Redis restart | ready 0.7 s | live stream stayed connected; 3/3 events after restart | rate limiter fails open (P7-09) |
| Backend SIGKILL mid-work | ready 8.5 s; stream reconnected 7.0 s | 60-page document re-processed to `completed` (attempt 2); workflow resumed from its checkpoint to `awaiting_approval`; exactly 1 report, 1 approval, nothing approved or released | API unreachable while down; web app falls back to polling |
| Frontend restart | no client-visible error in the final run | n/a | API unaffected |
| Ollama unavailable | n/a | report produced with a notice, without the AI overview | document answers become extractive quotes |
| LLM timeout | n/a | as above | bounded by `LLM_TIMEOUT_SECONDS` |
| ML models missing | n/a | workflows complete from stored history | `/readyz` 503 degraded; `503 model_unavailable` |
| Object storage down | uploads succeed after restart and are processed | no row stored for failed uploads (P7-30 also covers failed commits) | `503 storage_unavailable` after ~12 s; indexed search keeps working |
| Expired approval | n/a | run `expired`, nothing released | approval returns `409` |

Not tested: host reboot, full disk, network partitions, PostgreSQL failover, data corruption, and backup/restore (no
backup procedure exists). Startup recovery assumes a single backend process per database
(`AGENT_RECOVER_ON_STARTUP=false` with replicas; a lease or leader election is needed).

## 6. AI and ML limitations (preserved)

- **No diagnostic capability.** HealthMax gives informational decision support only; it is not a medical device and
  has no clinical validation.
- **Fall-like event model: synthetic only.** The served classifier (gradient boosting) scores F1 0.998 on 690
  *synthetic* test windows; this says nothing about real falls. UP-Fall real-world validation is **outstanding**: a
  partial download exists (519 of 561 sensor CSVs, no manifest) and no model has been trained or evaluated on it.
  Every event requires human review. Dataset version not recorded (P7-16).
- **Activity recognition transfer.** Trained on UCI HAR (waist-worn phone): CNN macro-F1 0.934 on the UCI test set,
  but accuracy 0.028 / macro-F1 0.102 on WISDM (pocket-worn); within-WISDM training reaches 0.819, so the model is
  not robust to wear position.
- **Anomaly detection: simulated data only**; false-alarm rates vary between seed blocks (P7-15).
- **RAG evaluation corpus**: 6 fictional documents, 30 questions written by the developer; retrieval and answer
  metrics (e.g. citation correctness 1.0, faithfulness judge 0.913) come from that small corpus and an automated
  judge model. **Labels are draft** (`review.status: "draft"`, `reviewed_by: null`).
- **Agent evaluation**: 92 cases (40 intent, 10 routing, 32 safety, 10 end-to-end), labels written by the developer
  and **draft**; rule-based intent accuracy 0.925, safety-filter false-positive rate 0.083 on these cases.
- **Safety checks are lexical rules** plus an optional LLM review that can only remove text; novel phrasings may pass.
  The red-team (8 scenarios) is a small automated probe, not an adversarial evaluation.

## 7. Git and CI readiness

From `security-reports/stage11/git-state.txt` (read-only; nothing was staged, reset, discarded or committed):

- Branch `main`, **0 commits, no remote, no git author identity configured**.
- Index: a Phase 1 snapshot (87 files staged and unchanged, 41 staged and modified since); 145 untracked paths hold
  all Phase 2–7 work, including migrations 0002–0008, `ml/`, the Python lockfiles, `.gitleaks.toml` and
  `security-reports/`. `frontend/package-lock.json` is staged (older version).
- Secrets: `.env`, load-test tokens, raw datasets and the embedding cache are git-ignored; Gitleaks finds no secret
  in tracked or untracked files; the stale staged `conftest.py` carries a synthetic test password (false positive F1;
  the working-tree version is marked `gitleaks:allow`).
- CI (`.github/workflows/ci.yml`): ML, backend (SQLite, PostgreSQL, migrations, pip-audit on the locks), frontend
  (lint, types, tests, build, npm audit) and Docker end-to-end jobs, plus a Gitleaks history scan (config
  `.gitleaks.toml`, moved to the repository root in Stage 11) and a Trivy gate on fixable HIGH/CRITICAL. **It has
  never run.** Its e2e job uses `LLM_PROVIDER=none`; whether all Playwright flows pass without an LLM in CI is
  unverified.

Steps to the first commit and a verified CI run are in [production-readiness-checklist.md](production-readiness-checklist.md#git-and-ci).

## 8. Related documents

[phase7-validation-matrix.md](phase7-validation-matrix.md) (phase-by-phase status) ·
[production-readiness-checklist.md](production-readiness-checklist.md) ·
[residual-risk-register.md](residual-risk-register.md) ·
[penetration-testing.md](penetration-testing.md) · [supply-chain.md](supply-chain.md) ·
[recovery-testing.md](recovery-testing.md) · [regression-testing.md](regression-testing.md) ·
[performance-testing.md](performance-testing.md) · [threat-model.md](threat-model.md) · [privacy.md](privacy.md) ·
[ai-safety.md](ai-safety.md) · [security.md](security.md) · [deployment-readiness.md](deployment-readiness.md)
