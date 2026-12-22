# Phase 9 Stage 1: infrastructure audit

Audit of the HealthMax repository on 2026-11-17, before any Phase 9 change. Sources: `docker-compose.yml`,
`docker-compose.gpu.yml`, `infrastructure/docker/*`, `.github/workflows/ci.yml`, `.env.example`,
`backend/app/{main.py,core/*,db/*,storage/*,agents/graph.py,rag/*}`, `backend/docker-entrypoint.sh`, the Phase 7
documents (`residual-risk-register.md`, `recovery-testing.md`, `performance-testing.md`, `deployment.md`,
`deployment-readiness.md`, `supply-chain.md`) and the Phase 8 and 8.1 reports.

**Outcome:** the status of every finding after Phase 9 is in
[phase9-production-readiness-report.md](phase9-production-readiness-report.md#audit-findings). This document is
kept unchanged as the "before" picture.

Severity is rated for a deployment that would hold real health data. The current stack holds synthetic data only and
runs on one developer machine.

## 1. Current architecture

```mermaid
flowchart LR
  B[Browser] -->|http :3000| F[Next.js frontend<br/>standalone server]
  F -->|/api/v1 rewrite, http| A[FastAPI backend<br/>one uvicorn process<br/>+ document worker pool<br/>+ agent worker pool]
  A --> P[(PostgreSQL 16 + pgvector)]
  A --> R[(Redis 7<br/>rate limits, live events)]
  A --> S[(SeaweedFS S3<br/>uploaded documents)]
  A -->|http, optional| O[Ollama on the host<br/>qwen3:8b, GPU]
  A --- M[ONNX / scikit-learn models<br/>baked into the image, checksummed]
```

| Service | Image / build | Ports | State | Notes |
| --- | --- | --- | --- | --- |
| frontend | `infrastructure/docker/frontend.Dockerfile` (node 24 alpine, digest-pinned) | 127.0.0.1:3000 | stateless | Proxies `/api/v1/*` to the backend; CSP and security headers |
| backend | `backend.Dockerfile` target `runtime` (python 3.11 slim, digest-pinned) | 127.0.0.1:8000 | stateless | Runs migrations at start (`docker-entrypoint.sh`), API, document processing and agent workflows in one process |
| db | `pgvector/pgvector:pg16` (digest-pinned) | 127.0.0.1:5432 | volume `pgdata` | One database; the app connects as the image's bootstrap user (a superuser) |
| redis | `redis:7-alpine` (digest-pinned) | 127.0.0.1:6379 | in memory only (`--save ''`) | Password required |
| objectstore | `chrislusf/seaweedfs:4.53` (digest-pinned) | 127.0.0.1:8333 | volume `objectdata` | One identity with admin rights |
| ml (profile `ml`) | `ml.Dockerfile` | 127.0.0.1:5000 | bind mount | Offline training only |
| backend-test (profile `test`) | `backend.Dockerfile` target `dev` | none | bind mount | Test runner |

There is no separate background worker service: document processing and agent workflows run in bounded thread pools
inside the API process (`DOCUMENT_WORKERS`, `AGENT_MAX_CONCURRENT_RUNS`), with startup recovery of interrupted
jobs. There is no reverse proxy, no TLS and no metrics or alerting stack.

## 2. What already works (verified in earlier phases, re-read for this audit)

- **Containers:**
  - backend and frontend run as non-root, with a read-only root filesystem, all capabilities dropped and
    `no-new-privileges`;
  - every service has CPU and memory limits and a health check;
  - all base images are pinned by digest;
  - package managers are removed from the runtime images;
  - the embedding models are baked into the image, so nothing is downloaded at runtime.
- **Configuration:**
  - pydantic settings, with `JWT_SECRET_KEY` required (at least 32 characters, known weak values rejected);
  - staging and production refuse debug, insecure cookies, wildcard CORS, unverified professionals and a missing
    Redis;
  - secrets are typed `SecretStr`;
  - `.env` is git-ignored, and `.env.example` holds placeholders only.
- **Errors:**
  - one error format with `request_id`;
  - database outage → `503` with `Retry-After`;
  - storage outage → `503`;
  - validation errors never echo submitted values;
  - unhandled errors return a generic `500`.
- **Logging:**
  - structlog JSON, with a request ID in every log line;
  - sensitive keys redacted;
  - noisy third-party libraries pinned at WARNING (Phase 7 found pdfminer logging document text);
  - the request log uses the path only, never the query string.
- **Health endpoints:** `/healthz` (liveness) and `/readyz` (database, Redis, model checksums, agent checkpoint
  round-trip; `503` when degraded).
- **Resilience:**
  - agent tool timeouts, retries with backoff, and per-tool circuit breakers;
  - LLM timeouts;
  - extractive (quote-only) fallback when the LLM is down;
  - ML inference timeout;
  - a 3 s storage connect timeout with 2 attempts;
  - interrupted documents and workflows are re-queued at startup.
- **Phase 7 drills:** database, Redis and backend restarts; storage, LLM and model outages; load tests at 5–50
  users; a 50-stream live-update soak.
- **CI (`ci.yml`):**
  - ML lint, types, tests and artefact checksums;
  - backend ruff, mypy, tests on SQLite and PostgreSQL, a migration upgrade/check/downgrade round-trip and
    pip-audit;
  - frontend lint, types, unit tests, build and npm audit;
  - a Docker Compose build with a health wait, Gitleaks, a Trivy image scan and Playwright;
  - `permissions: contents: read`.
- **AI controls:**
  - model checksum verification at load and in `/readyz`;
  - LangSmith tracing blocked unless approved;
  - external LLM providers blocked for patient documents unless approved;
  - OpenTelemetry spans carry identifiers and timings only.

## 3. Requirements by area

| Area | Requirement for deployment | Current state |
| --- | --- | --- |
| Backend | Python 3.11 image, `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY`, S3 settings, model artefacts in the image | Met by the image; migrations run at container start unless `RUN_MIGRATIONS=false` |
| Frontend | `BACKEND_INTERNAL_URL` at build time (rewrites are resolved at build) | Met; no secrets in the frontend environment |
| Database | PostgreSQL 16 with the `vector` extension, a least-privilege runtime role, backups | Extension present; superuser connection; no backups |
| Redis | Password, private network | Met; no persistence by design (rate limits and live events only) |
| Object storage | Private bucket, credentials, encryption at rest, backups | Private; one admin identity; no encryption at rest locally; no backups |
| AI/LLM | Ollama (or an approved provider) reachable from the backend; GPU optional | Host Ollama; the app degrades to extractive answers without it |
| ML models | Artefacts with checksums, loaded read-only | Met; checked in `/readyz` |
| CI/CD | Verification on every change; separate, approved deployment | Verification workflow written but **never run on GitHub** (Phase 8 activation plan); no deployment workflow |
| Monitoring | Metrics, dashboards, alerts | Logs and in-process trace spans only |
| Recovery | Backups, tested restore | None |

## 4. Findings

### Critical

| ID | Finding | Evidence |
| --- | --- | --- |
| A-01 | **No backup or restore procedure; restore never tested.** Losing the `pgdata` or `objectdata` volume loses every account, reading, document and report | No scripts or documentation; residual-risk register entry "Backup/restore, High" |
| A-02 | **The application connects to PostgreSQL as a superuser** that owns every object | `docker-compose.yml` builds `DATABASE_URL` from `POSTGRES_USER`, the image's bootstrap superuser; P7-07 |

### High

| ID | Finding | Evidence |
| --- | --- | --- |
| A-03 | No reverse proxy or TLS; cookies are marked secure only by configuration | Ports served over plain HTTP on 127.0.0.1; P7-11 |
| A-04 | No encryption at rest for volumes, database or object storage | P7-13; `S3_SERVER_SIDE_ENCRYPTION` unset locally |
| A-05 | No operational metrics, dashboards or alerting | No metrics endpoint; OpenTelemetry exporter `none` by default |
| A-06 | CI has never run on GitHub; actions are pinned by tag, not commit SHA; no SBOM is produced in CI; verification and deployment are not separated (there is no deployment) | `ci.yml`; `phase8-ci-activation-plan.md` |
| A-07 | One backend process carries the API, document processing and agent workflows; startup recovery assumes a single replica | P7-19 (about 10 active users at p95 ≤ 1 s), P7-23 |
| A-08 | Runtime DDL prevents a least-privilege role: the LangGraph checkpointer runs `CREATE TABLE IF NOT EXISTS` on every start, and the vector index is created on first use of a new embedding model | `agents/graph.py` (`saver.setup()`), `rag/retrieval.py` (`ensure_vector_index`) |

### Medium

| ID | Finding | Evidence |
| --- | --- | --- |
| A-09 | Database pool not configured: SQLAlchemy defaults (5 + 10 overflow), no connect timeout, no statement timeout, no pool recycle | `db/session.py` sets `pool_pre_ping` only |
| A-10 | `/readyz` does not check object storage; no indicator of LLM availability | `main.py` |
| A-11 | The production validator does not reject the `.env.example` placeholder secrets (`change-this-…`), a missing S3 credential with `STORAGE_BACKEND=s3`, a superuser database connection or unrestricted hosts; there is no allowed-hosts setting | `core/config.py` |
| A-12 | Log lines lack service, environment, version and route template; no trace or correlation ID beyond the request ID; no error category | `main.py` request log |
| A-13 | db, redis and objectstore keep the default capability set; Redis could run read-only | `docker-compose.yml` |
| A-14 | Document-answer LLM calls have a timeout but no circuit breaker (agent tools have one), so an LLM outage costs each question a full connection timeout | `rag/llm.py` vs `agents/tools/circuit.py` |
| A-15 | No secret-rotation procedure; the storage identity has admin actions | `docker-compose.yml` objectstore config |

### Low

| ID | Finding |
| --- | --- |
| A-16 | No graceful-shutdown period configured for the backend (Compose default 10 s), although uvicorn is PID 1 via `exec` and handles SIGTERM; interrupted jobs are re-queued at the next start |
| A-17 | Lockfiles pin versions but not hashes (E8) |
| A-18 | The ML training image runs as root (E7, offline only) |
| A-19 | `/readyz` returns the first 120 characters of a model error message (file paths, not secrets) |

### Informational

- Frontend environment variables: only `BACKEND_INTERNAL_URL` (server-side). No `NEXT_PUBLIC_*` secrets were found.
- Redis holds no persistent data; backing it up is unnecessary.
- The GPU override (`docker-compose.gpu.yml`) applies to the ML training profile only. The API uses CPU ONNX
  runtimes; the LLM runs in Ollama on the host.

## 5. Operational risks and production blockers

1. **No tested recovery** (A-01): blocker for any real data.
2. **Superuser database access** (A-02): blocker for any shared deployment.
3. **No TLS and no encryption at rest** (A-03, A-04): blocker for any network deployment.
4. **No monitoring or alerting** (A-05): outages would go unnoticed.
5. **Single-process capacity** (A-07): about 10 active users.
6. **Product and governance blockers, outside infrastructure:**
   - no password reset or e-mail verification (P7-10);
   - no clinical safety review;
   - draft evaluation labels;
   - synthetic-only fall model;
   - no named security, privacy or clinical owners;
   - no regulatory assessment.

## 6. Proposed stages (Phase 9)

| Stage | Addresses |
| --- | --- |
| 2. Architecture and production configuration | A-03, A-07 (design), A-15 |
| 3. Environment and secrets | A-11, A-15 |
| 4. Database reliability and least privilege | A-02, A-08, A-09 |
| 5. Backup and restore with a drill | A-01 |
| 6. CI/CD | A-06 |
| 7. Container hardening | A-13, A-16 |
| 8. Logging, health checks, metrics | A-05, A-10, A-12, A-19 |
| 9. Error handling and alerting | A-05, A-14 |
| 10. AI/ML reliability | A-10, A-14 |
| 11. Performance | A-07 (measurement) |
| 12. Security reassessment | residual-risk register |
| 13. Documentation and readiness | all |
