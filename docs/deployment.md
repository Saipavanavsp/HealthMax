# Deployment

> Phase 1 delivers production-style **images** and a Compose stack for local and demo use. The cloud deployment
> pipeline (managed PostgreSQL, Redis, object storage, HTTPS, CD) is Phase 8. This page is updated as it lands.

## Images

| Image | Dockerfile | Notes |
| --- | --- | --- |
| backend | `infrastructure/docker/backend.Dockerfile` (`runtime` target) | python:3.11-slim, non-root user, healthcheck on `/healthz`. Runs `alembic upgrade head` on start unless `RUN_MIGRATIONS=false` |
| backend dev/test | same file, `dev` target | Adds pytest, ruff, mypy, pip-audit. Source is bind-mounted |
| frontend | `infrastructure/docker/frontend.Dockerfile` | Next.js standalone output, node:24-alpine, non-root. **Build arg** `BACKEND_INTERNAL_URL` is baked into the rewrites |

```bash
docker build -f infrastructure/docker/backend.Dockerfile --target runtime -t healthmax-backend:TAG backend
docker build -f infrastructure/docker/frontend.Dockerfile \
  --build-arg BACKEND_INTERNAL_URL=https://api-internal.example.org -t healthmax-frontend:TAG frontend
```

## Required production configuration

| Variable | Requirement |
| --- | --- |
| `ENVIRONMENT` | `production` (enables startup safety checks) |
| `JWT_SECRET_KEY` | 48+ random bytes, from a secrets manager |
| `DATABASE_URL` | Managed PostgreSQL 16 with pgvector, a least-privilege app role, and TLS (`?sslmode=require`) |
| `REDIS_URL` | Managed Redis (TLS: `rediss://`) |
| `COOKIE_SECURE` | `true` (startup fails otherwise) |
| `CORS_ORIGINS` | Exact frontend origin(s). Never `*` |
| `TRUST_PROXY_HEADERS` | `true` only behind your load balancer |
| `RUN_MIGRATIONS` | `false` on app replicas. Run migrations as a one-off release task instead |
| pgvector | Enable the `vector` extension on the managed database (migration `0004` also tries `CREATE EXTENSION`) |
| `STORAGE_BACKEND=s3` | Private bucket with Block Public Access. Set `S3_SERVER_SIDE_ENCRYPTION=AES256` or `aws:kms`, and grant the app role only `GetObject`, `PutObject` and `DeleteObject` on that bucket. Leave `S3_ENDPOINT_URL` unset for AWS. |
| `LLM_PROVIDER` | `none`, a self-hosted model (`ollama` / OpenAI-compatible inside your network), or a cloud provider. Set `LLM_EXTERNAL_PROCESSING_APPROVED=true` only once the agreements for health data are in place. |
| Embedding model | Baked into the API image at build time (build arg `EMBEDDING_MODEL`). The API runs with `HF_HUB_OFFLINE=1`. |

## Live updates behind a proxy

The event stream (`GET /api/v1/stream`) is a long-lived `text/event-stream` response. Disable response buffering
for it (the backend sends `X-Accel-Buffering: no`), keep proxy idle timeouts above 15 s, and set `REDIS_URL` when
running more than one backend process. See [realtime.md](realtime.md). Readiness status:
[deployment-readiness.md](deployment-readiness.md).

## Migrations in production

Run them once per release, before rolling out new app containers:

```bash
docker run --rm --env-file prod.env healthmax-backend:TAG alembic upgrade head
```

Migrations should be backward compatible with the previous app version (expand, then contract) so a rollback
does not need a schema downgrade.

## Rollback

1. Redeploy the previous image tags (backend and frontend are versioned independently).
2. Only if a migration must be undone: `alembic downgrade <previous_revision>`, after taking a database
   snapshot. Every migration has a tested `downgrade()`, and CI runs a full downgrade/upgrade round trip.
3. Check `/readyz` and run the Playwright smoke test against the environment (`E2E_BASE_URL=... npm run test:e2e`).
