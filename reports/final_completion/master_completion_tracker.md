# HealthMax - Master completion tracker (authoritative from 2026-11-26)

Supersedes `docs/healthmax-master-completion-tracker.md` (kept as history). Code reference: branch
`phase9-integration`, HEAD `06fecf5` + uncommitted changes of 2026-11-26 (see FINAL_EXECUTION_SUMMARY.md).
CI reference: run 45587503573 on `6c48772` (the last pushed commit).

Statuses: **Complete** (verified by evidence incl. CI) - **Complete locally** (not externally verified) -
**In progress** - **Blocked - owner** - **Blocked - external professional** - **Not started** - **Accepted risk**
(requires documented approval; there are none).

## 1. Tasks

| ID | Description | Owner | Status | Evidence | Depends on | Risk | Next action |
|---|---|---|---|---|---|---|---|
| P01 | Backend foundation, auth, roles, API | Dev | Complete | CI 45587503573; local 368/363 | - | Low | - |
| P02 | Health data, trends, thresholds | Dev | Complete | CI; `test_health_api.py`, monitoring tests | - | Low | - |
| P03 | ML models (HAR, fall-like, anomaly) as built | Dev | Complete locally (as built) | ML 33/1 CI path, 37 in image; artifacts verified | - | **High (clinical)**: synthetic fall data | V-03 |
| P04 | Document Q&A with citations | Dev | Complete | CI; RAG/document tests | - | Medium | V-04 |
| P05 | Agents, safety agent, bound approvals | Dev | Complete | CI; agent safety/bypass tests | - | High (clinical) | V-04, V-02 |
| P06 | Notifications and live updates | Dev | Complete | CI incl. real Redis | - | Low | - |
| P07 | Security hardening (internal) | Dev | Complete locally | docs/phase7-final-security-report.md | - | Medium | V-01 |
| P08 | Redesign, 3D explorer, no-WebGL fallback | Dev | Complete | CI e2e 18/18; local 18/18 | - | Low | - |
| P09 | Monitoring, backups, signed deployments | Dev | Complete locally | promtool; drills (2026-11-23); compose checks | - | Medium | S-series |
| T10.1 | Push the 6 local commits + this mission's changes | **Owner** | Blocked - owner | `git status`: ahead 6, uncommitted changes | owner authorization | Low | Authorize commit + push |
| T10.2 | Green CI on the exact final commit | Dev | Not started | - | T10.1 | Medium | Run, fix, re-run |
| T10.3 | Mark PR #1 ready, merge to `main` (merge commit) | **Owner** | Blocked - owner | PR #1 draft, mergeable | T10.2 | Low | Merge decision |
| T10.4 | Branch protection / required checks (PR1-04) | **Owner** | Blocked - owner | HTTP 403 on current plan | plan or visibility | Medium | Upgrade plan or make public (owner) |
| S01-S14 | Staging prerequisites (host, DNS, TLS, SMTP, secrets, keys, off-host storage, environments) | **Owner** + operator | Blocked - owner | [staging_prerequisites.md](staging_prerequisites.md) | payment, accounts | High | Provide resources |
| T12 | Deploy and validate staging | Dev + operator | Blocked - owner | Checklist ready; nothing deployed | S01-S14, T10.3, owner go-ahead | High | After S-items |
| E8 | Hash-pinned locks (backend, ML) | Dev | Complete locally (backend: Complete) | supply-chain.md; image = lock 132/132 | T10.2 for ML | Low | CI |
| P7-10 | E-mail verification, reset | Dev | Complete (code); delivery Blocked - owner | 33 tests; CI | S7 | Medium | Real provider test |
| EC | E-mail change flow | Dev | Complete locally | 15 backend + 6 frontend tests | T10.2 | Low | CI |
| SW-4.55 | SeaweedFS 4.55 re-pin | Dev | Complete locally | isolated + live tests | T10.2 | Low | CI |
| P7-16 | Fall dataset version recorded | Dev | Complete locally | reproduction exact; 3 tests | T10.2 | Low | CI |
| SW-1 | Object-store capacity: monitoring and configurable cap | Dev | Complete locally | script 15 tests; promtool; isolated reproduction + recovery | - | Medium | - |
| SW-1b | Object-store budget value per environment | **Owner** | Blocked - owner | [owner_decisions.md](owner_decisions.md) B | staging host disk | Medium | Decide |
| DA | Registration response (decision A) | **Owner** | Blocked - owner | owner_decisions.md A | - | Medium | Decide; then ~1 day dev |
| AE2 | Lockout 423 reveals existing accounts (AUTH-ENUM-2) | **Owner** (product) | Not started | security review | - | Low | Decide with A |
| E10 | Proxy go-jose v3 HIGH, no upstream fix | **Owner** + security reviewer | Blocked - owner | decision record §9; re-checked 2026-11-26 | V-01 reviewer | **High (prod)** | Decision C |
| E15 | Redis OpenSSL HIGH (fix in Alpine, no rebuilt image) | Dev | In progress (tracking) | today's scan | upstream | Low | Re-pin when rebuilt |
| E16 | x/crypto GO-2026-5932 (unrated) in SeaweedFS, node-exporter | Dev | In progress (tracking) | today's scan | upstream | Low | Re-check |
| P7-13 | Encryption at rest | Operator | Blocked - owner | preflight BLOCKED without evidence | S13 | **High with real data** | Encrypted volumes/managed services |
| P7-19 | Multi-replica capacity | Operator + dev | In progress | two-process 34/34 local | staging, LB | Medium | Replica load test |
| V-01 | Penetration test + retest | **External** | Blocked - external professional | package ready | owner engagement, staging | High | Engage tester |
| V-02 | Clinical safety review | **External** | Blocked - external professional | package ready | owner engagement | **High** | Engage clinicians |
| V-03 | Independent ML validation (incl. completed UP-Fall) | **External** | Blocked - external professional | plan ready; UP-Fall 519/561 | owner engagement | **High** | Engage reviewer |
| V-04 | Blind review of 30 RAG + 92 agent cases | **External** | Blocked - external professional | protocol ready; labels draft | owner engagement | Medium | Engage two reviewers |
| V-05 | Privacy and legal (India DPDP Act 2023 and health-data obligations) | **External** | Blocked - external professional | package ready | owner engagement | **High** | Engage counsel |
| T15 | Readiness re-assessment | Dev | Complete (current state) | [final_readiness_assessment.md](final_readiness_assessment.md) | - | - | Repeat after staging and reviews |
| T16 | Production release | **Owner** | Blocked - owner | 0 of 19 preconditions | all above | - | - |
| T17 | Handover | Dev | Complete (current state) | [FINAL_HANDOVER.md](FINAL_HANDOVER.md) | - | - | Refresh after staging |

