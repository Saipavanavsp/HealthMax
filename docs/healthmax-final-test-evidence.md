# HealthMax — Test evidence (current state, 2026-11-26)

All results are against synthetic data. Since 2026-11-24 some come from GitHub Actions (the section below); the rest
are **local** (Windows 11, Docker Desktop). **No result comes from a deployed environment, and none is
independent.**

### Update 2026-11-26 (later): developer-only items - local, not yet committed or run in CI

| Area | Result |
|---|---|
| Backend, PostgreSQL 16 + Redis (`backend-test` image) | **368 passed, 13 skipped** (381 = 366 before + 15 new) |
| Backend, SQLite | **363 passed, 18 skipped** |
| Backend lint/types | ruff 0.17.5 check + format clean (`app`, `migrations`); mypy clean (139 files) |
| Migration `0011` (PostgreSQL scratch database) | upgrade head -> `alembic check` "No new upgrade operations detected" -> downgrade base -> upgrade -> `0011 (head)`; live dev database migrated, CHECK constraint lists `change_email` |
| Frontend | Vitest **82/82** (76 + 6 new); `tsc --noEmit` clean; eslint clean |
| Playwright e2e (rebuilt stack, SeaweedFS 4.55) | **18/18** (6.0 min) when run alone. A first run while the backend suite ran in parallel: 17/18 - the agent workflow hit its 180 s report deadline on the CPU-bound local LLM; that spec then passed alone (1/1) and the full suite passed 18/18 |
| ML CI path (hash-pinned `requirements-ci.lock`, clean pinned container) | `pip check` clean; ruff; mypy; **pytest 33 passed, 1 skipped** (30/1 + 3 new); committed `har` and `fall` artifact checksums verified |
| ML training image (`ml.Dockerfile`, hash-pinned `requirements.lock` incl. torch) | Built with `--no-cache` (hash-checked installs, `pip check` in the build). Installed set = the lock exactly: 132/132 packages at the locked versions, plus pip 26.3 and setuptools 81.0.0 (`build-tools.lock`); the only other distribution is `wheel 0.46.3`, preinstalled in the pinned `python:3.11-slim` base image. `check_env`: torch 2.11.0+cu128 (CUDA 12.8 build; CPU in this run, no GPU override). **pytest 37 passed** in the image (includes the torch-dependent tests CI skips) |
| P7-16 reproduction | regenerated synthetic fall data: train/validation/test subjects, test size and the served HGB confusion matrix (690/269/420/0/1) identical -> `sha256:85d32fda6265d1a5` recorded |
| SeaweedFS 4.55 | Trivy 0.69.3: 0 findings any severity; isolated stores closed 3/3 (352/352 probes 403); least privilege 14/14; upgrade drill 20/20 objects; live store 23/23 objects after a volume backup; `/readyz` ok. New capacity finding SW-1 (volume slots 8/8) |
| Gitleaks 8.30.1 (new and changed files) | no leaks (two synthetic test passwords marked `gitleaks:allow`, as in the existing tests) |

### Update 2026-11-26: local two-replica verification and publication checks

