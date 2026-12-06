# HealthMax - Master completion tracker

> **Superseded on 2026-11-26** by [reports/final_completion/master_completion_tracker.md](../reports/final_completion/master_completion_tracker.md).
> This document is kept unchanged below as the historical record of the state up to that date.

Last updated: **2026-11-26**. Repository `Saipavanavsp/HealthMax` (**private**). `main` = `7e31e75`; integration branch
`phase9-integration` at `6c48772` (CI run 45587503573: all 5 jobs green) plus documentation commits listed on PR #1
(draft, not merged). Synthetic data only. **Status: NOT READY FOR PRODUCTION. Staging NOT DEPLOYED. No independent
review performed.**

| Status | Meaning |
|---|---|
| DONE | Done, with evidence (level noted: L local, CI GitHub Actions) |
| PARTIALLY DONE | Implemented with remaining limitations |
| READY | Locally actionable, not yet done |
| GATE | Waiting for the owner's explicit approval |
| BLOCKED | External party, resource or approval missing |
| NOT STARTED | Depends on earlier items |
| ACCEPTED RISK | Explicitly approved by the owner. **None so far** |

## Phase overview (1-17)

| Phase | Scope | Status | Evidence | Outstanding |
|---|---|---|---|---|
| 1 | Foundation: FastAPI, PostgreSQL, auth, roles, API | DONE (L, CI) | [architecture.md](architecture.md), [api.md](api.md) | - |
| 2 | Health monitoring: readings, provenance, units, trends, thresholds | DONE (L, CI) | [health-data.md](health-data.md) | - |
| 3 | ML: activity recognition, fall-like events, anomalies | DONE as built (L, CI) | [MODEL_CARD.md](MODEL_CARD.md) | Fall model synthetic-only; independent ML validation (14.3) |
| 4 | Document Q&A (RAG) with citations | DONE as built (L, CI) | [rag-architecture.md](rag-architecture.md), [retrieval-evaluation.md](retrieval-evaluation.md) | 30 cases developer-drafted (14.4) |
| 5 | Multi-agent workflows with safety agent and human approval | DONE as built (L, CI) | [agents.md](agents.md), [agent-evaluation.md](agent-evaluation.md) | 92 cases developer-drafted (14.4) |
| 6 | Notifications, live updates, UX | DONE (L, CI) | [notifications.md](notifications.md), [realtime.md](realtime.md) | - |
| 7 | Security hardening, privacy, recovery, performance, regression | DONE - internal review only (L) | [phase7-final-security-report.md](phase7-final-security-report.md) | Findings tracked in [residual-risk-register.md](residual-risk-register.md) |
| 8 / 8.1 | Redesign and anatomical 3D body explorer | DONE (L, CI) | [phase8-implementation-report.md](phase8-implementation-report.md) | - |
| 9 - 9.4 | Platform: monitoring, encrypted backups, TLS proxy, least privilege, signed deployments | DONE locally; deployment BLOCKED | [phase9-production-readiness-report.md](phase9-production-readiness-report.md) | Staging prerequisites (Phase 11) |
| 10 | Git integration and CI | DONE through 10.4 (CI green on `6c48772`); 10.5 merge **GATE** | Run 45587503573 | Green run on the PR head; owner merge decision ([publication-and-merge-review.md](publication-and-merge-review.md)) |
| 11 | Staging prerequisites | **Prepared; BLOCKED** | [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md) | S1-S14 need owner/operator/providers |
| 12 | Staging deployment | **Prepared; BLOCKED** | [staging-deployment-preparation.md](staging-deployment-preparation.md) | Phase 11; owner GATE |
| 13 | Remaining code-owned security and reliability work | **DONE in code (L, CI)**; infrastructure items BLOCKED | Phase 13 table | Real-infrastructure verification |
| 14 | Independent validation | **Package prepared; NOT STARTED** | [external-validation/README.md](external-validation/README.md) | Qualified external reviewers |
| 15 | Readiness assessment | DONE (assessment, nine areas): **NOT READY** | [final-production-readiness-report.md](final-production-readiness-report.md) | Re-assess after staging and reviews |
| 16 | Production release | **Gate prepared; prohibited** | [production-release-checklist.md](production-release-checklist.md) | 0 of 19 preconditions met |
| 17 | Handover documentation | DONE (current state, 2026-11-26) | Handover index below | Refresh after staging/production |

## Phase 10 - Git integration and CI

