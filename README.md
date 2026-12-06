# HealthMax AI

HealthMax AI is a health-monitoring and decision-support platform for patients, caregivers and healthcare
professionals. It is being built in phases: monitoring, activity and fall-like-event models, anomaly detection,
citation-grounded document Q&A, and a LangGraph multi-agent system.

> **Not a medical device.** HealthMax AI gives informational decision support only. It does not diagnose, treat
> or replace a clinician, and it has not been clinically validated. In an emergency, contact your local emergency
> number. No regulatory compliance (HIPAA, GDPR, etc.) is claimed.

## Status

| Phase | Scope | State |
| --- | --- | --- |
| 1. Foundation | Monorepo, FastAPI, PostgreSQL + Alembic, Redis, auth (JWT + rotating refresh tokens), RBAC, care-team access policy, audit log, Next.js app (landing, auth, dashboard, settings, admin), Docker Compose, CI | **Done** |
| 2. Healthcare data | 11 metrics with unit conversion and plausibility checks, manual entry, CSV import with per-row report, device batch API, labelled simulated data, timezone-aware trends, configurable thresholds, monitoring page and dashboard tiles | **Done** |
| 3. Machine learning | Activity recognition (UCI HAR; random-forest baseline, feature model, GPU-trained 1-D CNN and CNN-LSTM served via ONNX; WISDM cross-dataset check), fall-like events (rules vs. gradient boosting vs. CNN, UP-Fall pipeline, human review workflow), personal-baseline anomaly detection (rolling robust z / Isolation Forest / autoencoder, planted-episode report), MLflow, consent-gated, inference timeouts, Model performance and Model evaluation pages, model card | **Done** (fall model awaits the UP-Fall download; see below) |
| 4. RAG | Multi-file PDF upload with progress to private S3-compatible storage, background jobs with status, retries, timeouts and restart recovery; structure-aware extraction (headings, columns, running headers, tables) with Tesseract OCR fallback; section-aware chunks; FastEmbed / Sentence Transformers (CUDA) / Ollama embeddings with per-model pgvector indexes; hybrid retrieval (pgvector + PostgreSQL full-text, RRF, optional cross-encoder); verified page-level citations, follow-ups, summaries and comparisons; prompt-injection defences; PDF viewer with passage highlighting, passage search, reindex and deletion; reproducible evaluation suite | **Done** |
| 5. Agents | LangGraph orchestration: authorization, intent classification, planning, parallel data agents (health monitoring, ML, document intelligence, research), report generation, a fail-closed safety and validation agent with one regeneration, human approval bound to approver, content hash and expiry; per-agent tool permissions with patient binding, timeouts, retries, circuit breakers, idempotency, PostgreSQL checkpoints with crash resume; reports (7 types) with recording and sharing; local OpenTelemetry; AI assistant, workflow dashboard, execution traces, performance, approval center, reports and conversation history pages; evaluation suite | **Done** (evaluation labels are drafts awaiting human review) |
| 6. Complete application | Unified AI assistant (live workflow progress, answers limited to chosen documents), patient dashboard (Today), live monitoring, caregiver and professional care centre, in-app notifications with preferences (thresholds, fall-like events, unusual changes, approvals, shared reports, documents), Server-Sent Events stream (Redis pub/sub), printable reports, document library links to the assistant, grouped navigation, phone layouts | **Done** |
| 7. Security & validation | Threat model; authentication, authorization, privacy, AI/RAG, agent and ML audits; load, live-stream and recovery testing; dependency, container and secret scanning with SBOMs; full regression; findings P7-01 to P7-30 and exceptions E1–E9 ([final report](docs/phase7-final-security-report.md)) | **Done** (internal review; independent penetration test outstanding) |
| 8. UI and 3D body explorer | Redesigned pages, anatomical 3D models (CC BY-SA 4.0, see `frontend/public/models/ATTRIBUTION.txt`) with a no-WebGL fallback, accessibility and visual regression tests | **Done** |
| 9. Hardening | Least-privilege database and object-store roles, encrypted backups with restore drills, monitoring and alerts, TLS reverse proxy, signed images with SBOM and provenance, staging and production separation | **Done locally** (not deployed) |
| 10. Integration and CI | Integration branch, GitHub Actions (backend, ML, frontend, ops, Docker supply chain and Playwright E2E) | **Done** - all 5 jobs green on `6c48772` |
| 11-12. Staging | Prerequisite checklist, fail-closed preflight, deployment workflow and smoke tests | **Blocked** - needs a server, secrets, mail provider, backup storage |
| 13. Security and reliability | E-mail verification and password reset, sliding-window rate limits shared via Redis, multi-replica work leases, hash-pinned dependencies | **Done** (code); verified locally with two API processes; not on real infrastructure |
| 14. Independent validation | Penetration test, clinical safety, ML, RAG/agent and privacy review packages | **Not started** - packages ready; needs qualified external reviewers |
| 15-17. Readiness, release, handover | Readiness assessment, release checklist, handover documents | Prepared - **production: NOT READY** |

