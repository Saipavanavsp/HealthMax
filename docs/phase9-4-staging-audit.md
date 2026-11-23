# Phase 9.4 — Repository and blocker audit (Stage 1)

Date: 2026-11-23. This audit re-checked the repository and machine state instead of relying on the Phase 9.3 report.

## Repository state (verified)

| Item | Value |
|---|---|
| Branch / HEAD | `main` / `7e31e75`, level with `origin/main`, 0 stashes |
| Working tree | 297 status entries before this phase: modified and untracked work from Phases 9–9.3 |
| Commits or pushes in Phase 9.4 | **None** |
| Deployment env files | `infrastructure/env/staging.env` and `production.env`: **absent** (only the `.example` templates) |
| Off-host backup config | `infrastructure/backup/backup-offsite.env`: **absent** |
| Recipients file, SMTP values, GitHub environments, hosts | none provided |
| Local stack | running; all containers healthy |

**Critical deployment fact:** HEAD `7e31e75` does **not** contain the uncommitted work of Phases 9–9.4. That includes
image signing, the hardened workflows, the P93-01 fix, the alerts, the Instant Navigation fix and this phase's
changes. The deploy workflow builds and checks out a **pushed commit**. Until the working tree is reviewed, committed
and pushed with the owner's approval, a staging deployment would ship code that predates every Phase 9 control. That
makes it a blocker on its own (S0).

## Updated blocker table (S0–S14)

"Locally" means it can be resolved on this machine without credentials or approval. "Approval" means the owner's
written authorization is required.

| # | Original requirement | Current state | Evidence | Required action | Locally? | Approval? |
|---|---|---|---|---|---|---|
| **S0** (new) | The deployed commit contains the reviewed Phase 9–9.4 work | **BLOCKED** | `git status`: 297+ uncommitted entries; HEAD `7e31e75` | Owner reviews the diff, then approves a commit and push | No | **Yes** |
| S1 | Staging env file | **BLOCKED** | File absent. Template completed this phase: SMTP, TLS mode, recipients path and Grafana keys added; the unedited template is refused by the preflight (11 FAIL) and by the API (startup error) | Operator fills it from the secret manager on the host (mode 600) | No | No (operator) |
| S2 | Two age public keys | **BLOCKED** | `BACKUP_AGE_RECIPIENTS_FILE` not set | Two-custodian offline ceremony; only `age1…` lines delivered | No | No (custodians) |
| S3 | Off-host destination | **BLOCKED** | `backup-offsite.env` absent | Provision a bucket with versioning, object lock and retention at a separate account | No | No (operator) |
| S4 | Backup-only credentials | **BLOCKED** | as S3 | Backup-only identity without delete rights | No | No |
| S5 | External backup test approval | **BLOCKED** | No written approval | Owner authorizes the 8-step test | No | **Yes** |
| S6 | Backup schedule | **BLOCKED** | Not verifiable from the repository | Host scheduler, then record it | No | No |
| S7 | SMTP provider and credentials | **BLOCKED** | `ALERT_EMAIL_TO` unset | Operator supplies `ALERT_*` via the secret manager | No | No |
| S8 | Real e-mail delivery approval | **BLOCKED** | No written approval | Owner authorizes one test alert | No | **Yes** |
| S9 | GitHub environments, secrets, branch rule | **BLOCKED** | Cannot be inspected without administrator access | Administrator configures them per docs/phase9-1-github-validation.md; **environment-scoped** secrets only | No | Administrator |
| S10 | Two production reviewers | **BLOCKED** | as S9 | Administrator | No | Administrator |
| S11 | Deployment hosts | **BLOCKED** | No host | Operator prepares the host; then runs `scripts/deployment/host_check.sh` (new, read-only) | No | No |
| S12 | `DEPLOY_DIR` | **BLOCKED** | Not provided | GitHub variable; validated by the preflight and `host_check.sh` | No | Administrator |
| S13 | Encryption at rest | **BLOCKED** | No host or provider | Provider or LUKS evidence (docs/phase9-4-encryption-at-rest.md) | No | No |
| S14 | First authorized GitHub workflow run | **BLOCKED** | Needs S0 and S9 | Push, then green CI, then the staging deploy run | No | **Yes** (with S0) |

**Resolved this phase: none.** Every S-item needs an external party. Locally, this phase did the following:
* completed the staging and production templates (S1 prerequisites);
* added secret-separation checks to the preflight (S1);
* added a read-only host check (S11, S13);
* verified the proxy in `internal` TLS mode (part of the network evidence for S11).

## Files and controls inspected

* **Workflows:** `deploy-staging.yml`, `deploy-production.yml`, `deploy-reusable.yml`, `ci.yml`.
* **Image signing and verification:** `verify_image.py`, `test_verify_image.py`, `test_image_signing.py`.
* **Preflight:** `preflight.py`, `test_preflight.py`.
* **Compose:** `docker-compose.yml`, `docker-compose.prod.yml`.
* **Proxy:** `infrastructure/proxy/Caddyfile`, `proxy.Dockerfile`.
* **Backups:** `scripts/backup/*`, `scripts/restore/*`.
* **Monitoring:** Prometheus rules and tests, Alertmanager, Grafana provisioning.
* **Configuration and templates:** `backend/app/core/config.py` (startup validation), `infrastructure/env/*.example`.
* **Reports:** the Phase 9.3 reports, `phase9-github-environments.md`, `phase9-deployment-guide.md`,
  `phase9-backup-restore.md`, `residual-risk-register.md`.

## Results of the checks in this phase

| Check | Result |
|---|---|
| Preflight, staging and production | 39 PASS, 1 WARNING, 9 BLOCKED, 0 FAIL (unchanged) |
| Preflight self-test (with the new checks) | pass, 0 failures |
| Unedited template refused | preflight exit 1 (11 configuration FAILs); API: "Unsafe staging configuration: placeholder or development secrets …" |
| Proxy, `internal` TLS mode, live | 19/19 (docs/phase9-4-network-security.md) |
| Caddy config, `acme` and `internal` | valid |
| Published ports, production overlay | only the proxy (80/443); Prometheus, Alertmanager and Grafana on 127.0.0.1; database, Redis, store, API and frontend unpublished |
| Secrets in the frontend image | none (11 `.env` values against 69 browser and 612 other files, and the image environment) |
| Secrets or identifiers in container logs | none (9 containers, about 11,500 lines) |
| `host_check.sh` | shellcheck clean; exercised in a container (detects missing Docker, mode 644 env file, unsafe `DEPLOY_DIR`, no registry login) |
