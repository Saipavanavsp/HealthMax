# HealthMax - Master completion tracker

Last updated: **2026-11-25**. Repository `Saipavanavsp/HealthMax` (**private**). `main` = `7e31e75`; integration branch
`phase9-integration` with PR #1 (draft, not merged). Synthetic data only. **Status: NOT READY FOR PRODUCTION. Staging
NOT DEPLOYED.**

| Status | Meaning |
|---|---|
| DONE | Done, with evidence (level noted: L local, CI GitHub Actions) |
| PARTIALLY DONE | Implemented with remaining limitations |
| READY | Locally actionable, not yet done |
| GATE | Waiting for the owner's explicit approval |
| BLOCKED | External party, resource or approval missing |
| NOT STARTED | Depends on earlier items |

## Phase overview (1-17)

| Phase | Scope | Status | Evidence | Outstanding |
|---|---|---|---|---|
| 1 | Foundation: FastAPI, PostgreSQL, auth, roles, API | DONE (L, CI) | [architecture.md](architecture.md), [api.md](api.md) | - |
| 2 | Health monitoring: readings, provenance, units, trends, thresholds | DONE (L, CI) | [health-data.md](health-data.md) | - |
| 3 | ML: activity recognition, fall-like events, anomalies | DONE as built (L, CI) | [MODEL_CARD.md](MODEL_CARD.md) | Fall model synthetic-only; independent ML validation (14.3) |
| 4 | Document Q&A (RAG) with citations | DONE as built (L) | [rag-architecture.md](rag-architecture.md), [retrieval-evaluation.md](retrieval-evaluation.md) | 30 cases developer-drafted (14.4) |
| 5 | Multi-agent workflows with safety agent and human approval | DONE as built (L, CI) | [agents.md](agents.md), [agent-evaluation.md](agent-evaluation.md) | 92 cases developer-drafted (14.4) |
| 6 | Notifications, live updates, UX | DONE (L, CI) | [notifications.md](notifications.md), [realtime.md](realtime.md) | - |
| 7 | Security hardening, privacy, recovery, performance, regression | DONE - internal review only (L) | [phase7-final-security-report.md](phase7-final-security-report.md) | Findings tracked in [residual-risk-register.md](residual-risk-register.md) |
| 8 / 8.1 | Redesign and anatomical 3D body explorer | DONE (L, CI) | [phase8-implementation-report.md](phase8-implementation-report.md) | - |
| 9 - 9.4 | Platform: monitoring, encrypted backups, TLS proxy, least privilege, signed deployments; fixes and audits | DONE locally; deployment BLOCKED | [phase9-production-readiness-report.md](phase9-production-readiness-report.md) | Staging prerequisites (Phase 11) |
| 10 | Git integration and CI | DONE through 10.4 (CI green on `6a0a231`); 10.5 merge GATE | Run 45426299673 attempt 2 | Green CI on the Phase 13 commit; owner merge decision |
| 11 | Staging prerequisites | **Prepared; BLOCKED** | [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md) | S1-S14 need owner/operator/providers |
| 12 | Staging deployment | **Prepared; BLOCKED** | [staging-deployment-preparation.md](staging-deployment-preparation.md) | Phase 11; owner GATE |
| 13 | Remaining code-owned security and reliability work | **DONE / PARTIALLY DONE (L)** - see below | This tracker, Phase 13 table | CI on the new commit; items needing infrastructure |
| 14 | Independent validation | **Package prepared; NOT STARTED** | [external-validation/README.md](external-validation/README.md) | Qualified external reviewers |
| 15 | Readiness assessment | DONE (assessment): **NOT READY** | [final-production-readiness-report.md](final-production-readiness-report.md) | Re-assess after staging and reviews |
| 16 | Production release | **Gate prepared; prohibited** | [production-release-checklist.md](production-release-checklist.md) | 0 of 19 preconditions met |
| 17 | Handover documentation | DONE (current-state) | Section below | Refresh after staging/production |

## Phase 10 - Git integration and CI