Where things stand: [docs/final-production-readiness-report.md](docs/final-production-readiness-report.md) (nine
assessments) and [docs/healthmax-master-completion-tracker.md](docs/healthmax-master-completion-tracker.md).

## Screenshots

Taken on 7 December 2026 from the app running locally (Docker backend, Next.js frontend). The demo patient
"Alex Morgan" has 60 days of **simulated** device readings, AI consent turned on, the unusual-changes analysis run,
the bundled demo recordings sent through the activity and fall-like-event models, and one request sent to the AI
assistant. The app labels every simulated
value as such. To retake them: [frontend/scripts/readme-screenshots.mjs](frontend/scripts/readme-screenshots.mjs).

**Dashboard**: latest vitals on the anatomy view and the 30-day heart-rate trend with personal thresholds
![Dashboard](docs/screenshots/dashboard.png)

**Health monitoring**: daily averages, daily range, change against the previous period and readings outside thresholds
![Health monitoring](docs/screenshots/monitoring.png)

**Body explorer**: readings linked to each body part
![Body explorer](docs/screenshots/body-explorer.png)

**Unusual changes**: recent days compared with the patient's own 42-day baseline (robust z-score and Isolation Forest), with an explanation for each flagged day
![Unusual changes](docs/screenshots/anomalies.png)

**Fall-like events**: a demo recording flagged by the model and waiting for a person to review it
![Fall-like events](docs/screenshots/fall-detection.png)

**Activity recognition**: a 60-second public UCI HAR recording analysed by the 1-D CNN model, with the model card
![Activity recognition](docs/screenshots/activity.png)

**AI assistant**: "Generate my weekly report". The health-monitoring and ML agents run in parallel, the local
language model (qwen3:8b via Ollama, 2,978 tokens) writes the summary, and the safety agent checks every statement
against the data. Here it removed a sentence whose number did not match and had the summary rewritten once.
![AI assistant](docs/screenshots/assistant.png)

**Execution trace**: every agent step and tool call for that request with its timing, including the two language-model
calls (`compose_narrative`, `llm_safety_review`)
![Execution trace](docs/screenshots/assistant-trace.png)

**Notifications**: alerts generated from the data above
![Notifications](docs/screenshots/notifications.png)

**Sign in**
![Sign in](docs/screenshots/login.png)

## Architecture

```
Browser ──► Next.js (3000) ── /api/v1/* rewrite ──► FastAPI (8000) ──► PostgreSQL 16 + pgvector
             app router,                             auth, users,        Redis 7 (rate limits)
             React Query                             admin, dashboard
```

The browser only talks to the Next.js origin. API calls are proxied, so the HttpOnly refresh cookie stays
first-party and no CORS is needed in the default setup. See [docs/architecture.md](docs/architecture.md).

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS v4, shadcn-style components (Radix), React Query, react-hook-form + Zod |
| Backend | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Argon2id, PyJWT, structlog |
| Data | PostgreSQL 16 (`pgvector/pgvector:pg16` image), Redis 7 |
| Tests | pytest, Vitest + Testing Library, Playwright |
| Ops | Docker, Docker Compose, GitHub Actions |

## Quick start (Docker)

Prerequisites: Docker Desktop (or Docker Engine with Compose v2).

```bash
cp .env.example .env
# Edit .env: set POSTGRES_PASSWORD (and the same value inside DATABASE_URL) and JWT_SECRET_KEY:
python -c "import secrets; print(secrets.token_urlsafe(48))"

docker compose up -d --build --wait
```

- App: http://localhost:3000
- API docs (Swagger): http://localhost:8000/docs (ReDoc at `/redoc`)
- Health: http://localhost:8000/healthz, readiness: http://localhost:8000/readyz

Migrations run automatically when the backend container starts.

Create the first administrator (admins cannot self-register):

```bash
docker compose exec backend python -m app.cli create-admin --email you@example.org --name "Your Name"
# prompts for the password; or pass -e HEALTHMAX_ADMIN_PASSWORD=... to `exec`
```

## Local development

