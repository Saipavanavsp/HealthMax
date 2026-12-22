# HealthMax AI - project case study

*Verified 2026-11-26. Sources: GitHub Actions run 45587503573 on commit `6c48772`, [docs/MODEL_CARD.md](../MODEL_CARD.md),
[docs/multi-replica.md](../multi-replica.md), [docs/final-production-readiness-report.md](../final-production-readiness-report.md).*

> **A synthetic-data demonstration, not a medical device.** HealthMax has not been clinically validated, has not had
> an independent security or privacy review, is not deployed anywhere and must not be used with real patient data.

## The project in one paragraph

HealthMax is a full-stack health-monitoring and decision-support web application for patients, caregivers and
healthcare professionals, built from an empty repository. It combines health readings with unit conversion and
plausibility checks, three ML models (activity recognition, fall-like event detection, personal-baseline anomaly
detection), citation-grounded question answering over uploaded PDFs, and a multi-agent assistant whose outputs pass
a safety check and, where they record or share information, wait for human approval. Consent, care-team access grants
and an audit log govern who can see what.

## Architecture

```
Browser -> Next.js 16 (React 19, TypeScript) -> FastAPI (Python 3.11) -> PostgreSQL 16 + pgvector
                                                    |                  -> Redis 7 (rate limits, live updates, locks)
                                                    |                  -> S3-compatible object store (documents)
                                                    +-> ONNX models, local LLM (Ollama) or none, LangGraph agents
Caddy (TLS, headers) in front; Prometheus, Alertmanager and Grafana for monitoring; encrypted backups.
```

* **API:** 114 operations, 30 database tables, 10 Alembic migrations.
* **Roles:** patient, caregiver, healthcare professional, administrator (who cannot read health data).

## Engineering highlights

* **Security:** Argon2id passwords; short-lived access tokens with rotating, hashed refresh tokens; e-mail
  verification and password reset with single-use hashed tokens and atomic redemption; sliding-window rate limits
  shared through Redis; least-privilege database and object-store identities; strict Content-Security-Policy;
  non-root, read-only containers.
* **AI safety:** documents are treated as data (prompt-injection defences); every answer cites its page; a
  fail-closed safety agent; approvals bound to the approver, a content hash and an expiry; every fall-like event
  needs human review.
* **Reliability:** background jobs run under database leases with heartbeat and takeover. This was verified with two
  separate API processes: when a worker stopped, exactly one survivor resumed its job, with no duplicate work. Redis
  outages degrade to per-process limits instead of failing.
* **Supply chain:** hash-pinned Python dependencies, digest-pinned images, cosign signing with SBOM and provenance,
  Trivy and Gitleaks in CI, weekly re-scan, and a documented exception register for unfixed upstream findings.
* **Testing:** CI runs 5 jobs on every commit: backend on SQLite and on PostgreSQL with real Redis, ML, frontend,
  operations config, and a Docker supply-chain job that ends in Playwright end-to-end tests.

## Verified results

| Area | Result | Evidence level |
|---|---|---|
| Backend tests | 366 passed (PostgreSQL + Redis); 361 passed / 5 PostgreSQL-only skips (SQLite) | GitHub CI |
| Frontend | 76 unit tests; lint, types, production build; `npm audit` 0 | GitHub CI |
| End-to-end | Playwright 18/18, 0 flaky | GitHub CI |
| ML package | 30 passed / 1 skipped; model artifact checksums verified | GitHub CI |
| Image signing | 14/14 | GitHub CI |
| Two API processes, shared state | 34/34 checks (rate limits, registration race, real SMTP with STARTTLS, lease takeover, Redis outage) | Local |
| Activity recognition (UCI HAR, participant-disjoint test set) | 1-D CNN: test macro-F1 **0.934** | Local, developer-run |
| Same task on a different dataset (WISDM, phone in pocket) | macro-F1 **0.102**: not robust to how the phone is worn | Local, developer-run |
| Fall-like events | Trained on **synthetic** signals only; real-world accuracy unknown | - |
| Anomaly detection | Simulated data only; about 3-6% false alarms per normal day | Local, developer-run |

All results are the developer's own. RAG and agent evaluation labels (30 + 92 cases) are developer-drafted and not
yet independently reviewed.

## What is not done (deliberately stated)

* No independent penetration test, clinical safety review, ML validation or privacy/regulatory assessment.
* Never deployed to staging or production; the deployment pipeline is prepared but unexercised.
* One HIGH vulnerability in the edge proxy has no upstream fix (decision record prepared).
* Production readiness: **NOT READY**.

## Resume bullets (accurate as of 2026-11-26)

* Built **HealthMax AI**, a full-stack health decision-support demo (Next.js 16, FastAPI, PostgreSQL/pgvector, Redis,
  Docker). It has 114 API operations, role-based access with patient consent and care-team grants, and an audit log.
  All data is synthetic.
* Implemented citation-grounded document Q&A: hybrid pgvector + full-text retrieval, page-level citations and
  prompt-injection defences. Also built a LangGraph multi-agent assistant with a fail-closed safety agent and bound
  human approvals.
* Trained and served ONNX activity-recognition models (1-D CNN, test macro-F1 0.934 on UCI HAR). Documented their
  failure to generalise across devices (macro-F1 0.102 on WISDM) in a model card.
* Hardened the platform with Argon2id, rotating refresh tokens, e-mail verification and reset with single-use
  tokens, and Redis sliding-window rate limits. Added least-privilege database roles, encrypted backups, signed
  images with SBOMs, and hash-pinned dependencies.
* Built CI with 5 GitHub Actions jobs: 366 backend tests on PostgreSQL + Redis, 76 frontend tests, 18 Playwright
  end-to-end tests, Trivy and Gitleaks. Verified multi-replica job takeover with two live API processes.

## Links

* Code: the GitHub repository is currently **private**; access on request. (Do not put a private-repository link on a
  resume: it opens as 404 for everyone else.)
