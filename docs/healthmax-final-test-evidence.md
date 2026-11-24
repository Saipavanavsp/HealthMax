# HealthMax — Test evidence (current state, 2026-11-23)

All results are against synthetic data. Since 2026-11-24 some come from GitHub Actions (the section below); the rest
are **local** (Windows 11, Docker Desktop). **No result comes from a deployed environment, and none is
independent.**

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
* CI on GitHub;
* keyless signing.