See [docs/setup.md](docs/setup.md) for the full guide, including WSL2 and GPU notes.

```bash
docker compose up -d db redis                     # infrastructure only

cd backend
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload                      # http://localhost:8000

cd ../frontend
npm install
npm run dev                                        # http://localhost:3000
```

## Testing

```bash
# Backend: SQLite in-memory by default
cd backend && pytest
# Backend: against PostgreSQL in Docker (also runs mypy/ruff in a Linux container)
docker compose --profile test run --rm backend-test pytest
docker compose --profile test run --rm backend-test mypy app

# Frontend
cd frontend
npm run lint && npm run typecheck && npm test
npm run test:e2e        # needs the stack running (docker compose up)
```

Latest verified results: **GitHub Actions run 45587503573 on `6c48772` - all 5 jobs green**. Backend 366 passed on
PostgreSQL 16 + real Redis and 361 passed / 5 PostgreSQL-only skips on SQLite, with hash-pinned installs and
`pip-audit` 0; ML 30 passed / 1 skipped; frontend 76 unit tests, lint, types and build, `npm audit` 0; image signing
14/14; Gitleaks clean; Trivy gate on fixable HIGH/CRITICAL; SBOMs; Playwright 18/18 with 0 flaky. Locally
(2026-11-26): two separate API processes on shared PostgreSQL and Redis, 34/34 checks
([docs/multi-replica.md](docs/multi-replica.md)). These are the developers' own results - not an independent
penetration test, clinical validation or regulatory assessment. Evaluation labels for RAG and agents are drafts. A
passing Trivy gate means no *fixable* HIGH/CRITICAL findings, not zero vulnerabilities
([docs/image-vulnerability-rescan-2026-11-25.md](docs/image-vulnerability-rescan-2026-11-25.md)). Full evidence:
[docs/healthmax-final-test-evidence.md](docs/healthmax-final-test-evidence.md).
## Documentation

- [docs/healthmax-master-completion-tracker.md](docs/healthmax-master-completion-tracker.md): phase status, remaining work, owner actions and the 28-document handover index
- [docs/final-production-readiness-report.md](docs/final-production-readiness-report.md): nine readiness assessments (production: NOT READY)
- [docs/portfolio/healthmax-case-study.md](docs/portfolio/healthmax-case-study.md): project case study with verified results and limitations
- [docs/architecture.md](docs/architecture.md): components, request flow, design decisions
- [docs/api.md](docs/api.md): endpoint reference (live OpenAPI at `/docs`)
- [docs/database-schema.md](docs/database-schema.md): tables and migration workflow
- [docs/security.md](docs/security.md): auth model, threat mitigations, privacy controls
- [docs/health-data.md](docs/health-data.md): metrics, data sources, CSV format, device API, simulated data
- [docs/ml.md](docs/ml.md): datasets, GPU setup, training, MLflow, evaluation
- [docs/rag-architecture.md](docs/rag-architecture.md): RAG components, answering, citations, providers, API examples
- [docs/document-processing.md](docs/document-processing.md): upload, jobs, extraction, OCR, chunking, reindexing, deletion
- [docs/embedding-models.md](docs/embedding-models.md): embedding providers, GPU, per-model indexes, changing the model
- [docs/retrieval-evaluation.md](docs/retrieval-evaluation.md): evaluation corpus, commands and actual results
- [docs/agentic-architecture.md](docs/agentic-architecture.md): the six agents, components, reports, resource limits
- [docs/langgraph-workflows.md](docs/langgraph-workflows.md): graph, state, intent routing, retries, checkpoints
- [docs/agent-tools.md](docs/agent-tools.md): tool catalogue, per-agent permissions, the tool executor
- [docs/human-approval.md](docs/human-approval.md): bound approvals, expiry, recording and sharing reports
- [docs/agent-security.md](docs/agent-security.md): authorization layers, safety rules, privacy, retention
- [docs/agent-observability.md](docs/agent-observability.md): traces, performance, OpenTelemetry
- [docs/agent-evaluation.md](docs/agent-evaluation.md): agent evaluation suite and actual results
- [docs/user-experience.md](docs/user-experience.md): pages, navigation, care centre, assistant, responsive design
- [docs/notifications.md](docs/notifications.md): triggers, recipients, access, preferences
- [docs/realtime.md](docs/realtime.md): live event stream, security, proxies
- [docs/deployment-readiness.md](docs/deployment-readiness.md): what is verified and what is outstanding
- [docs/phase7-final-security-report.md](docs/phase7-final-security-report.md): Phase 7 executive summary, evidence inventory, master findings register
- [docs/phase7-validation-matrix.md](docs/phase7-validation-matrix.md): per-phase implementation vs. internal and independent validation
- [docs/production-readiness-checklist.md](docs/production-readiness-checklist.md): production blockers, first commit and CI steps
- [docs/residual-risk-register.md](docs/residual-risk-register.md): open findings and exceptions E1–E9 with owners and revisit conditions
- [docs/threat-model.md](docs/threat-model.md), [docs/penetration-testing.md](docs/penetration-testing.md), [docs/privacy.md](docs/privacy.md), [docs/ai-safety.md](docs/ai-safety.md): Phase 7 audits
- [docs/performance-testing.md](docs/performance-testing.md), [docs/recovery-testing.md](docs/recovery-testing.md), [docs/supply-chain.md](docs/supply-chain.md), [docs/regression-testing.md](docs/regression-testing.md): Phase 7 testing and scans
- [docs/MODEL_CARD.md](docs/MODEL_CARD.md): what each model does, measured results, limitations
- [docs/setup.md](docs/setup.md): developer environment
- [docs/deployment.md](docs/deployment.md): container deployment and rollback
- [docs/healthmax-incident-response.md](docs/healthmax-incident-response.md): incident roles, severities and playbooks (not yet exercised)
- [docs/publication-and-merge-review.md](docs/publication-and-merge-review.md): public-release and merge review
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md): third-party models, data and licences
- [CONTRIBUTING.md](CONTRIBUTING.md)

