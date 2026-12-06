# Phase 9 — Deployment guide

How to run HealthMax in development, test, staging and production. It covers secrets and rotation, and day-2
operations. Architecture: docs/phase9-production-architecture.md.

> **HealthMax is not production-ready for real patient data.** See docs/phase9-production-readiness-report.md.
> It is not clinically validated and makes no regulatory-compliance claim. Use synthetic data in every environment
> until the blockers in that report are closed.

## 1. Environments

| Environment | How it runs | Configuration | Data |
|---|---|---|---|
| development | `docker compose up -d` (or the backend and frontend on the host) | `.env` from `.env.example` | synthetic |
| test | `docker compose --profile test run --rm backend-test pytest`; Playwright against the dev stack; CI | generated per run | synthetic, created by tests |
| staging | base and production overlay, with the staging env file | `infrastructure/env/staging.env` from `staging.env.example`, **with its own secrets** | synthetic only |
| production | base and production overlay, with the production env file | `infrastructure/env/production.env` from `production.env.example` | real data only after the readiness blockers are closed |

`ENVIRONMENT=staging|production` switches on strict validation. The API **refuses to start** and names the
offending settings (never their values) if any of these hold:
* `DEBUG` is on;
* cookies are not secure;
* `*` appears in `CORS_ORIGINS` or `ALLOWED_HOSTS`;
* `REDIS_URL` is missing;
* `METRICS_TOKEN` is missing or short;
* S3 credentials are missing;
* `REQUIRE_VERIFIED_PROFESSIONALS` is false;
* any secret still contains a template value (`change-this`, `example`, …);
* the database login is a PostgreSQL superuser.

## 2. Secrets

| Secret | Used by | Never given to |
|---|---|---|
| `POSTGRES_PASSWORD` (bootstrap superuser) | `db`, `db-roles` job, backups (local socket) | API, migrate, frontend |
| `POSTGRES_OWNER_PASSWORD` (`healthmax_owner`) | `migrate` job | API, frontend |
| `POSTGRES_APP_PASSWORD` (`healthmax_app`) | API (inside `DATABASE_URL`) | frontend |
| `JWT_SECRET_KEY` | API | migrate (overridden), frontend |
| `REDIS_PASSWORD` | API, Redis | frontend |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (identity `healthmax-app`: objects in the HealthMax bucket only) | API, object store, storage-init (verification) | frontend |
| `S3_ADMIN_ACCESS_KEY_ID`, `S3_ADMIN_SECRET_ACCESS_KEY` (identity `healthmax-admin`) | object store, `storage-init` job only | API, migrate (blanked), frontend |
| `ALERT_SMTP_PASSWORD` | Alertmanager (tmpfs file) | everything else |
| `BACKUP_S3_*` (separate backup account) | `scripts/backup/offsite.py` on the backup host, from `infrastructure/backup/backup-offsite.env` | the application stack |
| age **private** keys | **offline media only** (backup host holds public keys) | every host, CI, repository |
| `METRICS_TOKEN` | API, Prometheus (tmpfs file) | frontend |
| `GRAFANA_ADMIN_PASSWORD` | Grafana | API |

Rules:
* **The frontend has no secrets.** Only `NEXT_PUBLIC_*` values reach the browser, and none are secret. CI fails if
  server setting names appear in the built client assets; the current build was checked clean.
* Env files are git-ignored (`*.env`, `.env.*`). Only `*.example` templates with placeholders are committed.
  Generate values with `python -c "import secrets; print(secrets.token_hex(32))"`. Hex keeps them safe inside URLs.
* Logs redact secret-named fields and credentials inside URLs. The backup and restore scripts redact `.env` values
  from their error output.
* Production secrets belong in a secret manager. Write the env file at deploy time with mode `0600`, owned by the
  deploy user. Staging and production never share secrets.

### Rotation

Rotate on a schedule (suggested every 90 days), and **immediately** if a secret may have leaked, on staff changes,
or after an incident. All commands run on the host from the deployment directory with the env file updated first.

