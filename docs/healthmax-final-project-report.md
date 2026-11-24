# HealthMax — Final project report (current state, 2026-11-23)

> **Status: NOT READY FOR PRODUCTION.** Locally validated demonstration with synthetic data only; staging never
> deployed; no independent security, clinical, ML or privacy validation. See
> [final-production-readiness-report.md](final-production-readiness-report.md). This report separates **implemented**,
> **locally verified**, **independently validated** (none) and **outstanding** work.

## 1. What HealthMax is

A health-tracking web application for patients, caregivers and healthcare professionals:
* readings, with their provenance;
* trends and thresholds;
* a 3D body explorer;
* document Q&A with citations;
* activity recognition, fall-like event detection and anomaly detection;
* multi-agent reports with human approval.

It is **informational decision support**. It is not a diagnostic, alarm or emergency system.

## 2. Architecture and technology

| Layer | Technology | Source |
|---|---|---|
| Frontend | Next.js 16 (App Router, Turbopack), React 19, TanStack Query, three.js / react-three-fiber; same-origin `/api/v1` rewrite | docs/architecture.md, docs/phase8-implementation-report.md |
| Backend | FastAPI (sync SQLAlchemy, Alembic, head `0008`), Argon2id, HS256 access tokens with server-side sessions, rotating `HttpOnly` refresh cookie | docs/architecture.md, docs/security.md |
| Data | PostgreSQL 16 + pgvector; Redis 7 (rate limits, pub/sub); SeaweedFS S3 object store (least-privilege identities) | docs/database-schema.md, docs/phase9-1-storage-security.md |
| ML | ONNX Runtime (CPU) serving; activity CNN; fall-like event detector; anomaly detection; checksummed artifacts | docs/MODEL_CARD.md, docs/ml.md |
| RAG | PDF processing with OCR fallback, fastembed embeddings, hybrid retrieval with optional re-ranking, grounded answers with page citations, prompt-injection neutralisation, local LLM (Ollama) | docs/rag-architecture.md, docs/retrieval-evaluation.md |
| Agents | LangGraph workflow of six specialised agents; a safety agent gates every release; bound human approvals before anything is recorded or shared | docs/agentic-architecture.md, docs/human-approval.md |
| Real time | Server-Sent Events with bearer authentication and 30 s session re-checks | docs/realtime.md |
| Edge and ops | Caddy proxy (TLS, HSTS, headers), Prometheus, Alertmanager (e-mail, TLS-only), Grafana (local-only), node-exporter | docs/phase9-observability.md, docs/phase9-4-network-security.md |
| Backups | `pg_dump` + object copy, age-encrypted to two recipients, isolated restore, off-host copy with object lock | docs/phase9-backup-restore.md |
| Supply chain | Digest-pinned images, Trivy gate, CycloneDX SBOM, keyless cosign signatures and SLSA provenance, fail-closed verification before SSH | docs/phase9-deployment-guide.md |

## 3. ML models and measured results (public or synthetic data; not clinical validation)

* **Activity recognition** (UCI-HAR, subject-disjoint, 9 test participants): served 1-D CNN, test accuracy 0.934,
  macro-F1 0.934; random-forest baseline 0.922. Cross-dataset: an accelerometer-only model falls from 0.874 to
  **0.102** on WISDM. It is not robust to wear position.
* **Fall-like events: synthetic data only.** No accuracy figure describes real falls. Every event needs human review.
  UP-Fall validation is outstanding (download 519/561).
* **Agents (draft labels):** intent accuracy 0.925, macro-F1 0.923 on 40 cases. All 92 cases and the 30 RAG cases are
  developer-labelled drafts, **not independently reviewed**.

Details, failure modes and bias considerations: docs/MODEL_CARD.md, docs/agent-evaluation.md,
docs/retrieval-evaluation.md.

## 4. Security controls (implemented and locally verified)

* **Authorization:**
  * one central access policy;
  * administrators get no health data;
  * caregivers are read-only;
  * professionals need a link, and verification for writes.
* **Sessions:** checked on every request, so logout, revocation and deactivation are immediate.
* **Verified locally:** live probe 78/78; no patient data in server HTML (79/79); upload validation; SSRF-free design;
  parameterised SQL.
* **Containers:** non-root, read-only, capability-free; monitoring bound to 127.0.0.1; startup refuses unsafe
  configuration; the preflight refuses reuse of development or cross-environment secrets.
* **Alerts:** authentication-abuse and authorization-probing alerts.
* **Further reading:** docs/phase9-3-independent-security-audit.md, docs/healthmax-security-and-privacy-summary.md.

## 5. CI/CD

* **Workflows:**
  * CI covers ML, backend (PostgreSQL and SQLite), frontend, ops configuration and Docker + E2E;
  * the deploy workflows are manual-only, with production gates;
  * a weekly security re-scan derives its image list from the pins, keeps all severities and runs an OSV
    cross-check.
* **Static validation:** actionlint clean.
* ~~**Has never run on GitHub.**~~ **Update 2026-11-24:**
  * CI has run on GitHub for PR #1.
  * The first run, on `cf4f0d1`, failed (4 tests, 1 ops step).
  * After the fixes, run 45361382801 on `a8b0d8f` passed all 5 jobs. Two end-to-end tests passed only on retry; the
    cause was found and fixed in the seventh commit (see [pr1-ci-failure-analysis.md](pr1-ci-failure-analysis.md)).
  * The deploy and re-scan workflows have never run.

## 6. Test evidence

[healthmax-final-test-evidence.md](healthmax-final-test-evidence.md).

## 7. Deployment history

* None: no staging or production deployment has ever happened.
* Integration commits `b1fa684`, `3d8d173` and `2ce8bbb` exist locally and are not pushed.

## 8. Known limitations and residual risks

* [healthmax-known-limitations.md](healthmax-known-limitations.md).
* [residual-risk-register.md](residual-risk-register.md).

## 9. Outstanding external dependencies

[healthmax-master-completion-tracker.md](healthmax-master-completion-tracker.md): S0–S14 and Phase 14.
