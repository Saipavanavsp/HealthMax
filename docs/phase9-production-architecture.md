# Phase 9 — Production architecture

Target: a **single-host Docker Compose deployment**. That host may be one VM, or a small server next to a GPU
machine for the local LLM. Docker Compose remains the supported runtime.

**Kubernetes is not used.** HealthMax currently runs one API process, measured at about 10 concurrently active
users with p95 around 1 s (docs/phase9-performance-report.md). Several components assume a single process:
* in-process worker pools;
* startup recovery of interrupted workflows;
* a per-process metrics registry.

Kubernetes would add operational surface without adding capacity until those are redesigned (see "Scaling path").

## Deployment view

```mermaid
flowchart LR
  user([Browser]) -- "HTTPS 443 (HTTP 80 redirects)" --> proxy

  subgraph host["Production host — docker compose -f docker-compose.yml -f docker-compose.prod.yml"]
    direction LR
    proxy["proxy<br/>Caddy 2.11.9 (patched build), TLS (ACME)<br/>HSTS, body limit 25 MB<br/>blocks /metrics /readyz /docs"]
    frontend["frontend<br/>Next.js 16 standalone<br/>non-root, read-only"]
    backend["backend<br/>FastAPI / uvicorn<br/>DB role healthmax_app (DML only)<br/>non-root, read-only, no caps"]
    db[("db<br/>PostgreSQL 16 + pgvector<br/>user postgres, read-only root")]
    redis[("redis<br/>rate limits, live updates<br/>non-root, no persistence")]
    obj[("objectstore<br/>SeaweedFS S3<br/>documents")]
    roles{{"db-roles (one-shot)<br/>superuser: roles + grants"}}
    migrate{{"migrate (one-shot)<br/>healthmax_owner: alembic + prepare-runtime"}}
    subgraph mon["monitoring profile (127.0.0.1 only)"]
      prom["Prometheus"] --> am["Alertmanager"]
      ne["node-exporter<br/>+ backup textfile"]
      graf["Grafana (optional profile)"]
    end
  end

  proxy --> frontend -- "/api/v1 (server-side proxy)" --> backend
  proxy -. "files.&lt;host&gt;: presigned GET only" .-> obj
  backend --> db & redis & obj
  backend -- "local LLM (HTTP)" --> llm["Ollama on the GPU host<br/>(not in compose)"]
  roles --> db
  migrate --> db
  sinit --> obj
  prom -- "bearer METRICS_TOKEN" --> backend
  prom --> ne
  graf --> prom
  backup["scripts/backup/backup.py<br/>(scheduled on host)"] -. "pg_dump + object copy" .-> db & obj
```

## Release sequence

```mermaid
sequenceDiagram
  autonumber
  participant Op as Operator (GitHub)
  participant CI as CI (ci.yml)
  participant D as deploy-*.yml
  participant H as Host
  Op->>CI: push / PR to main
  CI-->>Op: lint, types, tests (SQLite+PG), least-privilege migration path, alerts/proxy/compose checks, Trivy, SBOM, Gitleaks, e2e
  Op->>D: workflow_dispatch(sha) — staging
  D->>D: verify: sha on main + CI success
  D->>D: build, Trivy gate, SBOM, push ghcr.io/...:sha
  D->>H: ssh: backup.py -> pull -> up --wait (db-roles -> migrate -> backend -> frontend -> proxy) -> readyz
  Op->>D: workflow_dispatch(sha, "deploy to production")
  D->>D: verify: CI success + same sha successful on staging
  D-->>Op: environment "production" waits for required reviewers (approval gate)
  D->>H: same steps on the production host
  D->>D: public smoke test (/ = 200, /metrics = 404)
```

Nothing deploys automatically: both deploy workflows are `workflow_dispatch` only. The repository has never run them
against a real host (see the readiness report).

## Network exposure

| Service | Host port (production overlay) | Reachable from |
|---|---|---|
| proxy | 80, 443 | Internet |
| frontend, backend, db, redis, objectstore | **none** | compose network only |
| prometheus, alertmanager, grafana | 127.0.0.1 only (monitoring profiles) | the host: use an SSH tunnel or VPN |

TLS terminates at Caddy. Certificates come from ACME by default; `TLS_MODE=internal` gives a self-signed CA for
staging rehearsals.

**Traffic behind the proxy is plain HTTP on the private compose network.** This includes connections to
PostgreSQL, Redis and the object store. That is acceptable on a single host. It is **not** acceptable if any of
these services move to another machine: enable TLS on that link first (residual risk P7-11).

## Security controls by layer

