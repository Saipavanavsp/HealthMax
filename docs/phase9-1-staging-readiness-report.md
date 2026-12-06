# Phase 9.1 — Staging readiness report

Date: 2026-11-18. HEAD `7e31e75`; nothing committed, pushed or deployed.

## Verdict

* **Phase 9.1: locally validated, not fully closed.** Every check that can run on local or isolated test
  infrastructure passes on the final working tree. External dependencies (GitHub environments, hosts, SMTP, backup
  destination and keys) are unavailable, so the phase cannot be labelled fully closed.
* **Staging: NOT READY.** `python scripts/deployment/preflight.py --environment staging` reports
  **23 PASS, 0 WARNING, 7 BLOCKED, 0 FAIL** (exit 2). Nothing in the repository fails; the blocked items need
  credentials, infrastructure or administrator action.
* **Production: NOT READY**, and must not be inferred from local tests. Beyond staging it still needs:
  * encryption at rest;
  * a decision on E10 before public exposure;
  * an independent penetration test;
  * clinical safety review, ML validation and review of the evaluation labels;
  * privacy and regulatory assessment.

## A. Locally verified (local or isolated test infrastructure only)

| Capability | Fresh evidence (2026-11-18) |
|---|---|
| Backend (PostgreSQL / SQLite) | 298 passed / 296 passed + 2 skipped; ruff, format and mypy clean |
| Frontend | ESLint and tsc clean; Vitest 64/64; production build (Docker) succeeded |
| End-to-end | Playwright 18/18. A first run was 17/18 because of the shared-IP auth rate limit (1 `rate_limited` on `/auth/login`); the re-run after the window passed. |
| Grafana | 18/18 checks; 15 unused plugins disabled; only the Prometheus plugin runs; hardened and local-only |
| Backup encryption and restore | Encrypted drill (recovery key, wrong key, tampering, cleanup) and plaintext drill passed; 8/8 refusal tests (recipients, private key, live project, confirmation, tamper, existing environment) |
| Off-host rules | 7/7 refusals; local test store: versioning and lock required, upload verified, deletion refused |
| SMTP | TLS-required, certificate validation, auth failure and success, and redaction: 4/4. Address validation and injection refusal. Firing and resolved content suite. |
| Object storage | Fresh store 18/18; live store: all app-identity checks pass; 16/16 documents intact; anonymous access refused; open-store health check verified on a reproduced open store |
| Workflows | actionlint clean; deploy preflight executed locally (4 scenarios incl. `DEPLOY_DIR` injection refused) |
| Compose and config | Base, monitoring + Grafana and production overlay valid; Caddy valid in both TLS modes; promtool 16 rules and tests pass; amtool on both rendered modes |
| Scanning | Trivy + SBOM for 12 images; Gitleaks: working tree only `.env` (git-ignored), git history clean |
| Preflight | Self-test passes: complete, misconfigured and private-key fixtures; no secret value in text or JSON output |
| Staging rehearsal of the production overlay (Phase 9) | 14/14 external and all internal checks, on one machine with an internal CA (not re-run in 9.1; the proxy and overlay are unchanged except the patched proxy image, which was re-validated) |

## B. Externally configured and verified

**None.** No external service was contacted or configured in Phase 9 or 9.1. Exceptions: public metadata and image
pulls from Docker Hub, and the pinned scanner and tool images.

## C. Implemented but unverified

| Capability | Why unverified |
|---|---|
| CI on GitHub (`ci.yml`) | Never run on GitHub |
| Staging and production deploy workflows | No GitHub environments, secrets or hosts |
| Weekly `security-rescan.yml` | Never run on GitHub (the scan logic was exercised locally) |
| ACME certificates at the proxy | No public DNS or host; only the internal CA has been tested |
| SBOM and scan artifacts in the deploy workflow | Workflow not run |
| Artifact provenance (signatures or attestations) | **Not implemented**; recommended before production |

## D. Blocked (needs credentials, infrastructure, approval or human action)

