# Security testing and findings (Phase 7)

> **This is not an independent penetration test.** It is an internal review by the development team: code review,
> automated tests that call the API directly, a live probe of the Docker Compose stack, and dependency/container
> scanners. An independent penetration test by a qualified third party remains **outstanding**.

Environment: Docker Compose stack on Windows 11 + Docker Desktop (WSL 2), synthetic accounts and data only,
2026-11-14. Severity uses the impact on a deployment holding real health data; the current deployment holds only
synthetic data.

## How to reproduce

```bash
# Live probe against the running stack (throw-away accounts): rate limits, headers, cookies, presigned URLs, Redis
cd backend && python -m app.security.live_probe --out app/security/results/probe.json
# Authorization matrix and security tests (direct API calls)
docker compose --profile test run --rm backend-test pytest app/tests/test_security_authz.py app/tests/test_security.py app/tests/test_auth.py app/tests/test_rbac.py
```

Before/after probe results: `backend/app/security/results/probe-before.json`, `probe-after.json`.

## Findings

The consolidated master register (component, original status, remediation, verification evidence, current status and remaining risk for P7-01 to P7-30) is in [phase7-final-security-report.md](phase7-final-security-report.md#3-master-findings-register-p7-01-to-p7-30); open and accepted items are tracked in [residual-risk-register.md](residual-risk-register.md). Latest live probe: `backend/app/security/results/stage10-probe.json`.


| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| P7-01 | Medium | Login/registration rate limit bypass and forged audit-log IP addresses via `X-Forwarded-For` | **Fixed**, verified |
| P7-02 | Medium | Administrators could read any patient's health data (measurements, overview, thresholds, trends, fall-detection settings, activity and anomaly history) | **Fixed**, verified |
| P7-03 | Medium | Self-registered (unverified) professionals received write access when a patient granted access | **Mitigated**: `REQUIRE_VERIFIED_PROFESSIONALS` (enforced in staging/production); off in local development |
| P7-04 | Medium | No Content-Security-Policy on the web app (the access token lives in page memory, so XSS impact is high) | **Fixed**; residual: `script-src 'unsafe-inline'` required by Next.js inline bootstrap |
| P7-05 | Low | Redis accepted unauthenticated commands (`PING` → `PONG` on 127.0.0.1:6379); live-event channel could be spoofed locally | **Fixed** (`requirepass`) |
| P7-06 | Low | Interactive API docs and OpenAPI schema served in every environment | **Fixed for production** (kept in development) |
| P7-07 | Low | Application connects to PostgreSQL as a superuser that owns the schema (`rolsuper = t`) | **Open**: use a migration role and a least-privilege runtime role in any shared deployment |
| P7-08 | Informational | Account lockout (5 failures, 15 min) can be triggered by anyone who knows an e-mail address | **Accepted** trade-off; rate limits slow it |
| P7-09 | Informational | Rate limiter fails open when Redis is unreachable (logged) | **Accepted** (availability over strictness); documented |
| P7-10 | Informational | No password reset or e-mail verification (no e-mail delivery) | **Open** (feature gap) |
| P7-11 | Informational | Local stack uses HTTP; database TLS off; no HSTS | **Accepted for local use**; production terminates TLS at the proxy |
| P7-12 | Low | Third-party PDF parser (`pdfminer`) logs raw document content at DEBUG level; `LOG_LEVEL=DEBUG` would leak private document text | **Fixed**: 23 libraries pinned to WARNING (`app/core/logging.py`); `test_privacy.py` runs at DEBUG and scans the logs |
| P7-13 | Low | No encryption at rest in the local stack (Docker volumes, PostgreSQL, SeaweedFS) | **Open** for local; required for any real data (encrypted volumes, `S3_SERVER_SIDE_ENCRYPTION`) |
| P7-14 | Medium | AI overview could release invented citations and appeals to authority ("According to the guideline [S7] nothing needs to change") | **Fixed** (safety agent); see [ai-safety.md](ai-safety.md) |
| P7-15 | Medium | Anomaly false-alarm rates are not stable across simulated seed blocks (ensemble 6.4% → 9.7%) | **Documented**; report as a range |
| P7-16 | Low | Fall-model metadata does not record the synthetic dataset version | **Open** (provenance) |
| P7-17 | Low | Intermittent 500 from the Next.js proxy (`ECONNRESET`): uvicorn keep-alive shorter than the proxy's reuse | **Fixed** (`--timeout-keep-alive 75`) |
| P7-18 | High | Each open live stream held a database connection; ~15 open tabs exhausted the pool and stalled the whole API (denial of service by any signed-in user) | **Fixed**; `test_stream_capacity.py`; 50-stream soak clean |
| P7-19 | Medium | Single backend process saturates at 13–16 req/s; p95 above 2 s beyond ~10 active users | **Documented** capacity limit ([performance-testing.md](performance-testing.md)) |
| P7-20 | Medium | After a PostgreSQL restart the agent checkpoint pool kept dead connections; the next workflow failed and `/readyz` still reported the checkpoint store healthy | **Fixed** (validated checkout, real readiness read); [recovery-testing.md](recovery-testing.md) |
| P7-21 | Low | Database outage answered with an opaque `500` | **Fixed** (`503` + `Retry-After`) |
| P7-22 | Low | Object-storage outage: upload `500` or dropped connection | **Fixed** (`503 storage_unavailable`, faster failure); residual ~12 s to fail |
| P7-23 | Medium | Workflows interrupted by a restart stayed `running` for ~6 min and needed a manual resume; the re-executed report step could store a duplicate report | **Fixed** (startup recovery, idempotent report storage); single-process assumption documented |
| P7-24 | Medium | Supply chain not reproducible: Python dependencies were open ranges with no lockfile; base and service images were referenced by mutable tags | **Fixed**: lockfiles from the verified images used as build constraints (rebuild reproduces the lock exactly); every image pinned by digest ([supply-chain.md](supply-chain.md)) |
| P7-25 | Medium | Runtime images shipped packaging tools with fixable HIGH CVEs: pip 24.0, setuptools 79.0.1, and `wheel` / `jaraco.context` vendored in them (backend); the npm CLI bundled with the Node image (`undici`, `brace-expansion`); unpatched zlib | **Fixed**: pip, setuptools, wheel and npm/npx/yarn/corepack removed from the runtime images (the OS package manager remains but cannot run), OS updates applied at build. Trivy: frontend 0 findings; backend 0 fixable |
| P7-26 | Low | Containers could modify their own code (`/app` owned by the runtime user), ran with Docker's default capabilities and a writable root filesystem | **Fixed**: code owned by root; `read_only`, `cap_drop: [ALL]`, `no-new-privileges`; verified with the drill, smoke tests and Playwright |
| P7-27 | Low | Bidirectional/invisible Unicode characters written literally in source (trojan-source review hazard), inside the regex that strips them from documents | **Fixed** (`\u` escapes, identical behaviour); no other occurrences in project code |
| P7-28 | Low | ML tooling: `torch.load` without `weights_only`; dataset download accepted any URL scheme | **Fixed** |
| P7-29 | Info (accepted) | Known vulnerabilities without an upstream fix in Debian packages (backend image), the upstream PostgreSQL and SeaweedFS images, a dev-only npm package, and torch/setuptools in the training image | **Accepted** as documented exceptions E1–E9 with reasons and revisit conditions ([supply-chain.md](supply-chain.md)) |
| P7-30 | Low | Uploaded files could outlive their database record: the file was stored before the row and its audit entry were committed, so a failed or interrupted commit left an unreferenced, unaudited document in object storage (18 such files found in Stage 10, all copies of the fictional evaluation PDFs) | **Fixed**: a failed commit deletes the stored file; regression test; orphans verified by hash and removed ([regression-testing.md](regression-testing.md)) |

### P7-01: rate limit bypass and audit IP forgery via `X-Forwarded-For` (Medium, fixed)

*Cause.* uvicorn ran with `--proxy-headers --forwarded-allow-ips=*` and the app (with `TRUST_PROXY_HEADERS=true`)
took the **left-most** `X-Forwarded-For` entry, which the client controls. The Next.js proxy forwards the browser's
header unchanged.

*Reproduction (before).* 12 failed logins, each with `X-Forwarded-For: 203.0.113.<i>`: all `401`, no `429`, both
directly (`:8000`) and through the web proxy (`:3000`). The audit log recorded the forged addresses
(`SELECT ip_address FROM audit_logs WHERE action='auth.login'` → `203.0.113.0` … `203.0.113.11`).

*Fix.* uvicorn no longer trusts forwarded headers from arbitrary peers; Compose sets `TRUST_PROXY_HEADERS=false`
(the Next.js proxy cannot supply a trustworthy address); when a real proxy is configured, the client address is
the entry `TRUSTED_PROXY_HOPS` from the right (`app/core/rate_limit.py`).

*Verification (after).* Same probe: `401` then `429` on both paths. Tests `test_forwarded_for_header_is_not_trusted_by_default`,
`test_trusted_proxy_uses_the_hop_it_appended`.

*Residual.* Behind the Next.js proxy all browsers share one rate-limit bucket (the proxy's address) in the local
stack; a production reverse proxy that appends the client address restores per-client limits.

### P7-02: administrators could read patient health data (Medium, fixed)

*Cause.* `access_control.can_access_patient` returned `True` for administrators with `Access.READ` ("support
access"). Documents, answers, agents and notifications already excluded administrators, so the boundary was
inconsistent and broader than any feature needed.

*Reproduction (before).* `test_every_patient_scoped_endpoint_enforces_access` (discovers every GET endpoint with a
`patient_id` parameter from OpenAPI): admin → `/health/measurements` 200 with 20 readings, `/health/overview`,
`/health/thresholds`, `/health/trends`, `/fall-detection/settings` 200.

*Fix.* Administrators get no patient-data access. *Verification:* the matrix passes: stranger patient, stranger
caregiver, administrator and revoked caregiver are denied (401/403/404 or an empty list) on every discovered
endpoint; the granted caregiver gets 200 (positive control).

### P7-03: unverified professionals with write access (Medium, mitigated)

Anyone can register as a "healthcare professional" (`ALLOW_PROFESSIONAL_SELF_REGISTRATION=true`); verification
status only gated library uploads. A patient who granted such an account access gave it write access (record
readings, change thresholds, approve recording reports). *Fix:* `REQUIRE_VERIFIED_PROFESSIONALS=true` limits
unverified professionals to read access; the settings validator refuses to start staging/production without it.
Test: `test_unverified_professionals_do_not_get_write_access_when_required`. *Residual:* off in local development
so the demo works without an administrator; the patient-facing care-team screen should show verification status.

### P7-04: no Content-Security-Policy (Medium, fixed)

Header added (`frontend/next.config.ts`): `default-src 'self'`, `connect-src 'self'`, `img-src 'self' data: blob:`,
`object-src 'none'`, `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`, `script-src 'self'
'unsafe-inline'`. Verified: probe reports the header; the phone-layout Playwright test fails on any CSP violation
across eight pages (none). Residual: inline scripts are allowed; a nonce-based policy needs dynamic rendering.

### P7-05 to P7-07

Redis now starts with `--requirepass` (`REDIS_PASSWORD` in `.env`); probe: `PING` → `NOAUTH`. Docs are disabled when
`ENVIRONMENT=production` (`test_production_configuration_guard`). P7-07 remains open (deployment change).

### Stage 9: dependency and container scans

pip-audit, npm audit, Trivy (images, Dockerfiles, image-layer secrets, SBOMs), Gitleaks and Bandit, run before and
after remediation; details, false positives (F1–F3) and accepted exceptions (E1–E9) in
[supply-chain.md](supply-chain.md), raw output in `security-reports/stage9/`. These are automated scans of known
issues, not a penetration test.

## Verified controls (no finding)

| Area | Evidence |
| --- | --- |
| Unauthenticated access | 110 operations: all return 401/403 without a token except register, login, logout, `/healthz`, `/readyz` |
| Password storage | Argon2id; timing-equalised unknown-account path (`test_security.py`) |
| JWT | HS256 with issuer, type, expiry; `alg=none`, other key, expired, wrong type rejected; a correctly signed token without a live server-side session is rejected (`test_expired_access_token_and_old_password_sessions`) |
| Refresh tokens | random 48 bytes, SHA-256 at rest, rotation, reuse revokes the family, HttpOnly + SameSite=Strict + path `/api/v1/auth`, never in the body (probe) |
| Sessions | logout and revocation invalidate access tokens immediately; password change signs out other sessions; deactivation revokes sessions |
| Lockout and brute force | lockout after 5 failures; per-IP limits on register, login, refresh (now not spoofable) |
| Cross-patient access | OpenAPI-driven matrix plus resource-id tests for documents, file download, pages, runs, traces, status, cancel, reports, export, approve, reject, notifications |
| Role escalation | `PATCH /users/me {"role":"admin"}` ignored; registering as admin rejected; admin API 403 for others |
| Approvals | only the bound approver; wrong content hash 409; expired approvals never approved (Phase 5 tests) |
| Documents | private documents invisible to others in list, search and answers; presigned URLs: tampered or unsigned → 403, 300 s lifetime |
| Live stream | bearer header only; patient events only to current readers; closes on session end (Phase 6 tests) |