| Layer | Control | Verified (Phase 9) |
|---|---|---|
| Edge | HTTPS only (308 redirect), TLS 1.2+ (1.3 negotiated), HSTS, no `Server` header, operational endpoints return 404 | Staging rehearsal: 14/14 checks |
| App | Startup validation in staging/production. These are refused: DEBUG on, insecure cookies, `*` CORS or hosts, missing Redis, missing metrics token or S3 credentials, and placeholder secrets (reported by name only). | Unit tests; staging start |
| App | Host-header allow-list (`ALLOWED_HOSTS`) | `Host: evil.example` → 400 |
| App | `/metrics` needs a bearer token (constant-time compare) | 401/401/200 |
| Data | API role `healthmax_app`: DML only, cannot create, alter, drop or truncate, and cannot touch `alembic_version`. Refuses to start as a superuser when deployed. | Scratch DB, CI step, staging |
| Data | Migrations run separately as `healthmax_owner` (NOSUPERUSER). The superuser is only for the roles job and backups. | Scratch DB, dev and staging stacks |
| Data | The API container gets **no** infrastructure passwords (superuser, owner, Grafana, storage admin) | Checked inside the staging container; compose test |
| Data | Object store: the API identity is limited to object operations in the HealthMax bucket; bucket administration only via `storage-init`. The API fails readiness if the store accepts invalid credentials. | Isolated and live checks; unit tests |
| Containers | Non-root (all services), read-only root, `cap_drop: ALL`, `no-new-privileges`, CPU/memory limits, healthchecks, digest-pinned images, init for signal handling, rotated logs | `docker inspect`; graceful stop test |
| Supply chain | Actions pinned to SHAs, images to digests, Trivy gate, CycloneDX SBOM, Gitleaks, pip-audit, npm audit | actionlint locally; **CI not run on GitHub** |

## Data flows that leave the host

* **None by default.** The LLM is a local Ollama, telemetry is not exported, and LangSmith is forced off.
* Optional and approval-gated, unchanged from earlier phases:
  * cloud LLM providers (`LLM_EXTERNAL_PROCESSING_APPROVED`);
  * PubMed research (`AGENT_EXTERNAL_RESEARCH_*`);
  * OTLP to your own collector.
* Alert notifications: **e-mail** via the operator's SMTP server once `ALERT_*` is set (log-only until then). The text is operational only.
* Backups: **age-encrypted** archives to a separate, versioned, object-locked bucket via `offsite.py`, once configured. Only ciphertext leaves the host (docs/phase9-backup-restore.md).

## AI/ML reliability design

| Concern | Mechanism |
|---|---|
| Artifact integrity | Every model file is sha256-verified against its metadata before loading. A mismatch is never loaded. |
| Load failures | HAR: 503 `model_unavailable`. Fall: falls back to the documented rules (`variant: rules`, `version: rules-v1` in the response), now **logged and counted** (`healthmax_ml_model_loads_total{model="fall_classifier",outcome="error"}`). `/readyz` reports `models: error` (alert *HealthMaxDependencyDown*). |
| Inference timeouts | Bounded pool (4 workers) with `ML_INFERENCE_TIMEOUT_SECONDS`, returning 504 `inference_timeout`. The outcome label is recorded. |
| GPU/CPU | API-side ML is CPU-only by design (scikit-learn and ONNX Runtime CPU); there is no GPU dependency to fail over. The embedding model is baked into the image (fastembed, CPU). The LLM runs in Ollama, which falls back to CPU itself if the GPU is unavailable (much slower; see the LLM latency panel). |
| LLM outages | The LLM is not part of readiness: the API stays up and document answers become verbatim quotes. A circuit breaker (`rag_llm`) stops requests from waiting for the model timeout after repeated failures. *HealthMaxLLMUnavailable* and *HealthMaxAIFailures* alert on it. |
| Version tracking | `healthmax_ml_model_info{model,version}`; every agent run stores `llm_provider`/`llm_model`; every document stores its `embedding_model`. |
| Safety, approval and consent | **Unchanged.** Phase 9 modified no safety-agent, approval or consent logic. The full backend suite, including `test_ai_safety.py`, `test_agent_safety.py` and the consent tests, passes. |

## Scaling path (not implemented)

1. Move background work (document processing, agent runs) to a separate worker service with a queue, using Redis
   or PostgreSQL `SKIP LOCKED`. That removes the single-process assumption behind startup recovery (P7-23).
2. Run several API processes. Metrics then need per-process scraping or a multiprocess registry.
3. Use managed PostgreSQL (PITR, encryption at rest, TLS) and managed object storage with SSE and versioning.
4. Only after this does an orchestrator such as Kubernetes become worth its cost.
