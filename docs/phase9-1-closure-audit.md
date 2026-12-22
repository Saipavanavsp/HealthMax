# Phase 9.1 — Closure audit

Date: 2026-11-18.
* Repository: HEAD `7e31e75`, branch `main`, in sync with `origin/main`; no commit or push in Phase 9 or 9.1.
* Working tree: 78 modified, 1 deleted and 52 untracked paths. This is Phase 8, 8.1, 9 and 9.1 work, all
  uncommitted.

Rule applied throughout: historical results were **re-run** against the final working tree, and only fresh results
count as evidence here.

## 1. Inventory: what exists and how it is configured now

| Area | Implementation (files) | Current configuration (dev stack) |
|---|---|---|
| Grafana | `docker-compose.yml` (profile `grafana`), `infrastructure/monitoring/grafana/**` | 13.2.6, 127.0.0.1:3002, uid 472, read-only, no capabilities, plugin downloads off, **15 unused plugins disabled (9.1)**, Prometheus-only datasource |
| Backup / restore | `scripts/backup/{backup,hm_ops,objects,offsite,offsite_upload}.py`, `scripts/restore/{restore,drill}.py`, `infrastructure/docker/backup-tools.Dockerfile`, `infrastructure/backup/*.example` | age 1.3.2 tools image; **no real recipients**; **no off-host config** |
| SMTP alerts | `infrastructure/monitoring/alertmanager/{render-config.sh,email.tmpl,alertmanager.yml}` | Log-only (no `ALERT_EMAIL_TO`); **address and smarthost validation added (9.1)** |
| GitHub deployment | `.github/workflows/{ci,deploy-reusable,deploy-staging,deploy-production,security-rescan}.yml`, `docs/phase9-github-environments.md` | Not configured on GitHub. **`DEPLOY_DIR` validation added (9.1).** |
| Compose | `docker-compose.yml`, `docker-compose.prod.yml` | Base plus monitoring and Grafana profiles running locally. **Object-store health check now requires auth enforcement (9.1).** |
| Container security | Compose service options, Dockerfiles | All services non-root, read-only, `cap_drop: ALL` (exceptions: proxy `NET_BIND_SERVICE`; node-exporter has no health check) |
| Object storage | Scoped `healthmax-app` / `healthmax-admin` identities, `storage-init` job, filer signing key, readiness auth probe | As designed; verified fresh and live |
| Preflight (new in 9.1) | `scripts/deployment/preflight.py`, `scripts/deployment/test_preflight.py` | Reports 23 PASS / 7 BLOCKED / 0 FAIL for staging and production |
| Security reports | `security-reports/phase9/` (Phase 9), **`security-reports/phase9-1/`** (fresh: 12 images, vuln JSON, CycloneDX SBOM, summary) | — |
| Risk register | `docs/residual-risk-register.md` | Updated with the E1–E13 review |

## 2. Previously reported vs newly verified (final working tree)

| Item | Last report (Phase 9 follow-up) | Phase 9.1 fresh result | Change |
|---|---|---|---|
| Backend, PostgreSQL | 298 passed | **298 passed**, ruff, format and mypy clean | = |
| Backend, SQLite | 296 passed, 2 skipped | **296 passed, 2 skipped** | = |
| Frontend unit, tsc, ESLint | 64/64, clean | **64/64, clean** | = |
| Frontend production build | Docker image | **Rebuilt, succeeded**; deployed to the dev stack | = |
| Playwright | 18/18 | **First run 17/18** (auth rate limit: 1 `rate_limited` on `/auth/login` in the window, the shared-IP limit of 10/min); **re-run after 65 s: 18/18** | Environmental, not a code regression |
| Compose (base, monitoring + Grafana, production overlay) | Valid | **Valid** | = |
| actionlint | Clean | **Clean** (5 workflows) | = |
| Ops-script lint | Clean | **Clean** (now including `scripts/deployment`) | = |
| Alert rules | 16 rules, tests pass | **16 rules, tests pass** | = |
| Grafana verification | 18/18 | **18/18** after disabling plugins | = |
| Grafana scan | 19 HIGH | **19 HIGH** (not suppressed); 13.3.1 has 20 | = |
| Encrypted / plaintext drills | Passed | **Both passed** | = |
| SMTP capture | Firing and resolved delivered | **TLS, certificate, auth and redaction suite 4/4**; **content suite PASS** (2 firing, 2 resolved; operational-only rules all pass) | Extended |
| Object-store permissions | Pass | **Fresh store 18/18; live: all app checks pass**, 16/16 documents intact | = |
| Preflight | — | **Self-test: all assertions pass; no secret value in output** | New |
| Secret scan | Only `.env` | Working tree: **only the git-ignored `.env`** (9 findings); **git history: no leaks** | = |
| E1 (npm dev) | 7 moderate | **6 moderate + 12 high (dev-only)**: a new picomatch advisory with no upstream fix | **Worse (new advisory)** |

## 3. Changes made in Phase 9.1 (all small, security or validation only)

1. `docker-compose.yml`:
   * Grafana `GF_PLUGINS_DISABLE_PLUGINS` (15 plugins);
   * object-store health check requires a 403 for anonymous requests.
2. `render-config.sh`: e-mail address and `host:port` validation.
3. `deploy-reusable.yml`: `DEPLOY_DIR` format validation in the preflight step.
4. `scripts/deployment/preflight.py` and `test_preflight.py`: new, read-only.
5. Documentation:
   * new: this file, `phase9-1-*.md`;
   * updated: the backup, deployment, register, checklist, observability and security documents.

No backend application code changed in 9.1, and no test assertion was changed.

## 4. Outstanding blockers

See docs/phase9-1-staging-readiness-report.md, section D, for the full list and the exact next steps. In summary:
* staging env file and host;
* GitHub environments and reviewers;
* real age public recipients;
* off-host destination and credentials, and the authorized external backup test;
* SMTP provider and the authorized delivery test;
* backup schedule;
* encryption at rest;
* the clinical, ML and evaluation blockers from earlier phases.

## 5. Evidence references

| Evidence | Location |
|---|---|
| Image scans and SBOMs | `security-reports/phase9-1/*.vuln.json`, `*.cdx.json`, `summary.json` |
| Grafana findings and remediation | docs/phase9-1-grafana-security.md |
| Storage revalidation and root-cause work | docs/phase9-1-storage-security.md |
| SMTP behaviour | docs/phase9-1-email-validation.md |
| Workflow validation | docs/phase9-1-github-validation.md |
| Exceptions E1–E13 | docs/phase9-1-residual-risk-review.md |
| Backup and restore | docs/phase9-backup-restore.md ("Phase 9.1 closure") |
| Preflight | `python scripts/deployment/preflight.py --environment staging` and `test_preflight.py` |
