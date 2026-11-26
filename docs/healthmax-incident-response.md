# HealthMax - incident response guide

| | |
|---|---|
| Verified | 2026-11-26 against `phase9-integration` (alert names from `infrastructure/**/healthmax-alerts.yml`, admin and CLI actions from the code) |
| Status | **Prepared, never exercised.** No on-call owner is named, alert delivery is not configured (S7/S8), and the breach-notification procedure depends on the privacy assessment (14.5). Until those exist this is a plan, not a capability |
| Scope | Staging and, later, production. The local demo holds synthetic data only |

## 1. Roles (to be named by the owner before staging)

| Role | Responsibility | Named person |
|---|---|---|
| Incident lead | Decides severity, coordinates, closes the incident | _(unassigned)_ |
| Operator | Runs containment and recovery on the host | _(unassigned)_ |
| Security reviewer | Assesses exposure; advises on disclosure | _(unassigned)_ |
| Privacy contact | Decides on notification duties (jurisdiction from 14.5) | _(unassigned)_ |

## 2. Severity

| Level | Examples | Response target |
|---|---|---|
| SEV1 | Possible exposure of health data or credentials; active attacker; data loss | Start within 1 h; contain first |
| SEV2 | Service down; backups failing; authentication abuse in progress | Start within 4 h |
| SEV3 | Degraded component (LLM, ML, one alert); no data at risk | Next working day |

## 3. Detection sources

Alertmanager rules (delivery not yet configured): `HealthMaxBackendDown`, `HealthMaxDependencyDown`,
`HealthMaxHighErrorRate`, `HealthMaxHighLatency`, **`HealthMaxAuthAbuse`**, **`HealthMaxAuthorizationProbing`**,
`HealthMaxDBPoolSaturated`, `HealthMaxBackgroundJobsFailing`, `HealthMaxQueueBacklog`, `HealthMaxAgentRunsFailing`,
`HealthMaxAIFailures`, `HealthMaxCircuitOpen`, `HealthMaxMLInferenceProblems`, `HealthMaxLLMUnavailable`,
`HealthMaxDiskSpaceLow`, **`HealthMaxBackupMissing`**, **`HealthMaxOffsiteBackupStale`**, **`HealthMaxBackupFailed`**.
Also: the weekly `security-rescan.yml` workflow, Gitleaks in CI, user reports, and the audit log.

## 4. Common steps

1. **Open a record**: time, reporter, the alert or report, initial severity.
2. **Contain** (section 5) before investigating in depth.
3. **Preserve evidence**: copy the relevant container logs and audit-log rows to restricted storage. Logs carry
   request IDs and event names, never request bodies, passwords or tokens. Do not paste personal data into chat or
   tickets.
4. **Eradicate and recover**: [healthmax-disaster-recovery-runbook.md](healthmax-disaster-recovery-runbook.md) for data,
   [healthmax-deployment-runbook.md](healthmax-deployment-runbook.md#rollback) for a bad release.
5. **Notify** only as decided by the privacy contact (section 6).
6. **Review** within 5 working days: timeline, cause, what detected it, fixes, and register updates
   ([residual-risk-register.md](residual-risk-register.md)).

## 5. Playbooks

| Situation | Contain | Then |
|---|---|---|
| **Compromised user account** | Administrator deactivates the account (`PATCH /api/v1/admin/users/{id}`; sessions end immediately) | Review that user's audit-log entries; the user resets the password (all sessions revoked) before reactivation |
| **Credential stuffing / `HealthMaxAuthAbuse`** | Rate limits already apply (10 per 60 s per IP, shared via Redis); block source ranges at the firewall or proxy | Check for successful sign-ins from those sources; force resets for affected accounts |
| **`HealthMaxAuthorizationProbing`** (repeated 403/404 on patient-scoped routes) | Deactivate the probing account | Audit-log review; check whether any 200 responses crossed patients |
| **Leaked secret** (JWT key, database, Redis, storage, SMTP, backup) | Rotate in the secret manager; update the env file; `docker compose up -d`; run the preflight (it refuses reused values) | A rotated `JWT_SECRET_KEY` invalidates all access tokens; check provider logs for use of the leaked value |
| **Leaked backup key or backup file** | Revoke the backup-only credentials; move to a new key (two-custodian ceremony) | Treat as possible data exposure (SEV1) |
| **Malicious upload / prompt injection** | Delete the document (tombstone removes file, text and vectors) | Review agent runs that used it; approvals were required for anything recorded or shared |
| **Unsafe AI output reported** | Set `LLM_PROVIDER=none` to disable generated answers (the rest of the app keeps working) | Add the case to the evaluation set; clinical reviewer assesses |
| **New exploitable vulnerability (e.g. an E10 fix appears, or a new CVE)** | If exploitable at the edge, restrict access at the firewall | Re-pin, rebuild, sign, deploy via the normal workflow; re-scan |
| **Database or Redis down** | `/readyz` returns 503 and the load balancer should stop routing; Redis outage degrades limits to per-replica | Restore the service; leases let other replicas resume background work |
| **Backup failing or stale** | None needed for users | Fix within 24 h; a gap is an RPO breach - record it |

## 6. Notification

HealthMax does not yet have a legal assessment (14.5), so notification duties (to users, regulators or partners) are
**not defined**. For any SEV1 involving possible personal-data exposure: stop, preserve evidence, and involve the
privacy contact before any external statement. With synthetic data only, no notification duty is expected, but the
incident must still be recorded.

## 7. Exercise before production

A tabletop of at least the "leaked secret" and "compromised account" playbooks on staging, with timings recorded, is
part of precondition 16 in [production-release-checklist.md](production-release-checklist.md) ("Incident response and`nrollback rehearsed").
