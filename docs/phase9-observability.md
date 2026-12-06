# Phase 9 — Observability, alerting and runbooks

Operational telemetry for the people who run HealthMax. It is separate from the patient-facing dashboards and
carries **no patient or health information**.

## Summary

| Capability | Implementation | Verified |
|---|---|---|
| Structured JSON logs | structlog (`LOG_JSON=true`). Every line has `timestamp`, `level`, `service`, `environment`. Request lines add `request_id`, `route` (template), `path` (no query string), `status`, `duration_ms` and `error_category`. `trace_id` is added when an OpenTelemetry span is active. | Unit tests (`test_phase9_reliability.py`), live container logs |
| Redaction | Keys `password`, `token`, `secret`, `authorization`, `cookie`, … and any `*_password`, `*_secret`, `*_token`, `*api_key`. Credentials inside URLs (`scheme://user:pw@host` → `scheme://[REDACTED]@host`). Request bodies, query strings and document text are never logged. Noisy libraries are pinned to WARNING. | Unit test |
| Metrics | `GET /metrics` in Prometheus text format (`app/core/metrics.py`, no new dependency). Bearer `METRICS_TOKEN` is required (mandatory in staging/production). | Unit tests; Prometheus scraping the live API |
| Liveness / readiness | `/healthz` (process up). `/readyz` probes database, Redis, storage, model checksums and agent checkpoints **concurrently with a 3 s hard deadline**. | Live outage test: object store stopped, `/readyz` answered 503 in 3.0 s with `storage: error: Timeout` (was over 8 s before the fix) |
| Alert rules | 16 rules in `infrastructure/monitoring/prometheus/rules/healthmax-alerts.yml` (incl. `HealthMaxOffsiteBackupStale`) | `promtool check rules` (16 rules), `promtool test rules` (all pass; a mutated expectation fails as it should), plus a live end-to-end alert |
| Alert delivery | Alertmanager, **e-mail** receiver rendered from `ALERT_*` settings at start (`render-config.sh`); log-only when no recipient is set. Chat/pager optional. | Local SMTP capture (Mailpit) test: 2 firing and 2 resolved e-mails delivered; content rules passed (operational fields only, no IDs, addresses or health values, plain text); YAML injection refused; both rendered configs pass `amtool`. **No real SMTP server or recipient configured.** |
| Ops dashboard | Grafana 13.2.6, dashboard `HealthMax Operations` (19 panels), provisioned from files, local-only | **Verified 18/18** (see "Grafana verification") |

## Running the monitoring stack

```powershell
# .env must contain METRICS_TOKEN (24+ random characters); the API requires it in staging/production.
docker compose --profile monitoring up -d       # Prometheus 127.0.0.1:9090, Alertmanager 127.0.0.1:9093, node-exporter
# Optional ops dashboard (pulls grafana/grafana:13.2.6, about 0.7 GB). Set GRAFANA_ADMIN_PASSWORD (16+ characters) first:
docker compose --profile monitoring --profile grafana up -d    # Grafana 127.0.0.1:3002
```

All ports bind to `127.0.0.1`. In production, reach them through an SSH tunnel or a VPN. Do not publish them.
The reverse proxy does **not** route `/metrics` (docs/phase9-production-architecture.md).

## Metrics reference

All labels are low-cardinality operational values. Routes are templates such as `/api/v1/documents/{document_id}`,
so identifiers never appear in metric labels; a unit test enforces this.

| Metric | Type | Labels |
|---|---|---|
| `healthmax_http_requests_total` | counter | method, route, status |
| `healthmax_http_request_duration_seconds` | histogram | method, route |
| `healthmax_http_errors_total` | counter | category (`auth`, `validation`, `rate_limited`, `dependency_unavailable`, `timeout`, `server_error`, …) |
| `healthmax_dependency_up` | gauge | dependency (`database`, `redis`, `storage`, `models`, `agent_checkpoints`, `llm`) |
| `healthmax_db_pool_connections` | gauge | state (`size`, `checkedin`, `checkedout`, `overflow`) |
| `healthmax_background_queue_depth` | gauge | kind (`documents`, `agents`) |
| `healthmax_background_jobs_total` / `_duration_seconds` | counter / histogram | kind, outcome |
| `healthmax_ml_inference_duration_seconds` | histogram | model, outcome (`ok`, `timeout`, `error`) |
| `healthmax_ml_model_loads_total` | counter | model, outcome |
| `healthmax_ml_model_info` | gauge | model, version (from checksummed artifact metadata) |
| `healthmax_rag_retrieval_duration_seconds` | histogram | mode |
| `healthmax_llm_call_duration_seconds` / `healthmax_llm_failures_total` | histogram / counter | component, outcome / reason |
| `healthmax_agent_runs_total` / `healthmax_agent_run_duration_seconds` | counter / histogram | status |
| `healthmax_circuit_open_total` | counter | component (agent tools and `rag_llm`) |
| `healthmax_build_info` | gauge | version, environment |
| `healthmax_backup_*` | gauge | from `backups/metrics/healthmax_backup.prom` via the node-exporter textfile collector |

