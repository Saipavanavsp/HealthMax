# HealthMax - Staging prerequisites (Phase 11), 2026-11-26

Status: **Blocked - owner.** Nothing has been purchased, created or configured outside the repository. The
item-by-item operator checklist with verification commands is `docs/staging-prerequisites-checklist.md` (S0-S14);
this page adds the secret inventory, the split between what the owner must provide and what is automated, and a cost
template.

## 1. What exists in the repository (ready)

| Material | Location | Checked 2026-11-26 |
|---|---|---|
| Staging and production env templates (placeholders only) | `infrastructure/env/staging.env.example`, `production.env.example` | Every secret field is a placeholder or empty (names checked, values never printed); new `SEAWEEDFS_VOLUME_MAX` / capacity thresholds added |
| Local env template | `.env.example` | placeholders |
| Production overlay (no host ports, TLS proxy, logging) | `docker-compose.prod.yml` | `docker compose ... config --quiet` passes (CI-equivalent) |
| Deployment preflight (refuses missing/placeholder/reused secrets, plaintext SMTP, missing encryption evidence) | `scripts/deployment/preflight.py` + self-test | CI green on `6c48772` |
| Reusable deploy workflow with signed images, staging/production wrappers | `.github/workflows/deploy-*.yml` | reviewed (docs/staging-deployment-preparation.md); **never run against a host** |
| Deployment, rollback, DR, backup/restore, incident runbooks | `docs/healthmax-deployment-runbook.md`, `docs/healthmax-disaster-recovery-runbook.md`, `docs/phase9-backup-restore.md`, `docs/healthmax-incident-response.md` | present |
| Server hardening, firewall, DNS/TLS steps | `docs/staging-prerequisites-checklist.md` items 10-11, `docs/phase9-4-network-security.md` | present |

## 2. What the owner must provide (cannot be automated or invented)

| # | Resource | Why | Paid? |
|---|---|---|---|
| O1 | Linux host for staging (size: docs/phase9-production-architecture.md; disk per decision B) | Runs the stack | Yes |
| O2 | Domain + DNS records for `PUBLIC_HOSTNAME` and `files.PUBLIC_HOSTNAME` | TLS (ACME) and links in e-mails | Usually |
| O3 | Transactional SMTP provider, sender domain with SPF/DKIM/DMARC, **approved test recipient** | Verification, reset, e-mail change, alerts | Usually |
| O4 | Off-host backup storage with versioning + object lock, backup-only credentials (no delete) | Backups survive host loss | Yes |
| O5 | Two backup-key custodians (age key pairs generated offline by them) | Encrypted backups need two independent recipients | No |
| O6 | GitHub `staging`/`production` environments, scoped secrets, reviewers (repository admin) | Deployment workflow | Possibly (plan) |
| O7 | Deployment identity: non-root user, SSH key, known_hosts | Workflow access | No |
| O8 | Encrypted volumes or managed services + written evidence | P7-13; preflight blocks without it | Depends |
| O9 | Named people: operator, incident lead, security reviewer, privacy contact | Runbooks need owners | No |
| O10 | Written approvals: staging go-ahead; the external backup test; any real e-mail send | Safety rules | No |

## 3. Secret and configuration inventory (names only)

Generated **per environment**, stored in a secret manager, never in Git or chat. "Gen" = how to create it.

