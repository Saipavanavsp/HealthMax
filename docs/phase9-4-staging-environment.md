# Phase 9.4 — Staging environment configuration (Stage 2)

Date: 2026-11-23. Status: **configuration rules implemented and verified locally; the real staging env file is
BLOCKED (S1)**. No credentials were created, and no development secret was reused.

## 1. Environment separation (as implemented)

| Environment | Configuration source | Validation | Data |
|---|---|---|---|
| Local development | repository-root `.env` (git-ignored), from `.env.example` | Rejects only known-insecure JWT secrets | Synthetic |
| Automated tests | `backend/app/tests/conftest.py` sets its own values (SQLite or `TEST_DATABASE_URL`); CI writes throwaway values | Test fixtures | Synthetic |
| **Staging** | `infrastructure/env/staging.env` on the staging host (git-ignored), from `infrastructure/env/staging.env.example` | **Strict** (`ENVIRONMENT=staging`): API startup validation **and** the preflight | Synthetic only |
| Production | `infrastructure/env/production.env` on the production host | Same strict rules; separate host, secrets and reviewers | None yet (not approved) |

**Template location.** The staging template is `infrastructure/env/staging.env.example`, not a root
`.env.staging.example`. The preflight, Compose (`--env-file`), the deploy workflow and the deployment guide all use
that path. A second copy would drift from it, so none was added. This phase completed it with the variables it was
missing: `TLS_MODE`, `FILES_HOSTNAME` (commented), `BACKUP_AGE_RECIPIENTS_FILE`, `ALERT_*` and
`GRAFANA_ADMIN_PASSWORD`. Every value is a placeholder or empty. The production template got the same additions.

## 2. Requirements and how they are enforced

| Requirement | Enforcement | Verified |
|---|---|---|
| Staging-specific configuration | `ENVIRONMENT=staging`; preflight checks it matches `--environment` and that `HEALTHMAX_ENV_FILE` points at the file | preflight self-test |
| Startup environment validation | `backend/app/core/config.py` refuses to start (staging or production) on `DEBUG=true`, `COOKIE_SECURE=false`, `*` in `CORS_ORIGINS` or `ALLOWED_HOSTS`, unverified professionals allowed, missing Redis, `METRICS_TOKEN` < 24 characters, missing S3 keys, or **placeholder secrets** in the JWT key, DB password, Redis password, S3 secret or metrics token | Unedited template → *"Unsafe staging configuration: placeholder or development secrets in JWT_SECRET_KEY, DATABASE_URL password, REDIS_URL password, S3_SECRET_ACCESS_KEY, METRICS_TOKEN"* |
| Separate database credentials | Superuser, owner (migrations) and runtime app passwords required, ≥ 16 characters, **pairwise distinct** | preflight self-test |
| Separate Redis credentials | `REDIS_PASSWORD` required, ≥ 16, URL-safe | preflight |
| Separate object-storage credentials | App and admin identities and secrets required and distinct. **New:** characters that would corrupt the store's identity file are refused | preflight self-test (new case) |
| **No reuse of development secrets** (new) | **Preflight** compares every staging secret with the local development `.env` (`--dev-env-file`, default `.env`) and with the **other** deployment environment's file. **FAIL** on any shared value, reported by **key name only** | self-test: reuse from dev → FAIL; shared with production → FAIL; no value in output; unrelated files → PASS |
| Separate encryption configuration | Per-environment `BACKUP_AGE_RECIPIENTS_FILE` (two public keys, no private key); `S3_SERVER_SIDE_ENCRYPTION` for managed S3; disk encryption per host (docs/phase9-4-encryption-at-rest.md) | preflight (recipients rules); host check |
| Cookie and JWT configuration | `JWT_SECRET_KEY` ≥ 32 characters, not a placeholder, unique to the environment; refresh cookie `HttpOnly`, `SameSite=strict`, path `/api/v1/auth`, **`Secure` mandatory** in staging | API validation; backend tests |
| CORS origins | Exactly the public origin (`https://<PUBLIC_HOSTNAME>`); `*` refused | API validation |
| Trusted hosts | `ALLOWED_HOSTS=backend,127.0.0.1,localhost` (internal service names); `*` refused. The public host is handled by the proxy, which forwards to the frontend | API validation; preflight |
| Proxy trust | `TRUST_PROXY_HEADERS=true`, `TRUSTED_PROXY_HOPS=1` (Caddy appends the client address; the client IP is read from the right). Confirm on first deployment (L4) | backend tests (P7-01) |
| TLS enforcement | Caddy: HTTP→HTTPS 308, HSTS, TLS ≥ 1.2 (docs/phase9-4-network-security.md) | live proxy test 19/19 |
| No development defaults | Placeholders refused (API and preflight); `DEBUG=false`, `LOG_JSON=true` expected | template test |
| No secrets in frontend bundles | The frontend reads no `NEXT_PUBLIC_*` or `process.env` values in application code; the API is reached through a server-side rewrite | **Verified:** no `.env` secret in 69 browser bundle files, 612 server files or the image environment |
| No sensitive values in logs | JSON logs with secret-field redaction (`core/logging.py`); Caddy access log drops query strings, cookies and `Authorization`; audit and metrics carry no health values | **Verified:** 9 containers, about 11,500 lines: no secret, JWT, bearer token, cookie, password field or e-mail address |

## 3. Operator procedure (staging host)

1. `cp infrastructure/env/staging.env.example infrastructure/env/staging.env && chmod 600 infrastructure/env/staging.env`.
2. Fill every value from the secret manager. Generate staging-only secrets
   (`python -c "import secrets; print(secrets.token_hex(32))"`). **Never** copy from `.env` or `production.env`.
3. Run `python scripts/deployment/preflight.py --environment staging --deploy-dir <DEPLOY_DIR>`. The Configuration
   section must have no FAIL, including "secrets not shared with the local development .env" and "… production env
   file".
4. Run `bash scripts/deployment/host_check.sh --deploy-dir <DEPLOY_DIR> --environment staging` on the host.

## 4. Status

| Item | Status |
|---|---|
| Rules and validation (API and preflight) | PASS (local) |
| Templates complete, placeholders only | PASS |
| Secret reuse detection | PASS (new, tested) |
| Bundle and log secret checks | PASS (local images and logs) |
| Real staging env file with injected secrets | **BLOCKED** (S1) |