| Secret | Procedure | Effect |
|---|---|---|
| `POSTGRES_APP_PASSWORD` | Update the env file; `compose run --rm db-roles` (sets the new password); `compose up -d backend` | API restart only (seconds) |
| `POSTGRES_OWNER_PASSWORD` | Update; `compose run --rm db-roles` | None until the next migration |
| `POSTGRES_PASSWORD` (superuser) | `compose exec db psql -U healthmax -c "\password healthmax"`, then update the env file | Backups use the local socket, so no effect |
| `JWT_SECRET_KEY` | Update; `compose up -d backend` | Existing access tokens (15 min) become invalid at once. Stored refresh sessions are not keyed by this secret: after a suspected leak, also revoke all sessions (delete the rows in `refresh_tokens` as the superuser; everyone signs in again). |
| `REDIS_PASSWORD` | Update; `compose up -d redis backend` | Rate-limit counters reset |
| `S3_*` | Update; `compose up -d objectstore backend` (SeaweedFS reads the identity at start) | Presigned links issued earlier stop working (they expire within 300 s anyway) |
| `METRICS_TOKEN` | Update; `compose up -d backend prometheus` | Gap of one scrape |
| `S3_ADMIN_*` | Update; `compose up -d objectstore` then `compose run --rm storage-init` | None for users |
| `ALERT_SMTP_PASSWORD` | Update; `compose --profile monitoring up -d alertmanager` | None |
| `BACKUP_S3_*` | Rotate at the provider; update `backup-offsite.env`; run `offsite.py --latest` to verify | None |
| age keys | See docs/phase9-backup-restore.md, "Encryption keys" (planned and compromise rotation) | Old private keys are kept until their archives expire |
| ACME account / TLS keys | Managed by Caddy in the `caddydata` volume; delete it to force re-issue | |

After any rotation, check `/readyz` and the Prometheus targets page, and record the date in the operations log.

## 3. First production (or staging) install

Prerequisites on the host:
* Docker Engine 24+ with Compose v2.24+ (needed for `!reset`);
* a DNS A/AAAA record for `PUBLIC_HOSTNAME`, plus `files.<PUBLIC_HOSTNAME>` for document downloads;
* ports 80/443 open;
* encrypted disks (residual risk P7-13);
* the GPU host running Ollama with the model pulled.

```bash
git clone <repo> /opt/healthmax && cd /opt/healthmax
cp infrastructure/env/production.env.example infrastructure/env/production.env
chmod 600 infrastructure/env/production.env
# fill every value from the secret manager; set PUBLIC_HOSTNAME, CORS_ORIGINS=https://<PUBLIC_HOSTNAME>, LLM_BASE_URL
C="docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file infrastructure/env/production.env"
$C build                    # or let deploy-production.yml provide HEALTHMAX_BACKEND_IMAGE / HEALTHMAX_FRONTEND_IMAGE
$C up -d --wait             # db -> db-roles -> migrate -> backend -> frontend -> proxy
$C exec backend python -m app.cli create-admin --email <admin> --name "Site Admin"   # password from prompt or env
$C --profile monitoring up -d
python3 scripts/backup/backup.py && python3 scripts/restore/drill.py     # prove backup AND restore on day one
```

Then schedule the daily backup (docs/phase9-backup-restore.md) and connect an approved alert channel in
`infrastructure/monitoring/alertmanager/alertmanager.yml`.

### Object-store credential migration (least-privilege identities) and rollback

Before 2026-11-18 a single identity with `Admin` rights was used by the API. Now:
* `healthmax-app` (the existing `S3_ACCESS_KEY_ID`/`S3_SECRET_ACCESS_KEY`) may only read, write, list and tag
  objects in `S3_BUCKET`;
* the new `healthmax-admin` identity (`S3_ADMIN_*`) is used only by the one-shot `storage-init` job.

Migration (done and verified on the dev stack):
1. Add `S3_ADMIN_ACCESS_KEY_ID` and `S3_ADMIN_SECRET_ACCESS_KEY` to the env file: new random values, different
   from the application key. The object store refuses to start if they are equal.
2. Run `compose up -d`. The store restarts with both identities, `storage-init` verifies the bucket and least
   privilege, and the API starts after it. The application key does not change, so no API configuration changes.