| # | Task | Status | Evidence |
|---|---|---|---|
| 10.1-10.3 | Verify, push `phase9-integration`, open PR #1 | DONE | PR #1 (draft) |
| 10.4 | GitHub Actions green on the Phase 13 code | **DONE for `6c48772`** | Run 45587503573: backend PostgreSQL + Redis 366, SQLite 361 / 5 skipped, hash-pinned install, `pip-audit` 0; ML 30 / 1; frontend 76, build, `npm audit` 0; ops (signing 14/14 with cosign 3.1.5, verifier 48/48, re-scan 10/10, preflight); Gitleaks, Trivy gate, SBOM, Playwright 18/18, 0 flaky |
| 10.4b | Green run on each later documentation commit | Recorded on PR #1 per commit | Never reuse an earlier commit's result |
| 10.5 | Merge into `main` | **GATE** | Mergeable, clean, fast-forward possible; recommendation in [publication-and-merge-review.md](publication-and-merge-review.md) §3 |

## Phase 11 - Staging prerequisites (S0-S14)

All items: **BLOCKED** on the owner, an operator, custodians, a repository administrator or paid providers.
Item-by-item list, the exact information required and verification: [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md).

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
| **P7-10** | E-mail verification and password reset | **DONE (L, CI)**; provider delivery BLOCKED (S7) | 33 backend + 11 frontend tests (CI); real SMTP/STARTTLS against a local sink across two replicas (L 2026-11-26) |
| **PR1-05** | Fixed-window rate limiter | **DONE (L, CI)** | Sliding window, atomic Redis script; exact across two processes (10 of 30 concurrent) |
| **P7-23** | Single-process recovery | **DONE in code (L, CI)**; staging drill pending | Leases + takeover verified with two processes (L 2026-11-26) |
| **P7-19** | Multi-replica capacity | **PARTIALLY DONE (L, CI)** | Shared state verified locally; load balancer, HA stores, replica load test outstanding |
| **E8** | Hash-pinned lockfiles | **DONE**: backend (L, CI); ML image and ML CI job (L, 2026-11-26; CI on next commit) | `--require-hashes`, `pip check`, `pip-audit` 0 in CI; ML: same versions, CI path 33/1 locally |
| **Email change** | E-mail change flow | **DONE (L, 2026-11-26; CI on next commit)** | 15 backend + 6 frontend tests; migration `0011` round trip; [email-verification-and-password-reset.md](email-verification-and-password-reset.md#e-mail-change-2026-11-26) |
| **E14** | cosign HIGHs | **DONE (L, CI)** | cosign 3.1.5; signing 14/14 in CI |
| **E10** | Proxy go-jose HIGH, no fix | **GATE (owner + reviewer)** | Decision report [§9](decisions/E10-proxy-go-jose-decision-record.md#9-decision-report-re-checked-2026-11-26): option C infeasible; upstream fix needs smallstep then Caddy releases |
| Proxy Alpine findings | OpenSSL/zlib MEDIUM/LOW | DONE (L, CI) | `apk upgrade` in the proxy image |
| **P7-13** | Encryption at rest | **BLOCKED (S13)**; preflight enforcement DONE (L, CI) | [phase9-4-encryption-at-rest.md](phase9-4-encryption-at-rest.md) |
| E3, E4, E11, E13 | Upstream image findings | Open, upstream | [image-vulnerability-rescan-2026-11-25.md](image-vulnerability-rescan-2026-11-25.md) |
| SeaweedFS 4.55 | Re-pin | **DONE (L, 2026-11-26)** | 0 findings any severity; isolated stores closed 3/3, least privilege 14/14, upgrade drill 20/20, live 23/23 ([supply-chain.md](supply-chain.md#seaweedfs-455-re-pin-2026-11-26)) |
| **SW-1** | Object-store volume slots 8/8 used (new) | **GATE (operator: disk sizing)** | Register SW-1 |
| E2, E7, E9 | ML training image | Open (offline image) | Next retraining |
| P7-16 | Dataset version recorded | **DONE (L, 2026-11-26)** | Served fall artifact `sha256:85d32fda6265d1a5`, reproduction verified; automatic for new runs |
| Registration enumeration | `register` answers 409 for existing addresses | GATE (product decision) | P7-10 document, "Limitations" |
| PR1-04 | Branch protection | **BLOCKED** (plan) | Owner: upgrade plan or make public |

## Phase 14 - Independent validation (mandatory before real patients)

| # | Task | Status | Package |
|---|---|---|---|
| 14.1 | Penetration test + retest | **BLOCKED** - no tester (package ready) | [security-review-pack.md](external-validation/security-review-pack.md), [penetration-test-checklist.md](external-validation/penetration-test-checklist.md) |
| 14.2 | Clinical safety review | NOT STARTED (package ready) | [clinical-safety-pack.md](external-validation/clinical-safety-pack.md) |
| 14.3 | ML validation | NOT STARTED (plan ready); UP-Fall download incomplete (519/561) | [ml-validation-plan.md](external-validation/ml-validation-plan.md) |
| 14.4 | Blind review of 30 RAG + 92 agent cases | NOT STARTED (protocol ready); labels stay draft | [rag-agent-blind-review.md](external-validation/rag-agent-blind-review.md) |
| 14.5 | Privacy and regulatory assessment | NOT STARTED (package ready) | [privacy-regulatory-pack.md](external-validation/privacy-regulatory-pack.md) |

## Remaining work by who can do it

| Cat. | Who / what is needed | Items | Status |
|---|---|---|---|
| **A** | Developers alone (no external party) | ~~ML training lock hashes; SeaweedFS 4.55 re-pin; e-mail change flow; P7-16 dataset versions~~ **done locally 2026-11-26** (commit and CI pending). Remaining: registration-enumeration change *once decided*; SW-1 store sizing *once decided* | READY after decisions |
| **B** | Owner approval | Merge PR #1; repository visibility and items P1-P5; E10 option (with reviewer); registration-enumeration behaviour; staging deployment go-ahead; production go-ahead (later) | GATE |
| **C** | Owner's accounts or credentials | GitHub `staging`/`production` environments, scoped secrets and reviewers (S9, S10); branch protection (PR1-04); deployment identity and SSH key (S11); DNS (S12); backup-key custodians (S2-S4) | BLOCKED |
| **D** | Payment | Server or cloud host; off-host backup storage with object lock; SMTP provider; possibly a GitHub plan upgrade (if the repository stays private and branch protection is wanted); managed PostgreSQL/Redis for HA | BLOCKED |
| **E** | Independent professionals | Penetration tester (14.1); clinicians (14.2); ML/biomedical-signal reviewer (14.3); two blind reviewers, one clinical (14.4); privacy and regulatory professionals (14.5); security reviewer for E10 | BLOCKED |
| **F** | Real staging infrastructure | Staging deploy and acceptance (12.1-12.4); encryption-at-rest evidence (P7-13); real e-mail delivery; alert delivery; off-host backup and restore; rollback drill; replica load test and fail-over drill (P7-19); keyless signing (S14) | BLOCKED |
| **G** | Production release authorization | All 19 preconditions in [production-release-checklist.md](production-release-checklist.md), then the owner's explicit release decision | Prohibited until then |

## Owner action checklist (one list, in dependency order)

1. **Decide PR #1**: allow the head commit's CI to finish green, mark the PR ready, merge ("Create a merge commit").
2. **Decide visibility** (independent of 1): public portfolio (decide P1-P5, add a licence, then enable branch
   protection) or private with the case study ([publication-and-merge-review.md](publication-and-merge-review.md)).
3. **Decide registration enumeration**: keep 409, or change to a uniform "check your inbox" answer. Also decide the
   object-store volume budget (SW-1).
4. **Staging resources** (C, D): a host (size per [phase9-production-architecture.md](phase9-production-architecture.md)), a domain and DNS, an SMTP provider with SPF/DKIM,
   off-host storage with object lock, two backup-key custodians, GitHub environments and secrets. Supply each item
   exactly as listed in [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md); never paste private
   keys into chat or source files.
5. **Approve the staging deployment** once the preflight passes on the real host.
6. **Engage reviewers** (E) with [external-validation/](external-validation/README.md); the security reviewer also
   answers E10 §6.1.
7. **Decide E10** (with the reviewer): A wait, B accept with conditions and expiry, or D managed edge.
8. **Name people** for incident lead, operator, security reviewer and privacy contact
   ([healthmax-incident-response.md](healthmax-incident-response.md)).
9. Only after 4-8 and a new readiness assessment: consider production (G).

## Phase 17 - Handover index (28 documents)

"Verified" is the date the content was last checked against the code or evidence; the source is where the facts come
from.

| # | Document | Path | Verified | Evidence source |
|---|---|---|---|---|
| 1 | Executive project report | [healthmax-final-project-report.md](healthmax-final-project-report.md) | 2026-11-25 | This tracker, CI runs |
| 2 | Architecture overview | [architecture.md](architecture.md) | 2026-11-25 | Code |
| 3 | Phase completion tracker | this document | 2026-11-26 | CI run 45587503573; local runs |
| 4 | Local setup guide | [setup.md](setup.md), [../README.md](../README.md) | 2026-11-26 | Local stack (9 services healthy) |
| 5 | Environment configuration | `.env.example`, [phase9-4-staging-environment.md](phase9-4-staging-environment.md) | 2026-11-25 | Preflight self-test (CI) |
| 6 | Docker deployment guide | [deployment.md](deployment.md) | 2026-11-25 | Compose config checks (CI) |
| 7 | Database migration guide | [database-schema.md](database-schema.md) | 2026-11-26 | Migration round trip and drift check (CI to `0010`; local to `0011`); head `0011` |
| 8 | Authentication and authorisation | [security.md](security.md), [email-verification-and-password-reset.md](email-verification-and-password-reset.md) | 2026-11-26 | Tests (CI); two-replica run (L) |
| 9 | ML model documentation | [MODEL_CARD.md](MODEL_CARD.md), [ml.md](ml.md) | 2026-11-25 | ML tests and artifact checksums (CI) |
| 10 | RAG documentation | [rag-architecture.md](rag-architecture.md), [document-processing.md](document-processing.md) | 2026-11-25 | Tests (CI) |
| 11 | Agent architecture and safety | [agentic-architecture.md](agentic-architecture.md), [agent-security.md](agent-security.md), [ai-safety.md](ai-safety.md) | 2026-11-25 | Tests (CI); draft evaluation |
| 12 | Security report | [healthmax-security-and-privacy-summary.md](healthmax-security-and-privacy-summary.md) | 2026-11-25 | Register, CI |
| 13 | Dependency and SBOM inventory | [supply-chain.md](supply-chain.md); SBOMs as CI artifacts of run 45587503573 | 2026-11-25 | CI |
| 14 | Vulnerability report | [image-vulnerability-rescan-2026-11-25.md](image-vulnerability-rescan-2026-11-25.md) | 2026-11-25 | Trivy 0.69.3 full severity |
| 15 | Staging checklist | [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md) | 2026-11-25 | Preflight |
| 16 | Deployment runbook | [healthmax-deployment-runbook.md](healthmax-deployment-runbook.md) | 2026-11-25 | Workflow review (never run on a host) |
| 17 | Rollback runbook | [healthmax-deployment-runbook.md#rollback](healthmax-deployment-runbook.md#rollback) | 2026-11-25 | Not exercised on a host |
| 18 | Backup and restore runbook | [phase9-backup-restore.md](phase9-backup-restore.md), [healthmax-disaster-recovery-runbook.md](healthmax-disaster-recovery-runbook.md) | 2026-11-23 | Encrypted drill (L) |
| 19 | Monitoring and alerting | [phase9-observability.md](phase9-observability.md) | 2026-11-23 | promtool rule tests (CI); delivery untested |
| 20 | Incident response | [healthmax-incident-response.md](healthmax-incident-response.md) | 2026-11-26 | Code (admin, alerts); never exercised |
| 21 | External review package | [external-validation/README.md](external-validation/README.md) | 2026-11-26 | - |
| 22 | Residual-risk register | [residual-risk-register.md](residual-risk-register.md) | 2026-11-26 | - |
| 23 | E10 decision record | [decisions/E10-proxy-go-jose-decision-record.md](decisions/E10-proxy-go-jose-decision-record.md) | 2026-11-26 | Go module proxy; scratch build; `go list -deps` |
| 24 | Privacy and data handling | [privacy.md](privacy.md), [external-validation/privacy-regulatory-pack.md](external-validation/privacy-regulatory-pack.md) | 2026-11-25 | Code; no legal assessment |
| 25 | Production release checklist | [production-release-checklist.md](production-release-checklist.md) | 2026-11-25 | 0 of 19 met |
| 26 | Known limitations | [healthmax-known-limitations.md](healthmax-known-limitations.md) | 2026-11-26 | - |
| 27 | Test evidence | [healthmax-final-test-evidence.md](healthmax-final-test-evidence.md) | 2026-11-26 | CI run 45587503573; local runs |
| 28 | Resume and portfolio summary | [portfolio/healthmax-case-study.md](portfolio/healthmax-case-study.md) | 2026-11-26 | CI run 45587503573; model card |

Also: readiness [final-production-readiness-report.md](final-production-readiness-report.md); publication and merge
[publication-and-merge-review.md](publication-and-merge-review.md); multi-replica [multi-replica.md](multi-replica.md);
third-party material [../THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