| # | Item | Preflight status | Who | Next step |
|---|---|---|---|---|
| 1 | Staging env file (`infrastructure/env/staging.env`) | BLOCKED | Operator | Fill from `staging.env.example` via the secret manager; re-run the preflight |
| 2 | GitHub environments `staging`/`production`, secrets, variables, **required reviewers** | BLOCKED — GitHub administrator configuration required | Repository administrator | docs/phase9-1-github-validation.md checklist |
| 3 | Deployment hosts | BLOCKED | Operator | docs/phase9-github-environments.md §4 |
| 4 | age **public** recipients (primary and recovery) | BLOCKED | Key custodians | Generate offline (`age-keygen`); provide only the `age1…` public keys |
| 5 | Off-host destination: bucket with object lock, backup-only account | BLOCKED | Operator | Fill `infrastructure/backup/backup-offsite.env`; then the authorized 8-step test (docs/phase9-backup-restore.md) |
| 6 | Backup schedule | BLOCKED | Operator | Cron or Task Scheduler on the host |
| 7 | SMTP provider, sender, recipients, credentials | BLOCKED | Operator | Fill `ALERT_*`; then the authorized delivery test (docs/phase9-1-email-validation.md) |
| 8 | First green CI run on GitHub | not in preflight | Owner | Requires a commit and push, which are not done without your instruction |
| 9 | Encryption at rest (P7-13) | not in preflight | Operator | Encrypted disks or managed services on the hosts |

## E. Security exceptions (unresolved)

Full detail: docs/phase9-1-residual-risk-review.md.

| ID | Status | Summary |
|---|---|---|
| E1 | Open (wider) | Frontend **dev** dependencies: 6 moderate + 12 high (picomatch ReDoS, no upstream fix); production 0 |
| E2 | Open | torch in the offline training image |
| E3 | Open | Backend Debian packages: 1 CRITICAL / 133 HIGH, none fixable |
| E4 | Open | pgvector image: 4 CRITICAL / 139 HIGH (fixable upstream only) |
| E5 | Open | SeaweedFS: 1 HIGH (fixable upstream only) |
| E6 | Open | Tailwind optional package (not installed) |
| E7 | Open | ML training image runs as root |
| E8 | Open | Lockfiles without hashes |
| E9 | Open | setuptools in the training image |
| E10 | Open, **retained** | Internet-facing proxy: 1 HIGH (go-jose), no fix released |
| E11 | Open, **retained** | Monitoring images: 2 / 2 / 16 HIGH, fixable upstream only |
| E12 | **Closed** | Object store non-root (re-verified) |
| E13 | Open, reduced | Grafana: 19 HIGH, not suppressed; 18 in disabled plugins, 1 in the running Prometheus plugin |

## Staging preflight output (today)

```
== Configuration            BLOCKED  deployment env file (infrastructure/env/staging.env not found)
== Backups                  BLOCKED  age recipients file | off-host destination | backup schedule
== Alert e-mail             BLOCKED  SMTP configuration
== Images and migrations    PASS x5  (images present; single migration head 0008; migration safety)
== Edge, health, monitoring PASS x5  (internal endpoints hidden; HSTS; auth-enforcing store health check;
                                      backend health check; promtool 16 rules)
== GitHub deployment        PASS x13 (pinned SHAs; read-only token; manual-only; production gates; preflight
                                      before SSH; pinned host key; backup before migrations; scan before push; docs)
                            BLOCKED  GitHub environment / secrets / reviewers | deployment host
Summary (staging): PASS 23, WARNING 0, BLOCKED 7, FAIL 0  -> NOT READY (exit 2)
```

## Next commands

```bash
# 1. Operator: create the staging env file from the template (values from the secret manager), then:
python scripts/deployment/preflight.py --environment staging
# 2. Key custodians: offline machine only. Provide the PUBLIC lines; keep the .key files offline.
age-keygen -o primary.key && age-keygen -o recovery.key
# 3. Repository administrator: configure GitHub per docs/phase9-1-github-validation.md (no tokens in chat)
# 4. After written approval only: authorized backup and e-mail tests (docs/phase9-backup-restore.md,
#    docs/phase9-1-email-validation.md)
# 5. After the preflight shows no FAIL/BLOCKED and a green CI run exists: Actions -> "Deploy to staging" with the SHA
```