3. Check:
   * `compose logs storage-init` shows "authentication enforced; application identity limited…";
   * `/readyz` storage is ok;
   * a document upload and download work.

Rollback (if a provider or older store cannot enforce bucket-scoped actions):
1. Restore the previous `objectstore` command from version control: one identity with
   `"actions":["Admin","Read","Write","List","Tagging"]`.
2. Remove the `storage-init` dependency from `backend`.
3. Run `compose up -d objectstore backend`.

No data moves in either direction; only the identity file changes. The application keeps working because
`ensure_bucket` falls back to creating the bucket when its identity may do so.
Upgrading an object-store volume created before Phase 9: the store now runs as uid 1000. Stop it, then run`n`docker run --rm -v <project>_objectdata:/data --entrypoint chown chrislusf/seaweedfs:4.53 -R 1000:1000 /data`. This changes ownership only; verify the files afterwards against the latest backup (`objects.py verify`).

Upgrading a database created before Phase 9: the `db-roles` job transfers ownership of the existing tables from
the superuser to `healthmax_owner` without touching data. This was done and verified on the development database:
34 tables, the app ran as `healthmax_app`, and the e2e tests passed.

## 4a. Staging / production preflight (Phase 9.1) — run before every deployment request

```bash
python scripts/deployment/preflight.py --environment staging            # or production; --json for machines
python scripts/deployment/test_preflight.py                             # self-test with synthetic fixtures
```

The preflight checks these areas:
* the env file (values present, not placeholders, long enough, distinct, URL-safe; strict flags; hosts, CORS, TLS
  mode);
* age recipients and the off-host config (local rules only);
* SMTP settings;
* images and the single migration head;
* proxy rules and health checks;
* alert rules;
* the Compose rendering of base plus production overlay;
* the GitHub workflow gates.

It prints names and findings, **never values**. It never deploys, uploads, sends e-mail, migrates, or contacts
remote hosts, registries, SMTP servers or GitHub.

Exit codes:
* 0: nothing FAIL or BLOCKED;
* 1: FAIL (fix the configuration);
* 2: BLOCKED (missing inputs or administrator action).

Today it reports 23 PASS and 7 BLOCKED for both environments; see docs/phase9-1-staging-readiness-report.md.

Phase 9.1 configuration changes to know about:
* **Object-store health check:** the store is healthy only if anonymous S3 requests are refused (403). A store that
  stops enforcing authentication turns unhealthy, and the API does not start against it
  (docs/phase9-1-storage-security.md).
* **Grafana:** 15 unused bundled plugins are disabled (`GF_PLUGINS_DISABLE_PLUGINS`). Do not re-enable them unless
  a datasource is needed and its plugin has been re-scanned (docs/phase9-1-grafana-security.md).
* **Alert e-mail:** sender and recipients must be valid addresses, and the smarthost must be `host:port`.
* **Deploy workflow:** `DEPLOY_DIR` must be an absolute path of `[A-Za-z0-9._/-]`.
## 4. Releases (CI/CD)

1. `ci.yml` runs on every PR and push. It pins actions by SHA and is read-only, and it never deploys.
2. **Staging**: *Actions → Deploy to staging → Run workflow* with the full commit SHA. The workflow:
   1. verifies the SHA is on `main` and passed CI;
   2. builds the images, applies the Trivy gate, generates the SBOM and pushes `ghcr.io/<owner>/healthmax-*:<sha>`;
   3. over SSH to the staging host: takes a backup, pulls, runs `up --wait`, checks readiness;
   4. runs a public smoke test.
3. **Production**: *Deploy to production* with the same SHA and the text `deploy to production`. In addition to
   the staging checks, it requires a successful staging deployment of that SHA and waits for the **required
   reviewers** of the `production` environment.

One-time GitHub setup (not done, because it needs repository admin and the hosts):
* environments `staging` and `production`;
* production with required reviewers and the deployment branch `main`;
* environment secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` (a deploy-only key), `DEPLOY_KNOWN_HOSTS`;
* variables `DEPLOY_DIR` and `PUBLIC_URL`;
* GHCR package visibility kept **private**.