The `llm` dependency is reported in metrics but is deliberately **not** part of readiness. Without the LLM the API
stays up: document answers fall back to verbatim quotes, and a circuit breaker stops every request from waiting for
the model's timeout.

## Verification log (2026-11-17/18, local Docker Desktop)

* Prometheus targets `healthmax-api`, `node` and `prometheus` were all **up**; 7 groups and 15 rules, all healthy.
* Live values were visible for:
  * all six dependencies;
  * model versions `har 20261113T1231Z`, `fall 20261113T1301Z`, `anomaly 20261113T1239Z`;
  * the database pool;
  * backup freshness (0.01 h after a backup run).
* **End-to-end alert**:
  1. With `objectstore` stopped, `healthmax_dependency_up{dependency="storage"}` went to 0.
  2. After 2 minutes **HealthMaxDependencyDown (storage)** was firing in Prometheus and **active in Alertmanager**,
     with the text "HealthMax dependency storage is unavailable … affected features return 503". No patient data.
  3. After restarting the store, the alert resolved.
* Problems found and fixed by the live run:
  1. The backup status file had CRLF line endings, so the textfile collector rejected it and
     `HealthMaxBackupMissing` fired. It is now written with LF.
  2. The disk alert saw a read-only 100 MB WSL2 kernel-headers image as 100% full. Filesystems under 1 GB and
     pseudo filesystems are now ignored, and a promtool test case covers it.
  3. The storage probe inherited the upload client's retries and took over 8 s. As a result, `/metrics` scrapes
     timed out and the outage showed up as a misleading *BackendDown* instead of *DependencyDown(storage)*. Fixed
     with a fast-fail probe client and a 3 s concurrent probe deadline.
  4. The pool `overflow` counter was negative (SQLAlchemy semantics) and is now clamped at 0.

## Grafana verification (2026-11-18)

Run with `docker compose --profile monitoring --profile grafana up -d`. The image was pulled with approval:
about 0.7 GB to download, 1.86 GB unpacked. Results of the scripted check, **18/18 passed**:

| Area | Checks |
|---|---|
| Authentication | No credentials → 401; wrong password → 401; default `admin/admin` rejected; anonymous access off; self sign-up off; admin sign-in works (password from `GRAFANA_ADMIN_PASSWORD`, 16+ characters, required at start) |
| Provisioning | Dashboard `healthmax-operations` present with 19 panels and marked provisioned. Overwriting it through the API is refused (400). The only datasource is the Prometheus one (`uid healthmax-prometheus`), and its health is OK. |
| Metrics ingestion | Every panel query ran through Grafana's datasource proxy: all valid, 18 returned live data. Three were empty because no 5xx, error-category or LLM-failure events had occurred. Every query uses operational metrics only. |
| Persistence | A marker folder created through the API survived a container restart (`grafanadata` volume); the provisioned dashboard was still present. |
| Container security | uid 472, read-only root filesystem (tmpfs `/tmp`, `/var/log/grafana`), `cap_drop: ALL`, `no-new-privileges`, 512 MB limit, health check; port bound to **127.0.0.1:3002** only; not routed by the proxy |
| No patient data | Grafana has no database or API access. Its only datasource is Prometheus, which holds operational metrics (route templates and counts). |
| Vulnerability scan / SBOM | Trivy 0.69.3: 0 CRITICAL, 19 HIGH, all fixable upstream in bundled plugins (E13). CycloneDX SBOM with 1,784 components: `security-reports/phase9/grafana-13.2.6.cdx.json` |

**Finding fixed:** Grafana 13 **downloads plugins from grafana.com at startup** (background pre-install). This
replaced the bundled Prometheus plugin mid-start, so the datasource briefly reported "Plugin not registered". It is
also an unapproved outbound dependency. Fixed with `GF_PLUGINS_PREINSTALL_DISABLED=true` and the plugin admin
disabled: only the bundled, scanned plugins are used.

## Alert delivery (e-mail)

Set these in the deployment env file. Values come from the operator; none are invented here.

