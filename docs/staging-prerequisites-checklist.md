# Staging prerequisites checklist (Phase 11)

Prepared 2026-11-25. **Status: NOT READY - every item below that needs an account, a key, a host, a provider or an
approval is BLOCKED and requires the owner or an operator.** Nothing here has been created, purchased, contacted or
deployed. Item numbers map to the tracker's blockers (S0-S14, [healthmax-master-completion-tracker.md](healthmax-master-completion-tracker.md)).

How to check progress at any time (read-only; deploys, uploads and sends nothing):

```
python scripts/deployment/preflight.py --environment staging --env-file /secure/staging.env --deploy-dir /opt/healthmax
```

Exit 0 = ready for the deploy workflow; 1 = a FAIL to fix; 2 = BLOCKED items remain. Statuses are never relaxed to
pass: WARNING means a human must confirm evidence.

| # | Prerequisite | Who | What to supply / do | How it is verified | Template / tool | Status |
|---|---|---|---|---|---|---|
| 1 | Secret manager and staging env file (S1) | Operator | Generate every secret for staging only (`python -c "import secrets; print(secrets.token_hex(32))"`), store in the secret manager, render the env file on the host (`chmod 600`) | Preflight "Configuration": lengths, placeholders, distinct values, no reuse from `.env` or production | `infrastructure/env/staging.env.example` | **BLOCKED (owner/operator)** |
| 2 | Two age public keys, two-custodian ceremony (S2) | Two key custodians | Each runs `age-keygen` offline, keeps the private key on encrypted offline media at separate sites, hands over only the `age1...` public key; record the ceremony | Preflight "age recipients file": two distinct public keys, no private key | `infrastructure/backup/age-recipients.example`, [phase9-backup-restore.md](phase9-backup-restore.md) | **BLOCKED (custodians)** |
| 3 | Off-host backup storage (S3) | Owner (paid) + operator | Bucket at a separate provider/account from the app store | Preflight "off-host destination (local checks)" | `infrastructure/backup/backup-offsite.env.example` | **BLOCKED (paid service)** |
| 4 | Object lock / immutability (S3) | Operator | Enable versioning + object lock with default retention (e.g. 35 days, compliance mode) | `offsite.py` verifies versioning, lock and retention **before** uploading (needs written approval to contact the bucket) | `scripts/backup/offsite.py` | **BLOCKED** |
| 5 | Backup-only credentials (S4) | Operator | Identity with put/get/list only, **no delete**, scoped to the bucket | `offsite.py`; the approved external test (S5) shows delete is refused | same | **BLOCKED** |
| 6 | Backup schedule and retention (S6) | Operator | Daily `backup.py --encrypt` + `offsite.py --latest`; local retention per runbook | Scheduler entry recorded; alert `HealthMaxBackupMissing` stays quiet | [healthmax-operations-runbook.md](healthmax-operations-runbook.md) | **BLOCKED** |
| 7 | SMTP provider and approved test recipient (S7, S8) | Owner + operator | Transactional provider with SPF/DKIM/DMARC for the sender domain; credentials for **alerts** (`ALERT_*`) and **account e-mail** (`SMTP_*`, `MAIL_FROM`, P7-10); written approval naming one test recipient | Preflight "Alert e-mail" and "Account e-mail"; real delivery stays BLOCKED until approved | env template; [email-verification-and-password-reset.md](email-verification-and-password-reset.md) | **BLOCKED (provider, approval)** |
| 8 | GitHub `staging` and `production` environments (S9) | Repository administrator | Create both environments; production needs ≥ 2 required reviewers and the `main` branch rule | Deploy job's preflight; settings recorded | [phase9-github-environments.md](phase9-github-environments.md) | **BLOCKED (admin)** |
| 9 | Scoped deployment secrets (S10) | Repository administrator | Environment-scoped secrets (`DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_HOST`, `DEPLOY_USER`) and variables `DEPLOY_DIR`, `PUBLIC_URL`; never repository-wide | Deploy job checks presence before contacting the host | same | **BLOCKED (admin)** |
| 10 | Deployment host and directory (S11) | Owner (paid) + operator | Linux host, Docker, non-root deploy user with access only to `DEPLOY_DIR`, SSH key-only | `scripts/deployment/host_check.sh` (no FAIL); preflight `--deploy-dir` | [healthmax-deployment-runbook.md](healthmax-deployment-runbook.md) | **BLOCKED (paid host)** |
| 11 | Firewall and DNS (S11) | Operator | Inbound 22 (restricted to the deploy source), 80, 443 only; A/AAAA records for `PUBLIC_HOSTNAME` and `files.PUBLIC_HOSTNAME` | `host_check.sh`; external port check | [phase9-4-network-security.md](phase9-4-network-security.md) | **BLOCKED** |
| 12 | TLS certificates | Automatic once DNS resolves | `TLS_MODE=acme`; Caddy obtains publicly trusted certificates. `internal` is for rehearsals only | Preflight `TLS_MODE`; HTTPS + HSTS checked after deploy | `infrastructure/proxy/Caddyfile` | **BLOCKED (DNS)** |
| 13 | Encryption at rest (S13, P7-13) | Operator / provider | Encrypted volumes or managed services (see the encryption document); set `ENCRYPTION_AT_REST_EVIDENCE` to the recorded evidence | Preflight "Encryption at rest": BLOCKED without evidence, WARNING (reviewer confirms) with it - never PASS | [phase9-4-encryption-at-rest.md](phase9-4-encryption-at-rest.md) | **BLOCKED** |
| 14 | Production reviewers and approval gates (S9, S12) | Owner + administrator | Two named production reviewers; typed confirmation in `deploy-production.yml`; same commit must be live on staging first | Workflow static checks in preflight "GitHub deployment" (PASS today); settings record | `deploy-production.yml` | **BLOCKED (admin; plan: branch rules return HTTP 403 on this private repository's plan, PR1-04)** |
| 15 | Restore testing (S5) | Owner (written approval) + custodians | Authorized 8-step external backup test: upload, re-download, restore with each key separately, delete refused | Recorded in the backup document | `scripts/restore/restore.py`, `scripts/restore/drill.py` (isolated restore drill already verified locally) | **BLOCKED + GATE** |
| 16 | Monitoring, alert delivery, incident response | Operator + owner | Alertmanager e-mail configured (item 7); one approved test alert; on-call named; incident runbook reviewed | Delivered and resolved test alert with TLS headers; runbook sign-off | [phase9-observability.md](phase9-observability.md), [healthmax-operations-runbook.md](healthmax-operations-runbook.md), [healthmax-disaster-recovery-runbook.md](healthmax-disaster-recovery-runbook.md) | **BLOCKED** |
| 17 | Owner decisions for staging | Owner | Merge PR #1 (S0) after a green CI run on the final commit; decide whether staging is publicly reachable (E10 only blocks production) | PR merged; `main` CI green | [decisions/E10-proxy-go-jose-decision-record.md](decisions/E10-proxy-go-jose-decision-record.md) | **GATE** |

## What was prepared in this pass (code-owned, local)

* Env templates list the account e-mail settings (`SMTP_*`, `MAIL_FROM`) and `ENCRYPTION_AT_REST_EVIDENCE`.
* The production overlay forces `REQUIRE_EMAIL_VERIFICATION=true`, `MAIL_BACKEND=smtp`, `APP_PUBLIC_URL=https://...`.
* Preflight: new sections "Account e-mail" and "Encryption at rest"; `SMTP_PASSWORD` added to the
  no-reuse-across-environments check. `scripts/deployment/test_preflight.py` covers complete, misconfigured and
  missing values (synthetic fixtures only).
* The API refuses to start in staging/production without verified-e-mail enforcement and a TLS SMTP provider.

No credential, key, host, bucket or provider was created or invented; all external values are placeholders.
