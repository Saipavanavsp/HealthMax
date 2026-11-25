# HealthMax - Final production-readiness assessment (Phase 15)

Re-assessed **2026-11-25** after the Phase 13 completion pass (the commit that follows `6a0a231` on
`phase9-integration`). Previous assessment: 2026-11-23 (PASS 2, FAIL 2, BLOCKED 18).

Statuses:

| Status | Meaning |
|---|---|
| **DONE** | Implemented and verified (the evidence level is stated) |
| **PARTIALLY DONE** | Implemented with remaining limitations |
| **BLOCKED** | Needs an external dependency, resource or approval |
| **NOT STARTED** | No implementation or evidence |
| **ACCEPTED RISK** | Only where the owner has explicitly approved. **None so far.** |

Evidence levels are kept separate: **L** = local verification by the developers; **CI** = GitHub Actions; **X** =
external validation; **S** = staging; **P** = production. No item has X, S or P evidence.

## Conclusion

# NOT READY FOR PRODUCTION

HealthMax must not process real patient data. All code-owned items that can be completed without external parties
are now implemented and tested locally; the remaining blockers are infrastructure, providers, approvals and
independent reviews.

## Six assessments

| # | Assessment | Verdict | Why |
|---|---|---|---|
| 1 | Local demonstration readiness | **READY (L, CI on `6a0a231`)** | Full stack runs locally (9 services healthy); backend, ML, frontend and E2E suites pass; synthetic data only |
| 2 | Engineering completeness | **PARTIALLY DONE** | All feasible code-owned items implemented and tested locally (P7-10, PR1-05, P7-23, E8, shared limits); remaining: multi-replica verification on real infrastructure, registration enumeration decision, ML training-lock hashes, e-mail change flow |
| 3 | Security readiness | **NOT READY** | Strong local controls and tests; no independent penetration test; E10 decision open; branch protection unavailable (PR1-04); encryption at rest unproven |
| 4 | Staging readiness | **BLOCKED** | Workflow and preflight prepared; every external prerequisite (S1-S14) missing - [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md) |
| 5 | Independent validation readiness | **READY TO START (package prepared), NOT STARTED** | [external-validation/](external-validation/README.md) packs for 14.1-14.5; no reviewer engaged |
| 6 | Production readiness | **NOT READY** | Gate: [production-release-checklist.md](production-release-checklist.md) - 0 of 19 preconditions met |

## Requirements

| # | Requirement | Status | Evidence / reason |
|---|---|---|---|
| 1 | Production infrastructure (hosts, storage, DNS, firewall) | **BLOCKED** | No host provisioned (S11); target in [phase9-production-architecture.md](phase9-production-architecture.md) |
| 2 | TLS | **BLOCKED** | Proxy verified locally (`internal` mode); a public certificate needs DNS |
| 3 | Encryption at rest | **BLOCKED** | Backups encrypted (L); live volumes need host/provider evidence. Preflight now stays BLOCKED without recorded evidence (L) |
| 4 | Least-privilege database roles | **DONE (L, CI)** | Owner/runtime roles; runtime role DML-only re-verified with the new tables `account_tokens` and lease columns (L, 2026-11-25) |
| 5 | Secret management | **BLOCKED** | Startup validation and preflight (including `SMTP_PASSWORD` no-reuse); no secret manager configured |
| 6 | Independent penetration test | **NOT STARTED** | Scope prepared ([external-validation/security-review-pack.md](external-validation/security-review-pack.md)) |
| 7 | Clinical safety review | **NOT STARTED** | Pack prepared; fall model synthetic-only |
| 8 | Privacy and regulatory assessment | **NOT STARTED** | Pack prepared; no compliance claimed |
| 9 | Backup and restore | **BLOCKED** | Mechanism and drills DONE (L); keys and off-host destination missing (S2-S5) |
| 10 | Disaster recovery | **BLOCKED** | Runbook exists; never exercised on a second host |
| 11 | Multi-replica recovery | **PARTIALLY DONE (L)** | Was FAIL. Work leases, takeover sweep, shared rate and LLM limits, race-safe registration; 17 tests on PostgreSQL + Redis. Not run with separate processes, not load-tested, no HA data stores ([multi-replica.md](multi-replica.md)) |
| 12 | Monitoring and alerting | **BLOCKED** | Rules and tests pass (L, CI); real alert delivery untested (S7, S8) |
| 13 | Incident response | **BLOCKED** | Runbooks; no on-call owner or exercised process |
| 14 | E-mail verification and password recovery | **PARTIALLY DONE (L)** | Was FAIL. Implemented and security-tested (33 backend + 11 frontend tests); enforced in staging/production by the startup validator. Real delivery BLOCKED (no provider); registration still reveals existing addresses |
| 15 | CI/CD security | **PARTIALLY DONE (CI)** | All 5 CI jobs green on `6a0a231` (run 45426299673, attempt 2); hash-pinned installs (E8) and cosign 3.1.5 in this commit need the next CI run; deploy workflows never run; no enforceable branch protection (PR1-04) |
| 16 | Image signing and provenance | **PARTIALLY DONE (L, CI)** | 14/14 in CI with 3.1.4; 13/13 locally with 3.1.5; keyless path unproven (S14) |
| 17 | Vulnerability management | **PARTIALLY DONE (L)** | Full-severity re-scan 2026-11-25 ([image-vulnerability-rescan-2026-11-25.md](image-vulnerability-rescan-2026-11-25.md)); E14 fixed by re-pin; proxy Alpine findings removed; E10 decision record prepared (owner decision); E3, E4, E11, E13 wait for upstream |
| 18 | Human-reviewed RAG and agent evaluations | **NOT STARTED** | Blind-review protocol prepared; labels stay draft |
| 19 | ML validation | **NOT STARTED** | Plan prepared; UP-Fall incomplete |
| 20 | Support and maintenance ownership | **BLOCKED** | No named owners |
| 21 | Operational documentation | **DONE (L)** | Deployment, operations, DR runbooks; staging checklist; release checklist; validation package |
| 22 | Staging acceptance | **BLOCKED** | Staging never deployed |
| 23 | Rate limiting | **DONE (L)** | Sliding window replaces fixed window (PR1-05), shared across replicas via atomic Redis script |
| 24 | Reproducible dependencies | **DONE (L)** for the backend | Hash-pinned locks, identical versions, `pip check`, `pip-audit --require-hashes` 0 (E8); ML training lock pending |

Counts (24 requirements): DONE 4, PARTIALLY DONE 5, BLOCKED 10, NOT STARTED 5, ACCEPTED RISK 0.

## Evidence by level

| Level | What exists |
|---|---|
| Local (L) | Backend PostgreSQL+Redis 365 passed / 1 skipped, SQLite 360 / 6 skipped; frontend 76 unit tests; preflight tests; signing test 13/13 (cosign 3.1.5); migrations round-trip and drift check; least-privilege check; image re-scan; pip-audit 0 - see [healthmax-final-test-evidence.md](healthmax-final-test-evidence.md) |
| GitHub CI (CI) | Run 45426299673 attempt 2 on `6a0a231`: all 5 jobs green. The commit after it must get its own green run before any merge |
| External (X) | None |
| Staging (S) | None |
| Production (P) | None; prohibited |

## What would change the conclusion

The staging prerequisites supplied and staging accepted; independent reviews completed with findings fixed and
re-tested; every residual risk resolved or accepted by the owner with an expiry (E10 first); the production release
checklist completed; then a new assessment.
