# HealthMax - Final handover (state of 2026-11-26)

**HealthMax is a development-complete / local-demonstration project, not an approved production healthcare
application.** Synthetic data only. Nothing is deployed. No independent review has taken place.

## 1. What it is

Health-monitoring and AI-assisted application: FastAPI backend (PostgreSQL 16 + pgvector, Redis 7), Next.js 16 /
React / TypeScript frontend with a 3D anatomical explorer, SeaweedFS 4.55 object storage, ML (activity recognition,
fall-like events, anomalies), document Q&A with citations, LangGraph agents with a safety agent and bound human
approvals, notifications and live updates, Prometheus/Alertmanager/Grafana, encrypted backups, signed deployments.
Architecture: `docs/architecture.md`, `docs/phase9-production-architecture.md`.

## 2. Repository structure

| Path | Content |
|---|---|
| `backend/` | API (`app/`), migrations (`migrations/versions`, head `0011`), tests (`app/tests`), hash-pinned locks |
| `frontend/` | Next.js app (`app/`), components, unit tests (`tests/unit`), Playwright (`tests/e2e`) |
| `ml/` | `healthmax_ml` package, training, committed model artifacts, hash-pinned locks (`requirements.lock`, `requirements-ci.lock`, `build-tools.lock`) |
| `infrastructure/` | Dockerfiles, proxy (Caddy), monitoring, env templates, Postgres roles |
| `scripts/` | backup/restore/off-host/capacity (`scripts/backup`), deployment preflight and signing, security tooling, multi-replica verification |
| `docs/` | Design, security, runbooks, phase reports (historical), external-validation packages |
| `reports/final_completion/` | This mission's authoritative reports |

## 3. Everyday commands

```
cp .env.example .env            # then fill local secrets (never commit .env)
docker compose up -d --build --wait                                   # local stack
docker compose --profile test run --rm backend-test pytest            # backend, PostgreSQL
docker compose --profile test run --rm --no-deps -e TEST_DATABASE_URL=sqlite:// backend-test pytest
docker compose --profile test run --rm backend-test mypy app          # types
cd frontend && npm ci && npm run lint && npx tsc --noEmit && npx vitest run && npx playwright test
docker compose --profile ml build ml && docker compose --profile ml run --rm ml pytest   # ML training image
python scripts/backup/backup.py --encrypt ...                         # see docs/phase9-backup-restore.md
python scripts/backup/storage_capacity.py                             # object-store capacity (SW-1)
python scripts/deployment/preflight.py --environment staging --env-file <file>
```

Migrations: `alembic upgrade head` runs in the `migrate` job as the owner role; check drift with `alembic check`
(docs/database-schema.md). E2E note: sign-up also signs in, and sign-ins are limited to 10 per minute; specs pace
themselves rather than relaxing the limit.

## 4. CI

`.github/workflows/ci.yml`: ML (hash-pinned CI lock, ruff, mypy, pytest, artifact checksums), backend (hash-pinned
install, ruff, mypy, SQLite + PostgreSQL/Redis tests, migration round trip, least-privilege path, pip-audit),
frontend (lint, types, unit, build, npm audit), operations (promtool, Caddy, compose, scripts incl. the new capacity
test, actionlint), Docker build + supply chain (Gitleaks, Trivy gate, SBOM, signing tests, Playwright e2e).
Last green run: 45587503573 on `6c48772`. **Current code has not run in CI.**
Deployment workflows: `deploy-reusable.yml`, staging/production wrappers (never run against a host).
Weekly `security-rescan.yml` derives its image list from the pins.

## 5. Status by area

| Area | Status | Reference |
|---|---|---|
| Staging | Not deployed - blocked on owner resources | staging_prerequisites.md |
| Independent reviews | None performed | independent_validation_plan.md |
| Readiness verdicts | Dev PASS (local), local demo PASS, staging/security/production BLOCKED, clinical/ML/privacy NOT ASSESSED | final_readiness_assessment.md |
| Owner decisions | A registration response, B storage budget, C E10 - all open | owner_decisions.md |
| Security findings | Open list and new E15, E16, AUTH-ENUM-2, SW-1 | security_and_reliability_review.md, docs/residual-risk-register.md |
| Tasks and evidence | Authoritative tracker + evidence matrix | master_completion_tracker.md |
| Production | Blocked, 0/19 | production_release_preparation.md |

## 6. Limitations to keep in mind

* **ML:** fall-like model trained and tested on synthetic signals only (dataset `sha256:85d32fda6265d1a5`); HAR not
  robust to wear position; anomaly detection evaluated on simulated data (false-alarm range 6.4-9.7 %). UP-Fall
  download incomplete (519/561). No real-world performance claim is possible.
* **RAG and agents:** 30 + 92 evaluation cases are developer-drafted (labels draft); safety is lexical rules plus an
  LLM review that can only remove text; every consequential action requires a bound human approval.
* **Security:** E10 (proxy, no upstream fix), encryption at rest not implemented locally (P7-13), CSP
  `unsafe-inline`, registration and lockout enumeration, no malware scanning of uploads.
* **Operations:** one backend process handles ~10 active users; replicas verified only locally; alert delivery,
  off-host backup with real keys and TLS never exercised; object store limited to 8 volume slots by default.
* Known bugs/limitations list: `docs/healthmax-known-limitations.md`.

## 7. External dependencies

GitHub (repository, Actions, GHCR, environments), Docker Hub images (digest-pinned), PyPI and the PyTorch index
(hash-pinned), npm registry (lockfile), Sigstore (cosign verification), local LLM runtime (default) or an external
LLM only with `LLM_EXTERNAL_PROCESSING_APPROVED`, PubMed only with `AGENT_EXTERNAL_RESEARCH_APPROVED`; for staging:
host, DNS, ACME CA, SMTP provider, off-host backup storage.