| Name | Purpose | Gen / source | Holder |
|---|---|---|---|
| `POSTGRES_PASSWORD` | Bootstrap superuser (roles job and backups only) | random 32 bytes hex | operator |
| `POSTGRES_OWNER_PASSWORD` | Migration/owner role | random | operator |
| `POSTGRES_APP_PASSWORD` | Runtime role (DML only) | random | operator |
| `REDIS_PASSWORD` | Redis auth | random | operator |
| `JWT_SECRET_KEY` | Access-token signing | random >= 32 bytes | operator |
| `METRICS_TOKEN` | Prometheus scrape of `/metrics` | random | operator |
| `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY` | App object-store identity (bucket-scoped) | random alphanumeric (P93-14) | operator |
| `S3_ADMIN_ACCESS_KEY_ID` / `S3_ADMIN_SECRET_ACCESS_KEY` | storage-init only | random alphanumeric, different from the app key | operator |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM` | Account e-mail | provider | owner/operator |
| `ALERT_SMTP_*`, `ALERT_EMAIL_FROM`, `ALERT_EMAIL_TO` | Alert delivery | provider | operator |
| `GRAFANA_ADMIN_PASSWORD` | Grafana (optional profile) | random | operator |
| `BACKUP_AGE_RECIPIENTS_FILE` | Two age **public** keys | custodians | custodians |
| `BACKUP_S3_*` (off-host) | Backup-only identity (no delete) | backup provider | operator |
| `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_HOST`, `DEPLOY_USER` | GitHub environment secrets | operator | repo admin |
| `PUBLIC_HOSTNAME`, `TLS_MODE`, `ALLOWED_HOSTS`, `CORS_ORIGINS`, `TRUSTED_PROXY_HOPS` | Network config (not secret) | DNS | operator |
| `ENCRYPTION_AT_REST_EVIDENCE` | Reference to recorded evidence (not secret) | operator | operator |
| `SEAWEEDFS_VOLUME_MAX`, `OBJECTSTORE_CAPACITY_WARNING/CRITICAL` | Storage budget (decision B) | owner decision | owner |
| `LLM_PROVIDER`, `LLM_EXTERNAL_PROCESSING_APPROVED`, `AGENT_EXTERNAL_RESEARCH_APPROVED`, `LANGSMITH_TRACING_APPROVED` | Data-flow approvals (default off) | owner + privacy review | owner |

## 4. What is automated once access exists

Preflight (`preflight.py --environment staging`), image build/sign/verify, migration as the owner role, runtime
role preparation, storage-init with least-privilege verification, readiness checks, smoke test, backup + off-host
upload + verification, capacity check, alert rules. The deploy workflow runs these in order and stops on failure.

## 5. Checklists

* **DNS/TLS:** A/AAAA records for both host names -> host IP; `TLS_MODE=acme`; ports 80/443 open for issuance; verify
  HSTS, redirect, certificate chain with the smoke test; `files.` host serves presigned downloads only.
* **Server hardening:** non-root deploy user; SSH key-only, no root login, restricted source; automatic security
  updates; Docker from the vendor repository; time sync; disk encryption or encrypted volumes (O8); log rotation
  (overlay sets JSON logging limits).
* **Firewall:** inbound 22 (deploy source only), 80, 443; everything else closed; no database, Redis, object-store,
  Prometheus or Grafana port exposed (the overlay removes host ports; verify with an external port scan).
* **Backups:** daily `backup.py --encrypt` + `offsite.py --latest`; retention per runbook; restore drill with each
  custodian key separately; alerts `HealthMaxBackupMissing`/`OffsiteBackupStale`.
* **Restore procedure:** `docs/phase9-backup-restore.md` (isolated restore, row counts, checksums).
* **Preflight instructions:** fill the env file from the secret manager -> `python scripts/deployment/preflight.py
  --environment staging --env-file <file>` -> 0 FAIL; BLOCKED only for items the owner has not supplied.

## 6. Cost estimate template (fill in with quotes; no prices are assumed)

| Item | Provider (owner's choice) | Monthly | One-off | Notes |
|---|---|---|---|---|
| Staging host (vCPU / RAM / disk) | | | | disk per decision B |
| Domain + DNS | | | | |
| SMTP provider | | | | volume: verification + reset + alerts |
| Off-host backup storage with object lock | | | | retention 35 days suggested |
| Managed PostgreSQL/Redis (production HA, optional for staging) | | | | |
| Managed edge / load balancer (if decision C = D) | | | | |
| GitHub plan (if branch protection on a private repo) | | | | PR1-04 |
| External reviews (V-01-V-05) | | | | quotes per scope |