| # | Task | Status | Evidence |
|---|---|---|---|
| 10.1-10.3 | Verify, push `phase9-integration`, open PR #1 | DONE | PR #1 (draft) |
| 10.4 | GitHub Actions green | **DONE for `6a0a231`** | Run 45426299673 attempt 2: backend, ML, frontend, ops (signing 14/14), Docker/supply chain/E2E (Gitleaks clean, Trivy gate, SBOM, Playwright 18/18, 0 flaky) |
| 10.4b | CI green on the Phase 13 commit | NOT STARTED | Needs the commit pushed and its run verified |
| 10.5 | Merge into `main` | **GATE** | Owner decision; branch protection unavailable on the current plan (PR1-04) |

## Phase 11 - Staging prerequisites (S0-S14)

All items: **BLOCKED** on the owner, an operator, custodians, a repository administrator or paid providers.
Item-by-item list, verification method and tooling: [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md).
Prepared in code (2026-11-25): account e-mail settings in the templates and production overlay, preflight sections
"Account e-mail" and "Encryption at rest", `SMTP_PASSWORD` no-reuse check.

## Phase 12 - Staging deployment

| # | Task | Status |
|---|---|---|
| 12.0 | Workflow review and local rehearsal | DONE (L): [staging-deployment-preparation.md](staging-deployment-preparation.md); smoke test extended |
| 12.1 | Pre-deployment checks on the real environment | BLOCKED (Phase 11) |
| 12.2 | Deploy staging | GATE (owner) after 12.1 |
| 12.3 | Post-deployment validation | NOT STARTED |
| 12.4 | Staging acceptance report | NOT STARTED |

## Phase 13 - Remaining security and reliability work

| # | Item | Status | Evidence / next step |
|---|---|---|---|
| E1 | Frontend dev-dependency advisory | DONE (L, CI) | `npm audit` 0 |
| P93-02, P10-01 | Scanner discrepancy; re-scan drift | DONE (L, CI) | Register |
| **P7-10** | E-mail verification and password reset | **DONE (L)** - delivery BLOCKED (S7) | [email-verification-and-password-reset.md](email-verification-and-password-reset.md); 33 backend + 11 frontend tests |
| **PR1-05** | Fixed-window rate limiter | **DONE (L)** | Sliding window, atomic Redis script; boundary, concurrency and multi-instance tests |
| **P7-23** | Single-process recovery | **DONE in code (L)**; staging drill pending | Work leases + takeover sweep ([multi-replica.md](multi-replica.md)) |
| **P7-19** | Multi-replica capacity | **PARTIALLY DONE (L)** | Shared limits and leases; load balancer, HA stores, replica load test outstanding |
| **E8** | Hash-pinned backend lockfiles | **DONE (L)**; ML training lock pending | Identical versions; `--require-hashes`; `pip check`; `pip-audit` 0 |
| **E14** | cosign HIGHs | **DONE (L)** | Re-pinned to v3.1.5 (signature verified; signing test 13/13) |
| **E10** | Proxy go-jose HIGH, no fix | **Decision record prepared; owner decision (GATE)** | [decisions/E10-proxy-go-jose-decision-record.md](decisions/E10-proxy-go-jose-decision-record.md); reachability corrected (internal-CA path) |
| Proxy Alpine findings | OpenSSL/zlib MEDIUM/LOW | DONE (L) | `apk upgrade` in the proxy image |
| **P7-13** | Encryption at rest | **BLOCKED (S13)**; preflight enforcement DONE (L) | [phase9-4-encryption-at-rest.md](phase9-4-encryption-at-rest.md) |
| E3, E4, E11, E13 | Upstream image findings | Open, upstream | [image-vulnerability-rescan-2026-11-25.md](image-vulnerability-rescan-2026-11-25.md) |
| SeaweedFS 4.55 | 0 findings upstream | READY (candidate re-pin; needs the isolated-store tests) | Re-scan report |
| E2, E7, E9 | ML training image | Open (offline image) | Next retraining |
| P7-16 | Dataset version recorded | Open | With ML validation |
| Registration enumeration | `register` answers 409 for existing addresses | READY (needs a product decision) | P7-10 document, "Limitations" |
| PR1-04 | Branch protection | **BLOCKED** (plan) | Owner: upgrade plan or make public |

