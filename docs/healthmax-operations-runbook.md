# HealthMax — Operations runbook

Reference for day-to-day operation of a deployed environment. Per-alert steps: docs/phase9-observability.md
("Runbooks"). Status 2026-11-23: procedures written and locally exercised; **no environment is operated yet** and no
on-call owner is named.

## Access

* Only the proxy is public (80/443).
* Grafana (`127.0.0.1:3002`), Prometheus (`:9090`) and Alertmanager (`:9093`) are reached through an SSH tunnel:
  `ssh -L 3002:127.0.0.1:3002 <host>`.
* Never publish another port without binding it to `127.0.0.1`.

## Routine

| Frequency | Task |
|---|---|
| Daily | Check that the backup and off-host copy succeeded (`HealthMaxBackupMissing`, `HealthMaxOffsiteBackupStale` quiet); review firing alerts |
| Weekly | Read the `security-rescan.yml` summary (all severities, OSV Go cross-check); re-pin images with fixed releases (E10, E11, E13, E14) |
| Monthly | Rebuild images uncached to take Debian security updates (E3); review the audit log for `auth.refresh_reuse_detected` and failed sign-ins |
| Quarterly | Restore drill with the **real** keys on the recovery machine; access review of GitHub environments and host accounts |
| Yearly, or on a custodian change | Rotate the age key pairs (two-custodian ceremony) |

## Alerts

* **Groups:** service and dependency, HTTP errors and latency, database pool, workers, AI and ML, disk, backups, and
  (Phase 9.3) `HealthMaxAuthAbuse` and `HealthMaxAuthorizationProbing`.
* **E-mail:** operational content only; TLS required; the password lives in a tmpfs file.
* **Deduplication:** grouped by alert and component; critical alerts repeat hourly, others every 4 h.

## Incidents

1. **Triage:** severity, affected component, whether patient data may be exposed.
2. **Contain:**
   * deactivate an account (Admin → Users; sessions end immediately);
   * block IPs at the proxy or firewall;
   * scale down or stop the affected service.
3. **Preserve evidence:** logs carry request ids, never bodies or tokens; do not paste identifiers into chat.
4. **Recover** with the disaster-recovery runbook if data is affected.
5. **Record** the timeline, impact and actions. Breach notification follows the privacy assessment's procedure
   (still outstanding, 14.5).

## Secrets

* Secrets live only in the secret manager and the host env file (mode 600).
* Rotate each one by generating a new value, updating the env file, `docker compose up -d`, then confirming the
  preflight passes.
* The preflight refuses values shared with development or with the other environment.
