# HealthMax - external validation package (Phase 14)

Prepared 2026-11-25 for **qualified, independent reviewers**. It lets each reviewer start without the development
history. **No independent review of any kind has been performed.** Every result in the repository was produced by the
developers on synthetic or public data; labels and evaluation cases are developer-drafted.

## What HealthMax is - and is not

* A **local, synthetic-data demonstration** of a health-tracking web application for patients, caregivers and
  healthcare professionals: readings and trends, a 3D body explorer, document Q&A with citations, activity
  recognition, fall-like event detection, anomaly detection, and multi-agent reports with human approval.
* **Informational decision support only.** Not a diagnostic, alarm, monitoring or emergency system. Not clinically
  validated. Not production-ready. **It must not be used with real patient data.** No regulatory compliance is
  claimed.

## Package contents

| Review | Pack | Reviewer |
|---|---|---|
| 14.1 Security / penetration test | [security-review-pack.md](security-review-pack.md), [penetration-test-checklist.md](penetration-test-checklist.md) | Qualified penetration tester (independent of the developers) |
| 14.2 Clinical safety | [clinical-safety-pack.md](clinical-safety-pack.md) | Clinicians with patient-safety / hazard-analysis experience |
| 14.3 ML validation | [ml-validation-plan.md](ml-validation-plan.md) | ML / biomedical-signal specialist with lawful dataset access |
| 14.4 RAG and agent evaluation review | [rag-agent-blind-review.md](rag-agent-blind-review.md) | At least two independent reviewers (one clinical) |
| 14.5 Privacy and regulatory | [privacy-regulatory-pack.md](privacy-regulatory-pack.md) | Privacy and medical-device / health-regulation professionals for the target jurisdiction |
| Shared | [api-and-data-inventory.md](api-and-data-inventory.md) (generated), [../residual-risk-register.md](../residual-risk-register.md), [../final-production-readiness-report.md](../final-production-readiness-report.md) | all |

## Ground rules for every reviewer

1. Use only synthetic data (the app's simulator, the fictional PDFs) or public datasets under their licences.
2. Work on a local stack or an isolated staging environment provided by the owner - never against third parties.
3. Record your name, qualification, dates, the exact commit SHA and image digests reviewed.
4. Report findings to the owner; the developers fix, and you re-test (retest evidence is part of the result).
5. Your conclusion is yours: the packs list questions, not expected answers.

## Getting the system running (about 20 minutes)

`docs/setup.md`: copy `.env.example` to `.env`, generate the secrets it lists, `docker compose up -d --build`, open
`http://localhost:3000`. Synthetic data: `POST /api/v1/health/simulate` from a patient account, or the UI's "simulate"
action. Local LLM: Ollama (`LLM_PROVIDER=ollama`) or `LLM_PROVIDER=none` (AI answers disabled, everything else works).

## State of the evidence (updated 2026-11-26)

| Kind | Status |
|---|---|
| Local verification (developers) | Extensive: backend 365-366 tests on PostgreSQL + Redis, frontend 76 unit tests, Playwright 18 E2E, live security probes, red-team scripts, recovery drills |
| GitHub CI | All 5 jobs green on `6c48772` (run 45587503573), which includes P7-10, PR1-05, P7-19/23 and E8. Later documentation-only commits are listed on PR #1 with their own runs |
| Two-replica check (local, 2026-11-26) | 34/34: shared limits, registration race, real SMTP/STARTTLS verification and reset, lease takeover, Redis outage ([../multi-replica.md](../multi-replica.md#local-two-replica-verification-2026-11-26)) |
| External validation | **None** |
| Staging | **Not deployed** |
| Production | **Not deployed; prohibited** |