## Known limitations

- **Outstanding validation:** the 30 Phase 4 RAG reference cases and the 92 Phase 5 agent evaluation cases still
  need human review (all results are reported as draft), and real-world (UP-Fall) fall validation is outstanding.
- Notifications are in-app only (no e-mail, SMS or push) and there is no urgent-event escalation; threshold alerts
  are highlights, not clinical alarms.
- **Not production-ready**: no independent penetration test, clinical safety review or privacy/regulatory
  assessment; staging never deployed; encryption at rest of live volumes unproven (P7-13; backups are encrypted);
  the internet-facing proxy carries a HIGH finding with no upstream fix (E10, owner decision pending). See
  [docs/final-production-readiness-report.md](docs/final-production-readiness-report.md).
- **Outstanding: real-world validation of the fall-like event model.** The installed model is trained and
  evaluated on synthetic signals only, so its real-world accuracy is unknown; it is labelled synthetic everywhere
  (model pages, agent outputs) and every event requires human review. The UP-Fall pipeline is ready (see below).
- Agents: intent routing is keyword rules (3 of 40 draft-labelled cases misrouted), safety checks are lexical rules
  plus an optional LLM review, results don't stream (the UI polls real step states), external notifications are
  not implemented, and the agent evaluation labels have not been reviewed by a person yet; see
  docs/agent-evaluation.md.
- Document answers: verification is lexical, OCR text may contain recognition errors, English only, and the
  evaluation uses a small fictional corpus with draft (not yet human-reviewed) labels; see docs/rag-architecture.md.
- Activity recognition is not robust to device orientation or placement. It was trained on waist-worn phones
  and scores macro-F1 0.102 on pocket-worn WISDM data; see the model card.
- The installed fall-like event model is trained on **synthetic** signals. The UP-Fall pipeline is ready, but
  Google Drive throttled the download (519 of 561 trial files are present locally; none used for training yet); rerun `python -m healthmax_ml.datasets.download upfall` later, or
  save the authors' consolidated file as `ml/datasets/raw/upfall/CompleteDataSet.csv`, then retrain. Events
  are always held for human review.
- Anomaly detection was evaluated on simulated data only (3.3% false alarms per normal day statistical-only,
  6.4% combined).
- Out-of-range readings create in-app notifications for the patient and their care team (once per metric per day);
  they are highlights, not clinical alarms.
- Device ingestion authenticates as the patient (or a professional with access). Per-device API keys and
  vendor integrations (Fitbit, Apple Health, etc.) are not implemented.
- Trends aggregate in Python, which is fine for a year of 30-minute readings per metric. Very high-frequency
  data would need SQL-side aggregation or a time-series extension.
- E-mail verification, password reset and e-mail change are implemented and tested against a local mail sink;
  delivery through a real provider has not been tested. Registration still reveals whether an address is registered
  (409).
- Professional credentials are self-reported until an administrator marks them verified. The platform does not check licences against any registry.
- `docker-compose.yml` is for local and demo use and binds ports to `127.0.0.1` only. The production overlay, proxy and
  deployment workflow exist but have never been run against a real host.