### Image signing and verification (Phase 9.2)

| Stage | What happens |
|---|---|
| Build (deploy-reusable.yml, `build` job, `id-token: write`) | Push; resolve each image's **digest**; `cosign sign` (keyless, Sigstore, public transparency log); `cosign attest --type cyclonedx` (Trivy SBOM); `cosign attest --type slsaprovenance1` (repository, commit and run URL). Pinned: cosign-installer `756fe2d…` (v4.1.3), cosign v3.1.4. |
| Verify (`deploy` job, **before any host contact**, no signing permission) | `scripts/deployment/verify_image.py`: refuses tags; checks the signature **and** both attestations. The accepted signer must be `.github/workflows/deploy-reusable.yml@refs/heads/main` of this repository, issued by GitHub's OIDC issuer. The signed payload and each attestation subject must name exactly the image digest. Any failure: exit 1, no deploy. |
| Host | Pulls the verified `repo@sha256:…` references; tags are never used. The pre-deploy backup is **encrypted** (`--encrypt`), so a host without `BACKUP_AGE_RECIPIENTS_FILE` stops the deploy. |
| Local proof | `python scripts/deployment/test_image_signing.py` (isolated registry, disposable test key): 7/7, covering valid, tag, unsigned, wrong key, missing SBOM, moved tag and offline-without-key. Also run in CI (ops job). |

The keyless path can only run on GitHub and has **not** been executed yet.

### Rollback

* Application only (no migration in the release): re-run the deploy workflow with the previous good SHA. Images are
  immutable per SHA.
* Release that migrated the schema: migrations are designed to be additive. Run the previous SHA if it is
  compatible. Otherwise, restore the pre-deploy backup that the workflow took, using the cut-over procedure in
  docs/phase9-backup-restore.md. **Never** run `alembic downgrade` on production without a verified backup and a
  reviewed plan: downgrades can drop columns.

## 5. Staging rehearsal on one machine (what Phase 9 verified)

```powershell
# generated secrets in a file OUTSIDE the repository; TLS_MODE=internal; PROXY_HTTP_PORT=8080; PROXY_HTTPS_PORT=8443
docker compose -p healthmax-staging -f docker-compose.yml -f docker-compose.prod.yml --env-file <staging.env> up -d
# ... checks (docs/phase9-production-readiness-report.md, "Evidence") ...
docker compose -p healthmax-staging -f docker-compose.yml -f docker-compose.prod.yml --env-file <staging.env> down -v
```

## 6. Day-2 operations

| Task | Command / place |
|---|---|
| Health | `curl -s localhost:8000/readyz` inside the backend container; Prometheus targets; Grafana *HealthMax Operations* |
| Logs | `compose logs --since 1h backend`. These are JSON lines; follow one request by `request_id`. They never contain bodies, query strings or health values. |
| Alerts and runbooks | docs/phase9-observability.md |
| Backup / restore / drill | docs/phase9-backup-restore.md |
| Graceful restart | `compose restart backend`: uvicorn drains for up to 20 s, queued background jobs are re-queued at start |
| E-mail alerts | Set `ALERT_EMAIL_TO`, `ALERT_EMAIL_FROM`, `ALERT_SMTP_SMARTHOST`, `ALERT_SMTP_USERNAME`, `ALERT_SMTP_PASSWORD` in the env file; `compose --profile monitoring up -d alertmanager`; the log line shows the recipient count (docs/phase9-observability.md, "Alert delivery") |
| Ops dashboard | `compose --profile monitoring --profile grafana up -d`; SSH tunnel to 127.0.0.1:3002; sign in as `admin` with `GRAFANA_ADMIN_PASSWORD` |
| Encrypted backup + off-host copy | `backup.py --encrypt` then `offsite.py --latest --config infrastructure/backup/backup-offsite.env` (docs/phase9-backup-restore.md) |
| Image updates | Monthly: re-pin digests, rebuild, run CI including Trivy, deploy through staging (docs/supply-chain.md) |
| Load re-test | docs/phase9-performance-report.md, "Reproduce" |
