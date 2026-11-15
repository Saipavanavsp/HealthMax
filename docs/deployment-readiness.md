# Deployment readiness (re-assessed at Phase 7 completion, 2026-11-15)

| Dimension | Status |
| --- | --- |
| Local demonstration | **Ready** with simulated or synthetic data on a single machine |
| Technical validation | **Internal only**: full automated regression passes on the final code (saved evidence in `security-reports/stage11/`); no independent validation |
| Production | **Not ready. Not for real patients or real health data.** Blockers: [production-readiness-checklist.md](production-readiness-checklist.md) |

HealthMax AI is not a medical device and has no clinical validation. Consolidated Phase 7 evidence:
[phase7-final-security-report.md](phase7-final-security-report.md); per-phase status:
[phase7-validation-matrix.md](phase7-validation-matrix.md); remaining risks: [residual-risk-register.md](residual-risk-register.md).

## What is verified

| Area | Evidence (Phase 7 full regression, 2026-11-15; Stage 10 run in [regression-testing.md](regression-testing.md), identical saved re-run in `security-reports/stage11/`) |
| --- | --- |
| Backend tests | 272 passed on PostgreSQL 16 + pgvector (0 failed, 0 skipped); 270 passed + 2 PostgreSQL-only skips on SQLite |
| Static checks | ruff (lint + format) and mypy clean (backend and ML); ESLint, `tsc` clean |
| Frontend | 54 unit tests passed; production build clean |
| End to end | 8 Playwright flows passed against the hardened Docker Compose stack with local `qwen3:8b` (auth, monitoring, ML, documents, agents and approvals, live notifications and care centre, phone layout, and professional dashboard / polling fallback / printing / access revocation) |
| ML | 34 package tests passed; every artifact checksum-verified, tampered artifact refused; every served model ran inference; CUDA output matches CPU on the RTX 5050 |
| Migrations | empty database base → head → base → head (twice) and head → -1 → head on a copy of the development data; `alembic check`: no drift |
| Resilience and security (live) | recovery drill 9/9 scenarios; live probe 10 PASS + 1 expected development finding; AI red-team 8/8 with `qwen3:8b` |
| Dependencies (Phase 7 Stage 9, 2026-11-15) | Python locked (`requirements*.lock`) and every image pinned by digest. pip-audit on the exact installed sets: backend runtime 0 and dev 0 known vulnerabilities; npm audit production 0 (dev: 7 moderate, one root cause, exception E1). Trivy: frontend image 0 findings, backend image 0 fixable; unfixed upstream items documented as exceptions E3–E5. Gitleaks: no secrets in tracked files. CycloneDX SBOMs for every image and lockfile. See [supply-chain.md](supply-chain.md) |
| Container hardening | Non-root users, no language package managers (pip, npm, yarn) in runtime images (the OS package manager remains but cannot run: non-root, read-only, no capabilities), code read-only for the app, read-only root filesystems, `cap_drop: [ALL]`, `no-new-privileges`, resource limits, health checks; verified with the recovery drill, functional smoke tests and Playwright |
| Health checks | `/healthz`; `/readyz` covers database, Redis, models and agent checkpoints |

## Outstanding before any production use

| # | Item | Status |
| --- | --- | --- |
| 1 | **Real-world fall validation** (UP-Fall): the fall-like event model is trained and evaluated on synthetic signals only | Outstanding; labelled synthetic everywhere and every event requires human review |
| 2 | **Phase 4 RAG evaluation**: 30 reference cases need independent human review | Outstanding; results reported as draft |
| 3 | **Phase 5 agent evaluation**: 92 cases need human review | Outstanding; results reported as draft |
| 4 | Clinical safety review, regulatory classification, data-protection assessment (HIPAA/GDPR or local equivalent) | Not started; no compliance is claimed |
| 5 | CI has never run on this code: 0 commits, no remote, no git author identity | Steps in [production-readiness-checklist.md](production-readiness-checklist.md#git-and-ci) |
| 6 | Production infrastructure (managed PostgreSQL with pgvector, Redis with TLS, private object storage, HTTPS, secrets manager, backups, monitoring/alerting, log retention) | Phase 8; see [deployment.md](deployment.md) |
| 7 | E-mail delivery (verification, password reset) | Not implemented |
| 8 | External notification channels (e-mail/SMS/push) and an escalation policy for urgent events | Not implemented by design; in-app only |
| 9 | **Independent penetration test** | Outstanding. Phase 7 ran an internal review and automated scans only ([penetration-testing.md](penetration-testing.md)); load and recovery tests ran on one machine ([performance-testing.md](performance-testing.md), [recovery-testing.md](recovery-testing.md)) |
| 10 | Security hardening phase (Phase 7) | Complete (Stages 1–11): internal review only; open findings P7-07, P7-10, P7-13, P7-16 ([residual-risk-register.md](residual-risk-register.md)) |
| 11 | Supply-chain exceptions E1–E9: unfixed upstream vulnerabilities (Debian packages in the backend image, PostgreSQL and SeaweedFS images), lockfiles without hashes | Accepted for local use; production needs managed PostgreSQL/object storage, hash-pinned builds and a monthly re-pin/re-scan routine ([supply-chain.md](supply-chain.md)) |
| 12 | Git history: the repository has no commits, and the staged index is a Phase 1 snapshot | Commit after review, then CI scans the history (`.gitleaks.toml`) |
| 13 | Backup and restore; multi-replica workflow recovery | No backup procedure; startup recovery assumes one backend process ([recovery-testing.md](recovery-testing.md)) |

## Configuration checks for a production-like deployment

- `ENVIRONMENT=production`, `COOKIE_SECURE=true`, strong `JWT_SECRET_KEY`, exact `CORS_ORIGINS`.
- `REDIS_URL` set (required for live updates across processes and for shared rate limits).
- A reverse proxy that does not buffer `text/event-stream`, with idle timeouts above 15 s ([realtime.md](realtime.md)).
- `LLM_EXTERNAL_PROCESSING_APPROVED` stays `false` unless agreements for health data exist; `LANGSMITH_TRACING_APPROVED`
  and `AGENT_EXTERNAL_RESEARCH_APPROVED` likewise.
- `RUN_MIGRATIONS=false` on replicas; run migrations once per release.

## Known limitations that affect users

- Agent intent routing is keyword rules; safety checks are lexical rules plus an optional LLM review.
- Activity recognition is not robust to device placement; anomaly detection was evaluated on simulated data only.
- Threshold alerts are highlights based on thresholds the patient or a professional configured; they are not
  clinical alarms.
- Live updates are best effort: if the stream is down, pages fall back to polling (bell every 60 s, workflow
  progress every 1 s).