| Variable | Meaning |
|---|---|
| `ALERT_EMAIL_TO` | Recipient(s), comma-separated, e.g. the operations on-call list |
| `ALERT_EMAIL_FROM` | Sender address allowed by the SMTP server |
| `ALERT_SMTP_SMARTHOST` | `host:port` (usually 587 with STARTTLS) |
| `ALERT_SMTP_USERNAME`, `ALERT_SMTP_PASSWORD` | SMTP authentication. The password goes to a tmpfs file (`smtp_auth_password_file`), never into the rendered config or logs. |
| `ALERT_SMTP_REQUIRE_TLS` | `true` (default); `false` only for a local test relay |

How it behaves:
* Without `ALERT_EMAIL_TO` the configuration stays **log-only**, and nothing leaves the host. This is the current
  state of the dev stack (verified).
* Values are checked against a strict character set, so they cannot inject YAML.
* The rendered config is validated with `amtool` before Alertmanager starts.
* Each e-mail (template `email.tmpl`, plain text only) contains alert name, severity, component, status, times,
  the rule's summary and description, and the runbook link. Nothing else.
* Critical alerts repeat hourly, others every 4 h. "Resolved" e-mails are sent.

To add chat or a pager later (optional): add a receiver in `render-config.sh` after approval, and keep the same
operational-only content.
## Runbooks

Every alert links here. Alerts never contain patient data. Do not paste logs that contain identifiers into
tickets or chat.

### HealthMaxBackendDown
Prometheus cannot scrape the API.
1. Run `docker compose ps backend` and `docker compose logs --tail 100 backend`.
2. If the container restarts in a loop, look for startup refusals: the configuration validation lists missing or
   placeholder settings by name, and the superuser check refuses to run as a PostgreSQL superuser in staging/production.
3. If the API is up but scrapes fail, check `METRICS_TOKEN` (401 in the Prometheus target page) and `ALLOWED_HOSTS`
   (400 "Invalid host header"). `ALLOWED_HOSTS` must include `backend`, `127.0.0.1` and `localhost`.

### HealthMaxDependencyDown
The `dependency` label names the component.
1. Run `curl -s 127.0.0.1:8000/readyz` from the host or the container. It shows each check (error **type** only).
2. Database: `docker compose ps db`, the db logs, disk space. Redis: `docker compose ps redis`. Storage:
   `docker compose ps objectstore`. Models: a checksum mismatch means the artifacts were altered, so redeploy the image.
   Agent checkpoints: run `python -m app.cli prepare-runtime` via the `migrate` job.
3. The API recovers on its own when the dependency returns (pool pre-ping, checkpoint connection check, fast
   storage probe). No restart is needed.

### HealthMaxLLMUnavailable
Ollama is unreachable, or the configured model is not pulled (`error: ModelNotPulled`).
1. Check `ollama list` on the GPU host and confirm `LLM_MODEL` is present.
2. Users still get quote-only answers. Agent report narratives are unavailable. Nothing unsafe is released.

### HealthMaxHighErrorRate
More than 5% of requests return 5xx.
1. In Grafana, open *Errors by category*. `dependency_unavailable` points to a dependency alert; `server_error`
   points to a bug.
2. Search the logs: `error_category=server_error`. Use `request_id` to follow one request. Logs hold no bodies.

### HealthMaxHighLatency
Interactive p95 above 1 s for 10 minutes. AI answers, streams, uploads, predictions and health checks are excluded.
1. In Grafana, look at *Slowest routes (p95)* and *DB connection pool*.
2. Check host CPU: the local LLM and the API share the machine (docs/phase9-performance-report.md).

### HealthMaxAuthAbuse
At least 50 sign-in, token-refresh or registration requests were refused (401 or 429) in 10 minutes (Phase 9.3).
This is a likely sign of credential stuffing, password guessing or replayed refresh tokens. Per-IP rate limits are
already slowing the traffic.
1. In the admin audit log, filter `action=auth.login` (status `failure`) and `auth.refresh_reuse_detected`. The
   entries hold the account, the client IP and the user agent; the metrics hold none of these.
2. A few IPs: block them at the proxy or firewall. Many IPs on few accounts: tell those users, and consider
   deactivating the accounts (Admin → Users) until they reset their passwords. `auth.refresh_reuse_detected` already
   revoked the whole session family.
3. Record the incident (time, affected accounts, action taken). Do not paste IPs or e-mail addresses into chat.

### HealthMaxAuthorizationProbing
At least 100 API requests were refused with 403 in 10 minutes. A signed-in account is requesting records it may
not access: other patients' ids, or administration endpoints. Authorization refused every one of them; the alert
exists so that someone looks at who is trying.
1. In Grafana, *Errors by category* shows `auth`. Find the routes:
   `topk(5, sum by (route) (increase(healthmax_http_requests_total{status="403"}[10m])))`.