| Area | Result |
|---|---|
| Two API processes on shared PostgreSQL 16 + Redis 7, real SMTP sink requiring STARTTLS (`scripts/verification/multi_replica/`) | **34 PASS, 0 FAIL** on the committed scripts (run twice: before and after lint fixes). Shared sliding-window limit and `Retry-After`; 10 of 30 concurrent sign-ins admitted; registration race 1 x 201 + 5 x 409; verification, replay refusal, reset with session revoked on the other replica; per-address cap 3; untrusted certificate refused; Redis outage (`/readyz` 503, fallback) and reconnect; lease takeover by exactly one replica with no duplicate chunks; 0 tokens/passwords/addresses/tracebacks in logs. Details: [multi-replica.md](multi-replica.md#local-two-replica-verification-2026-11-26) |
| Harness lint | ruff 0.17.5 (CI's pinned version) on `scripts/`: format and check clean |
| Secret scan | Gitleaks 8.30.1: full history on all refs (15 commits, 6.83 MB) and the new harness: no leaks |
| Publication review | No private keys; addresses synthetic; IPs documentation ranges; screenshots synthetic; findings P1-P6 in [publication-and-merge-review.md](publication-and-merge-review.md) |
| E10 | Upstream re-checked; scratch build with `go.step.sm/crypto` v0.92.1 fails to compile against `smallstep/certificates` v0.30.2; `caddytls` imports `caddypki` ([record §9](decisions/E10-proxy-go-jose-decision-record.md)) |
| Local stack | 9 services healthy; `/readyz` ok; migration head `0010`; 1,123 / 1,123 accounts verified |

### Update 2026-11-25: GitHub Actions on `6c48772` (current code head)

Run **45587503573**: **all 5 jobs green** - backend SQLite 361 passed / 5 skipped, PostgreSQL + Redis **366 passed**,
hash-pinned install, `pip check`, `pip-audit --require-hashes` 0 / 0; ML 30 / 1 skipped; frontend Vitest 76/76, build,
`npm audit` 0; ops preflight, verifier 48/48, re-scan 10/10, signing 14/14 with cosign 3.1.5; Gitleaks clean, Trivy
gate, SBOMs, **Playwright 18/18, 0 flaky**.

### Update 2026-11-25: GitHub Actions on `6a0a231`

Run **45426299673**: attempt 1 failed on a transient proxy-image download; **attempt 2: all 5 jobs green** - backend
SQLite 312 passed / 2 skipped, PostgreSQL 314 passed, `pip-audit` 0; ML 30 / 1 skipped; frontend Vitest 65/65, build,
`npm audit` 0; ops verifier, re-scan, preflight, signing 14/14; Gitleaks clean, Trivy fixable HIGH/CRITICAL gate,
SBOM, **Playwright 18/18, 0 flaky**.

### Update 2026-11-25: GitHub Actions on `a42af57` (Phase 13 commit)

Run **45580291223**: backend, ML, frontend and ops **green**; end-to-end **failed**: Playwright 17 passed, 1 failed
(sign-ins answered 429 - the stricter sliding-window limit exceeded by the suite's own sign-in rate on a fast
runner; [pr1-ci-failure-analysis.md](pr1-ci-failure-analysis.md) §9). Fixed test-side in `6c48772` (sign-in pacing, limit
unchanged); run 45587503573 above.

### Update 2026-11-25: local evidence for the Phase 13 commit

| Area | Result |
|---|---|
| Backend lint / format / types | ruff clean, 175 files formatted, mypy clean (139 files) |
| Backend, PostgreSQL 16 + real Redis 7 | **365 passed, 1 skipped** (needs the repository mounted; runs in CI) |
| Backend, SQLite | **360 passed, 6 skipped** (PostgreSQL-only concurrency tests and pool test, named in the output) |
| New: e-mail verification / password reset | 33 tests ([email-verification-and-password-reset.md](email-verification-and-password-reset.md)) |
| New: multi-replica (leases, takeover, shared limits, Redis) | 17 tests ([multi-replica.md](multi-replica.md)) |
| New: sliding-window limiter | 3 unit tests + 4 Redis tests |
| Migrations | upgrade to `0010` -> `alembic check` (no drift) -> downgrade base -> upgrade (PostgreSQL) |
| Least-privilege path with the new tables | runtime role not superuser; DML on `account_tokens` and lease columns; CREATE/DROP/TRUNCATE/ALTER denied |
| Hash-pinned install (E8) | dev and runtime images build with `--require-hashes`; `pip check` OK; installed set identical to the previous image (121); `pip-audit --require-hashes` 0 / 0 |
| ML package | ruff, mypy clean; 30 passed / 1 skipped; artifact checksums and metadata verified (har, fall) |
| Frontend | ESLint, tsc clean; Vitest **76/76** (11 new); production build 33 routes; `npm audit` 0 |
| CI-equivalent E2E (Docker-in-Docker, 2 CPUs / 7 GB, `LLM_PROVIDER=none`, `CI=true`) | stack built from scratch; API non-superuser; Trivy gate PASS on backend, frontend, proxy; SBOMs; **Playwright 18/18**; backend log scan: 0 tracebacks, 0 warnings/errors |
| Ops | preflight self-test (new account e-mail and encryption cases) **pass, 0 failures** (after rebuilding the local image to migration head `0010`); verifier 48/48; re-scan test 10/10; actionlint clean; Caddy validate (acme, internal); Compose config (local, monitoring, production overlay); scripts ruff clean |
| Image signing with cosign 3.1.5 | 13/13 locally (cosign image signature verified against Sigstore's identity) |
| Secret scanning | Gitleaks: 75 changed/new files and 13-commit history clean |
| Image re-scan (all severities) | [image-vulnerability-rescan-2026-11-25.md](image-vulnerability-rescan-2026-11-25.md) |

### Update 2026-11-24: GitHub Actions (PR #1)

| Run | Commit | Result |
|---|---|---|
| 45319059879 | `cf4f0d1` | **Failed.** Backend: 4 tests failed (PostgreSQL step). Ops: image-signing step failed. End-to-end: skipped. Root causes and fixes: [pr1-ci-failure-analysis.md](pr1-ci-failure-analysis.md) |
| 45361382801 | `a8b0d8f` | **All 5 jobs green.**<br>Backend: SQLite 311 passed / 2 skipped, PostgreSQL 313 passed (including 7 real-Redis tests), `pip-audit` 0.<br>ML: 30 passed / 1 skipped (PyTorch only in the training image).<br>Frontend: Vitest 62/62, build, `npm audit` 0.<br>Ops: signing 14/14, verifier 48/48, re-scan 10/10, preflight pass.<br>End-to-end: Gitleaks clean, Trivy fixable HIGH/CRITICAL pass on 3 images, SBOMs uploaded. Playwright **16 passed, 2 flaky**: `auth-flow` and `ml` passed only on retry. Cause: a ~7 s main-thread block from 3D image-based lighting under software WebGL; fixed in the seventh commit, whose CI run is recorded on PR #1 (§7 of the analysis) |

The table below is the local evidence from 2026-11-23, kept as recorded.

| Area | Latest result | Date | Source |
|---|---|---|---|
| Backend, PostgreSQL | 300 passed, 0 skipped | 2026-11-23 | docs/phase9-integration-git-report.md |
| Backend, SQLite (fresh-clone copy) | 298 passed, 2 skipped (PostgreSQL-only tests) | 2026-11-23 | same |
| Backend lint and types | ruff, format, mypy clean | 2026-11-23 | same |
| Migrations | single head `0008` | 2026-11-23 | same |
| Frontend (fresh clone) | `npm ci`, tsc, ESLint, Vitest 62/62, build 30/30 pages | 2026-11-23 | same |
| Frontend after the E1 lockfile update | ESLint, tsc, Vitest 62/62, build pass; `npm audit` 0 | 2026-11-23 | docs/residual-risk-register.md (E1) |
| Playwright E2E | 18/18 | 2026-11-23 | docs/phase9-4-staging-readiness-report.md |
| Visual regression | 6/6 (baselines reviewed after the body-explorer change) | 2026-11-23 | same |
| Instant Navigation | 4 roles × 21 pages, 0 warnings | 2026-11-23 | docs/phase9-3-test-results.md |
| Authorization probe (live) | 78/78 | 2026-11-23 | docs/phase9-3-test-results.md |
| Server-render privacy probe | 79/79 | 2026-11-23 | same |
| Proxy (`internal` TLS, live) | 19/19 | 2026-11-23 | docs/phase9-4-network-security.md |
| Grafana | 18/18 | 2026-11-23 | docs/phase9-3-test-results.md |
| Encrypted backup drill | passed (34 tables, 450,574 rows, 21/21 objects, wrong key and tampering rejected) | 2026-11-23 | docs/phase9-4-staging-backup-validation.md |
| Backup refusals / off-host refusals | 8/8 / 7/7 | 2026-11-23 | same |
| SMTP (local Mailpit) | 4/4 | 2026-11-23 | docs/phase9-4-staging-email-validation.md |
| SeaweedFS open-store reproduction | 0/15 open; health check detects a real open store | 2026-11-23 | docs/phase9-3-independent-security-audit.md |
| Image signing / verifier unit test | 13/13 / 48/48 | 2026-11-23 | docs/phase9-3-test-results.md |
| Re-scan coverage and Go build-info test | 10/10 | 2026-11-23 | `scripts/security/test_go_stdlib_crosscheck.py` |
| OSV Go stdlib cross-check (9 images) | 0 gaps against full-severity Trivy | 2026-11-23 | docs/phase9-3-independent-security-audit.md (correction) |
| Preflight, staging and production | 39 PASS / 1 WARNING / 9 BLOCKED / 0 FAIL | 2026-11-23 | docs/phase9-4-staging-audit.md |
| Preflight self-test | pass | 2026-11-23 | same |
| Alert rules | promtool 18 rules, tests pass | 2026-11-23 | docs/phase9-observability.md |
| Secret scanning | Gitleaks: history, the 263 committed files and the staged content all clean | 2026-11-23 | docs/phase9-staging-verification-report.md |
| Dependency audits | pip-audit 0 (runtime 120, dev 157); npm 0 | 2026-11-23 | docs/phase9-3-test-results.md; E1 |

**Not tested** (no environment or approval):
* staging deployment and every post-deployment probe;
* real e-mail delivery;
* off-host backup;
* performance on staging;
* rollback;
* keyless signing;
* delivery of verification and reset links through a real provider (the SMTP client path is verified against a local sink);
* API replicas behind a load balancer and on real infrastructure (two local processes verified 2026-11-26).