## 2. Evidence matrix

Commit column: `6c48772` = CI-verified; `HEAD+` = `06fecf5` plus uncommitted changes, local only.

| Area | Status | Command / scope | Date | Commit | Result | Evidence | Outstanding |
|---|---|---|---|---|---|---|---|
| Backend | Complete locally / CI on older commit | `docker compose --profile test run --rm backend-test pytest` (PostgreSQL); same with `TEST_DATABASE_URL=sqlite://` | 2026-11-26 | HEAD+ (code as of `06fecf5`) | 368 p / 13 s; 363 p / 18 s | docs/healthmax-final-test-evidence.md | CI on HEAD |
| Frontend | Complete locally | `npx vitest run`, `npx tsc --noEmit`, `npm run lint`, image build | 2026-11-26 | HEAD+ | 82/82, clean, clean, built | same | CI on HEAD |
| Browser (e2e) | Complete locally | `npx playwright test` against the Docker stack | 2026-11-26 | HEAD+ | 18/18 | same | CI on HEAD |
| Database | Complete locally | `alembic upgrade head; alembic check; downgrade base; upgrade head` (PostgreSQL scratch DB); CHECK constraint inspected | 2026-11-26 | HEAD+ | head 0011, no drift | same | CI; staging migration |
| Authentication | Complete locally | `test_auth.py`, `test_account_recovery.py`, `test_email_change.py`, `test_security.py` | 2026-11-26 | HEAD+ | pass | security review §3 | Real e-mail (S7); decision A |
| Authorization | Complete (CI) | `test_security_authz.py`, `test_rbac.py`, consent tests | 2026-11-25 / 26 | 6c48772 / HEAD+ | pass | docs/penetration-testing.md | V-01 |
| ML | Complete locally (as built) | ML CI path in clean container; training image pytest; P7-16 reproduction | 2026-11-26 | HEAD+ | 33/1; 37; exact reproduction | docs/supply-chain.md, MODEL_CARD | **V-03; synthetic only** |
| RAG | Complete (CI), internal | RAG/document tests; red-team | 2026-11-25 | 6c48772 | pass; draft labels | docs/retrieval-evaluation.md | V-04 |
| Agents | Complete (CI), internal | agent safety/bypass/API tests | 2026-11-25 | 6c48772 | pass | docs/agent-evaluation.md | V-04, V-02 |
| Storage | Complete locally | isolated-store probes, upgrade drill, live verify, capacity reproduction/recovery, `test_storage_capacity.py` | 2026-11-26 | HEAD+ | 14/14 LP, 20/20, 23/23, SW-1 reproduced + recovered, 15/15 | security review §4 | Budget (B); staging |
| Security scans | Complete locally | Trivy 0.69.3 (DB 2026-11-26), pip-audit 2.10.1, npm audit, Gitleaks 8.30.1 | 2026-11-26 | HEAD+ | see security review §1-2 | security review | E3, E4, E10, E11, E13, E15, E16 |
| Operations | Complete locally | promtool rules/tests; compose configs (local, monitoring, prod overlay); backup drills (11-23) | 2026-11-26 | HEAD+ | pass | phase9 docs | Alert delivery, off-host, real keys |
| CI | Complete for `6c48772` only | GitHub Actions run 45587503573 | 2026-11-25 | 6c48772 | 5/5 green | Actions URL | **No CI on HEAD+** |
| Staging | Blocked - owner | - | - | - | - | staging_prerequisites.md | S01-S14 |
| Independent reviews | Blocked - external | - | - | - | none performed | independent_validation_plan.md | V-01-V-05 |
| Production | Blocked | 19 preconditions | 2026-11-26 | - | **0 of 19** | docs/production-release-checklist.md | all |