2. In the audit log and the API logs (`status=403`, `request_id`), identify the account. If the requests are not a
   client bug, deactivate the account and revoke its sessions (Admin → Users), then review what it could read.

### HealthMaxDBPoolSaturated
18 or more of the 20 pooled connections are in use.
1. Look for long queries: `SELECT pid, now()-query_start, state FROM pg_stat_activity WHERE datname='healthmax';`.
   `statement_timeout` (60 s) bounds them.
2. Raise `DB_POOL_SIZE` only with matching PostgreSQL `max_connections` and the role `CONNECTION LIMIT` (60).

### HealthMaxBackgroundJobsFailing
1. Search the logs for `documents.job_failed` and `document.processing_failed`. The document status page shows
   the stage that failed.
2. Common causes are storage outages, an embedding model mismatch, or invalid PDFs (these are not retried).

### HealthMaxQueueBacklog
1. Check whether workers are stuck (`DOCUMENT_PROCESSING_TIMEOUT_SECONDS` bounds a job) or the load is simply high.
2. Queued jobs survive restarts: they are re-queued at startup.

### HealthMaxAgentRunsFailing
Workflows ended with `failed`. Safety blocks and declined approvals do **not** count.
1. Use the admin *Agent operations* panel and its trace. Search the logs for `agent.run_failed` (error type only).

### HealthMaxAIFailures
1. The `component` label shows where. For `rag`, check the LLM (see above).
2. Answers degrade to quotes and safety behaviour is unchanged.

### HealthMaxCircuitOpen
The breaker opened after `AGENT_CIRCUIT_FAILURES` consecutive failures. Calls are skipped for
`AGENT_CIRCUIT_COOLDOWN_SECONDS`, then one trial call is made. Fix the underlying dependency; the circuit closes by itself.

### HealthMaxMLInferenceProblems
Timeouts, errors, or a model load failure.
1. Check the `healthmax_ml_model_loads_total{outcome="error"}` logs (`ml.model_load_failed` with the error type).
2. The artifact store verifies a sha256 checksum before loading. A failure there means the artifacts were tampered
   with or corrupted, so redeploy the image. Do not bypass the check.

### HealthMaxDiskSpaceLow
Free space on the database volume, object storage and backups. Prune old backups with `backup.py --keep N` only
after the off-host copy is confirmed.

### HealthMaxObjectStoreCapacityLow
Also `HealthMaxObjectStoreCapacityCritical` and `...CheckStale` (finding SW-1, added 2026-11-26). Source:
`python scripts/backup/storage_capacity.py`, run on the same schedule as the backup (hourly suggested); it writes
`backups/metrics/healthmax_objectstore.prom` and exits 0/1/2 (ok/warning/critical), 3 if the store cannot be read.
1. Run the script by hand: it prints used/free volume slots and the bucket's remaining capacity.
2. More capacity means more volume slots **and** the disk for them: raise `SEAWEEDFS_VOLUME_MAX` in the env file
   (each slot can hold up to 512 MB), confirm free disk for `SEAWEEDFS_VOLUME_MAX x 512 MB` plus backups, then
   `docker compose up -d objectstore` (a restart; existing data is kept). Re-run the script.
3. Never delete objects to make room: documents are user data (retention: docs/privacy.md).
Thresholds: `OBJECTSTORE_CAPACITY_WARNING` (default 0.25) and `OBJECTSTORE_CAPACITY_CRITICAL` (0.10); they are
exported with the values, so the rules need no change.

### HealthMaxBackupMissing
No successful backup in 26 hours, or no backup status at all.
1. Check the scheduler (cron or Task Scheduler) and run `python scripts/backup/backup.py` by hand.

### HealthMaxBackupFailed
The last run failed and its folder is named `*.FAILED`. Read the error the run printed (secrets are redacted), fix
it, and run the backup again.

### HealthMaxOffsiteBackupStale
Off-host copies were configured, but none succeeded in 26 hours. Run `python scripts/backup/offsite.py --latest --config ...`.
The refusal message names the cause: credentials, bucket versioning or lock, checksum, or network.

## Open items

* **E-mail delivery not connected to a real mail server.** It needs the SMTP host, sender, recipients and credentials from the operator (see "Alert delivery").
* **Grafana vulnerabilities (E13).** 19 HIGH findings with upstream fixes in Grafana's bundled plugins (Tempo, `x/net`). They need a Grafana release; re-scan weekly (`security-rescan.yml`).
* **Log shipping/retention.** Container logs stay on the host (Docker json-file, rotated: see the production
  overlay). Shipping them to central storage is not configured.
* **Traces.** OpenTelemetry spans exist for agent runs. They are exported only to a collector you run
  (`OTEL_EXPORTER=otlp`), and none is deployed.
