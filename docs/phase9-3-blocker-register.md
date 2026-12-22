# Phase 9.3 — Blocker register

Date: 2026-11-23. Every item below needs something that does not exist in this repository or on this machine: a
credential, infrastructure, an administrator action, or written authorization. **None may be replaced by a local
simulation.** Local tests show only that the repository side is ready to receive the item.

Status legend: **BLOCKED** (waiting for an external party), **OPEN** (a decision or work item that is not a
repository defect).

## A. Required before staging

| # | Blocker | Status | Owner | What is needed | How it is verified once supplied | Repository side ready? |
|---|---|---|---|---|---|---|
| S1 | Staging environment file `infrastructure/env/staging.env` | BLOCKED | Operator | Filled from `staging.env.example` through the secret manager; file mode 600 on the host | Preflight "Configuration" → PASS | Yes (template, validation; placeholders refused) |
| S2 | Two operational age **public** keys (primary, recovery) | BLOCKED | Two key custodians | Offline `age-keygen` ceremony (docs/phase9-backup-restore.md, "Two-custodian key lifecycle"); only the `age1…` lines go to the backup host | Preflight "age recipients file" → PASS (two public keys, no private key) | Yes (refuses one recipient or a private key) |
| S3 | Off-host backup destination | BLOCKED | Operator | Bucket at a separate provider or account, versioning and object lock with default retention | `offsite.py` refuses a destination without versioning or lock | Yes |
| S4 | Backup credentials (backup-only identity, no delete) | BLOCKED | Operator | `infrastructure/backup/backup-offsite.env` | Preflight local checks; application keys refused as the destination | Yes |
| S5 | Approval for the external backup test | BLOCKED | Owner (written) | Authorization to contact the destination and upload one encrypted archive | The 8-step authorized test (docs/phase9-backup-restore.md) recorded with dates and people | Yes |
| S6 | Backup schedule on the host | BLOCKED | Operator | Daily `backup.py --encrypt` and `offsite.py --latest` (cron or Task Scheduler) | Ops log entry; `HealthMaxBackupMissing` stays quiet | n/a |
| S7 | SMTP provider, sender, recipients, credentials | BLOCKED | Operator | `ALERT_*` values in the env file | Preflight "SMTP configuration" → PASS; Alertmanager logs "e-mail receiver configured" | Yes (TLS required, certificate validation, redaction: 4/4 locally) |
| S8 | Approval for real e-mail delivery | BLOCKED | Owner (written) | Authorization to send one synthetic test alert to the approved recipients | The 5-step authorized delivery test (docs/phase9-1-email-validation.md) | Yes |
| S9 | GitHub environments `staging` and `production`, secrets and variables | BLOCKED | Repository administrator | `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_DIR`, `PUBLIC_URL`; **deployment branch rule `main`** (the protection against a modified workflow on another branch) | The deploy job's preflight step passes; administrator checklist ticked (docs/phase9-1-github-validation.md) | Yes |
| S10 | Two required production reviewers | BLOCKED | Repository administrator | At least 2 reviewers, self-review prevented, admin bypass off | Screenshot or record of the environment rule | Yes (deploy job uses `environment:`) |
| S11 | Deployment hosts | BLOCKED | Operator | Hosts prepared per docs/phase9-github-environments.md §4 (Docker, firewall, DNS, TLS, read-only GHCR token) | First deploy run reaches the host with the pinned host key | n/a |
| S12 | Deployment directory (`DEPLOY_DIR`) | BLOCKED | Operator / administrator | A safe absolute path (not a system directory) as a GitHub variable | Preflight with `--deploy-dir` → PASS; workflow preflight step | Yes (6 unsafe cases refused) |
| S13 | Encryption at rest (P7-13) | BLOCKED | Operator | Encrypted disks or managed PostgreSQL and object storage | Provider or host evidence recorded | n/a |
| S14 | First authorized GitHub workflow run (CI plus keyless signing and verification) | BLOCKED | Owner | A commit and push (not done in this phase), then a green CI run, then the staging deploy run | CI green; the deploy job log shows "Verify image signatures, SBOM and provenance" passed before SSH | Yes (local 13/13 and 48/48) |

The preflight's **9 BLOCKED** items map to this register as follows:

| Preflight item | Register |
|---|---|
| env file | S1 |
| age recipients | S2 |
| off-host destination | S3, S4 |
| backup schedule | S6 |
| SMTP | S7 |
| keyless signing on GitHub | S14 |
| `DEPLOY_DIR` | S12 |
| GitHub environment, secrets and reviewers | S9, S10 |
| deployment host | S11 |

S5, S8 and S13 are not checked by the preflight.

## B. Additionally required before production

| # | Blocker | Status | Owner | Notes |
|---|---|---|---|---|
| P1 | E10 risk decision (Internet-facing proxy, `go-jose/v3` HIGH, no fix released) | OPEN | Owner + security | Accept with documented mitigations, or wait for a fixed release; re-checked 2026-11-23: no go-jose v3 release since v3.0.5 |
| P2 | Independent penetration test | BLOCKED | Owner | Qualified third party; findings fixed and re-tested |
| P3 | Clinical safety review | BLOCKED | Owner | Hazard log and safety case by qualified clinicians; regulatory classification |
| P4 | ML validation | BLOCKED | ML owner | UP-Fall real-data evaluation with subject-disjoint splits; human-reviewed evaluation labels (all labels remain draft) |
| P5 | Privacy and regulatory review | BLOCKED | Owner + DPO | DPIA, legal basis, processor agreements, retention policy, jurisdiction review |
| P6 | Successful staging deployment of the same commit | BLOCKED | Owner | Enforced by `deploy-reusable.yml` |

## C. Local follow-ups (not blockers; no external dependency)

| # | Item | Source |
|---|---|---|
| L1 | Delete the nine plaintext synthetic development backups in `backups/` before any real data enters this environment | P93-10 |
| L2 | Cross-check Go binaries with `govulncheck` or OSV on a schedule (scanner-database regressions) | P93-02 |
| L3 | Move the security harnesses (Grafana, SMTP, storage, backup refusals, scans) into the repository so CI and other people can run them | P93-13 |
| L4 | On the first staging deployment, confirm the audit log shows distinct client IPs (the `X-Forwarded-For` hop assumption) | P93-15 |
| L5 | Re-scan weekly; re-pin Prometheus and Alertmanager (E11), Grafana (E13), cosign (E14) and Caddy/go-jose (E10) when fixed releases appear; evaluate SeaweedFS 4.55 when its image is published | Audit C |
| L6 | Apply the non-breaking dev dependency update for E1 (`minimatch` via typescript-eslint) | E1 |

## Phase 9.4 update (2026-11-23)

* **Status: no blocker resolved.** S1–S14 are still BLOCKED; each needs an external party.
* **New blocker S0:** the working tree (all Phase 9–9.4 work) is uncommitted, and HEAD `7e31e75` predates it. A
  deployment needs an approved commit and push first.
* **Done locally this phase:**
  * env templates completed (S1);
  * preflight refuses development secrets, or the other environment's secrets, being reused (S1);
  * new read-only `scripts/deployment/host_check.sh` (S11, S13);
  * proxy verified in `internal` TLS mode, 19/19 (S11).
* **Details:** [phase9-4-staging-audit.md](phase9-4-staging-audit.md) and
  [phase9-4-staging-readiness-report.md](phase9-4-staging-readiness-report.md).