## Phase 14 - Independent validation (mandatory before real patients)

| # | Task | Status | Package |
|---|---|---|---|
| 14.1 | Penetration test + retest | NOT STARTED (package ready) | [security-review-pack.md](external-validation/security-review-pack.md) |
| 14.2 | Clinical safety review | NOT STARTED (package ready) | [clinical-safety-pack.md](external-validation/clinical-safety-pack.md) |
| 14.3 | ML validation | NOT STARTED (plan ready); UP-Fall download incomplete (519/561) | [ml-validation-plan.md](external-validation/ml-validation-plan.md) |
| 14.4 | Blind review of 30 RAG + 92 agent cases | NOT STARTED (protocol ready); labels stay draft | [rag-agent-blind-review.md](external-validation/rag-agent-blind-review.md) |
| 14.5 | Privacy and regulatory assessment | NOT STARTED (package ready) | [privacy-regulatory-pack.md](external-validation/privacy-regulatory-pack.md) |

## Phase 15 / 16

* 15: [final-production-readiness-report.md](final-production-readiness-report.md) - **NOT READY**; six separate
  assessments.
* 16: [production-release-checklist.md](production-release-checklist.md) - prepared, not executed; production
  prohibited.

## Phase 17 - Handover documents (current state, 2026-11-25)

| Topic | Document |
|---|---|
| Overview and architecture | [healthmax-final-project-report.md](healthmax-final-project-report.md), [architecture.md](architecture.md) |
| Local setup, environment, Compose | [setup.md](setup.md), [deployment.md](deployment.md), `.env.example` |
| Migrations | [database-schema.md](database-schema.md); migrations `backend/migrations/versions/` (head `0010`) |
| ML training and evaluation | [ml.md](ml.md), [MODEL_CARD.md](MODEL_CARD.md) |
| RAG processing and evaluation | [document-processing.md](document-processing.md), [retrieval-evaluation.md](retrieval-evaluation.md) |
| Agents and safety | [agentic-architecture.md](agentic-architecture.md), [agent-security.md](agent-security.md), [ai-safety.md](ai-safety.md) |
| Authentication and authorisation | [security.md](security.md), [email-verification-and-password-reset.md](email-verification-and-password-reset.md) |
| Multi-replica operation | [multi-replica.md](multi-replica.md) |
| Backup and restore | [phase9-backup-restore.md](phase9-backup-restore.md) |
| Monitoring and alerting | [phase9-observability.md](phase9-observability.md) |
| Deployment, rollback, operations, DR | [healthmax-deployment-runbook.md](healthmax-deployment-runbook.md), [healthmax-operations-runbook.md](healthmax-operations-runbook.md), [healthmax-disaster-recovery-runbook.md](healthmax-disaster-recovery-runbook.md) |
| Security summary | [healthmax-security-and-privacy-summary.md](healthmax-security-and-privacy-summary.md) |
| Dependency and image inventory | [supply-chain.md](supply-chain.md), [image-vulnerability-rescan-2026-11-25.md](image-vulnerability-rescan-2026-11-25.md) |
| Residual risks | [residual-risk-register.md](residual-risk-register.md) |
| External validation package | [external-validation/README.md](external-validation/README.md) |
| Staging prerequisites / production gate | [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md), [production-release-checklist.md](production-release-checklist.md) |
| Known limitations, troubleshooting | [healthmax-known-limitations.md](healthmax-known-limitations.md), [healthmax-operations-runbook.md](healthmax-operations-runbook.md) |
| Test evidence and dates | [healthmax-final-test-evidence.md](healthmax-final-test-evidence.md) |

## Next decisions (owner)

1. Approve the CI run of the Phase 13 commit as the basis for review; decide on merging PR #1 (10.5).
2. E10 decision (production only).
3. Staging resources and providers (Phase 11); engage independent reviewers (Phase 14).
4. Registration-enumeration product decision; SeaweedFS 4.55 re-pin test.
