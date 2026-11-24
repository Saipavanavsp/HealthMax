# HealthMax — Master completion tracker

Last updated: 2026-11-23. Repository `Saipavanavsp/HealthMax` (**private**). Local `main` = `2ce8bbb`, three
reviewed commits ahead of `origin/main` (`7e31e75`). Synthetic data only. **Status: NOT READY FOR PRODUCTION. Staging
NOT READY.**

Status values:

| Status | Meaning |
|---|---|
| DONE | Done, with evidence |
| DONE (local) | Verified locally only |
| READY | Locally actionable, not yet done |
| GATE | Waiting for the owner's explicit approval |
| BLOCKED | External party or resource missing |
| NOT STARTED | Depends on earlier items |

## Phase 10 — Git integration and CI

| # | Task | Status | Dependencies | Owner / approval | Evidence required | Completion criteria |
|---|---|---|---|---|---|---|
| 10.1 | Pre-push verification | **DONE** (2026-11-23) | — | — | 3 commits `b1fa684`/`3d8d173`/`2ce8bbb` (91/88/84 files); private; Gitleaks history clean; only the untracked staging report | All checks pass |
| 10.2 | Create and push `phase9-integration` | **GATE** | 10.1 | Owner approval to push | Remote branch SHA = `2ce8bbb` (or later approved commit); privacy re-checked | Branch on GitHub; `main` unchanged |
| 10.2a | Commit the Phase 10 local fixes (E1 lockfile, OSV cross-check, re-scan fix, register and audit corrections, this tracker and the handover documents) | **GATE** | review of the new diff | Owner approval (stage, then commit) | New commit manifest, Gitleaks staged, tests | Commit on top of `2ce8bbb` |
| 10.3 | Pull request into `main` | **GATE** | 10.2 | Owner approval | PR URL, description with tests, risks and blockers | PR open, not merged |
| 10.4 | GitHub Actions green: backend (PostgreSQL, SQLite), ML, frontend, lint and types, Docker build, Playwright, Gitleaks, Trivy, signing test, SBOM, migrations | **NOT STARTED** | 10.3 | — | Run URLs and SHAs per workflow | All required checks green without weakening gates; first-run issues fixed |
| 10.5 | Merge into `main` | **GATE** | 10.4 | Owner approval | Merge SHA; CI on `main` green | `main` contains the integration |

## Phase 11 — Staging infrastructure (blockers S0–S14; docs/phase9-4-staging-audit.md)

| # | Task | Status | Dependencies | Owner / approval | Evidence required | Completion criteria |
|---|---|---|---|---|---|---|
| S0 | Reviewed work committed and pushed | **GATE** | 10.2–10.5 | Owner | Merge SHA | Deployable SHA on `main` with green CI |
| S1 | Staging env file from the secret manager | BLOCKED | S11 | Operator | Preflight Configuration PASS (incl. no secret reuse) | 0 FAIL in Configuration |
| S2 | Two age public keys (two-custodian ceremony) | BLOCKED | — | Key custodians | Recipients-file PASS; custody record | Two public keys, private keys offline |
| S3 / S4 | Off-host bucket (versioning, object lock, retention) and backup-only identity | BLOCKED | — | Operator (paid service: owner approval) | `offsite.py` checks PASS | Locked bucket, no delete rights |
| S5 | Authorized external backup test (8 steps) | BLOCKED + GATE | S2–S4 | Owner (written) | Upload, re-download, restore with both keys, delete refused | Recorded in docs/phase9-backup-restore.md |
| S6 | Backup schedule | BLOCKED | S11 | Operator | Scheduler entry; `HealthMaxBackupMissing` quiet | Daily encrypted backup and off-host copy |
| S7 | SMTP provider values | BLOCKED | — | Operator | Preflight e-mail PASS | `ALERT_*` set |
| S8 | Real alert e-mail test | BLOCKED + GATE | S7 | Owner (written) | Delivered and resolved messages; headers show TLS | One approved test alert |
| S9 / S10 / S12 | GitHub environments, environment-scoped secrets, branch rule `main`, ≥ 2 production reviewers, `DEPLOY_DIR` | BLOCKED | — | Repository administrator | Settings record; deploy-job preflight passes | Configured per docs/phase9-1-github-validation.md |
| S11 | Staging host, DNS, firewall, Docker, hardening | BLOCKED (paid: GATE) | — | Operator / owner | `scripts/deployment/host_check.sh`: no FAIL | Host ready |
| S13 | Encryption at rest | BLOCKED | S11 | Operator / provider | Provider or LUKS evidence (docs/phase9-4-encryption-at-rest.md) | Every data volume encrypted |
| S14 | First real workflow run (keyless signing) | BLOCKED | S0, S9 | Owner | Job log: verification passed before SSH | Signed, attested, verified images |

## Phase 12 — Staging deployment

| # | Task | Status | Dependencies | Owner / approval | Evidence required | Completion criteria |
|---|---|---|---|---|---|---|
| 12.1 | Pre-deployment checks (preflight fail-closed, signatures, migrations, backup, TLS, encryption, rollback) | NOT STARTED | Phase 11 | — | Preflight 0 FAIL / 0 BLOCKED | All pass |
| 12.2 | Deploy staging | **GATE** | 12.1 | Owner approval | Workflow run, digests, smoke test | Staging up |
| 12.3 | Post-deployment validation (auth, roles, consent, RAG, agents, ML, notifications, reports, anatomy viewer, a11y, responsive, backups, alerts, scans, load) | NOT STARTED | 12.2 | — | Probes rerun against the staging URL | All PASS or fixed |
| 12.4 | `docs/staging-acceptance-report.md` | NOT STARTED | 12.3 | — | The report | Recommendation with evidence (not created until staging exists) |

## Phase 13 — Remaining security and reliability remediation

| # | Item | Status | Evidence / next step |
|---|---|---|---|
| E1 | Frontend dev-dependency advisory | **DONE** (2026-11-23) | `npm audit` 0 (all and production); lockfile only; ESLint, tsc, Vitest 62/62, build pass |
| P93-02 | Scanner discrepancy | **DONE (root cause corrected)** | Not a dropped advisory but a HIGH → MEDIUM re-rating hidden by HIGH-only reports; correction in docs/phase9-3-independent-security-audit.md; register updated |
| P10-01 | Weekly re-scan drifted from the pins and filtered severities | **DONE** | `security-rescan.yml` derives its list from the pins, keeps all severities, runs the OSV Go cross-check; `test_go_stdlib_crosscheck.py` 10/10 in CI |
| E2, E7, E9 | ML training image (torch 2.11, root, setuptools) | Open (offline image) | ML engineer, at the next retraining |
| E3 | Backend Debian packages (0 fixable after the uncached rebuild) | Open, monitored | Monthly rebuild; CI builds uncached |
| E4 | pgvector image | Open | Managed PostgreSQL for production, or re-pin |
| E6 | Tailwind optional package | Open (not installed) | Watch releases |
| E8 | Lockfiles without hashes | **READY** | `pip-compile --generate-hashes` + `--require-hashes` in Dockerfiles; needs a reviewed build change |
| E10 | Proxy go-jose HIGH, no fix released | Open; **production decision P1** | Owner and security: accept or wait; re-checked 2026-11-23 |
| E11 / E13 / E14 | Monitoring images, Grafana, cosign (newest releases) | Open, corrected counts | Re-pin when fixed releases ship |
| P7-07 | Superuser DB login | Mitigated (least-privilege roles) | Re-verify on staging |
| P7-10 | E-mail verification and password reset | **READY** (not implemented) | Needs a migration (hashed single-use tokens, expiry), an app mail sender, rate limits, generic responses, frontend pages; real delivery needs S7. Next local work item |
| P7-13 | Encryption at rest | BLOCKED | S13 |
| P7-16 | Dataset version recorded | Open | With ML validation |
| P7-19 / P7-23 | Capacity about 10 users per process; single-process recovery | Open (design) | Leader election or lease for recovery, shared LLM limit, replica load test |
| SeaweedFS open-store root cause | Explained, not proven | 0/15 open; detection verified; no further local action |

## Phase 14 — Independent validation (all mandatory before real patients)

| # | Task | Status | Owner / evidence |
|---|---|---|---|
| 14.1 | Independent penetration test plus retest | BLOCKED | Qualified third party; report and retest evidence |
| 14.2 | Clinical safety review (falls, activity, anomalies, thresholds, emergency wording, AI summaries, RAG, caregiver flows) | BLOCKED | Qualified clinicians; hazard log and safety case |
| 14.3 | ML validation (UP-Fall complete download, participant-disjoint, cross-dataset, calibration, subgroups, drift) | BLOCKED | Lawful dataset access (UP-Fall download incomplete: 519/561); ML owner |
| 14.4 | Independent human review of the 30 RAG and 92 agent cases, plus adversarial additions | BLOCKED | Independent reviewers; names and dates recorded (labels stay draft until then) |
| 14.5 | Privacy and regulatory assessment for the target jurisdiction | BLOCKED | Qualified privacy and regulatory professionals; DPIA |
| 14.6 | `docs/production-security-and-clinical-readiness-report.md` | DONE (status report) | Records that none of 14.1–14.5 has been performed |

## Phase 15 — Production readiness assessment

| # | Task | Status | Evidence |
|---|---|---|---|
| 15.1 | `docs/final-production-readiness-report.md` | DONE (assessment) | Conclusion: **NOT READY FOR PRODUCTION** |

## Phase 16 — Production release

| # | Task | Status | Dependencies |
|---|---|---|---|
| 16.1 | Production deployment | **NOT STARTED, prohibited** | Phase 15 PASS, every approval, owner GATE |

## Phase 17 — Handover documents (status as of 2026-11-23; to be refreshed after staging and production)

| Document | Status |
|---|---|
| `docs/healthmax-final-project-report.md` | DONE (current-state draft) |
| `docs/healthmax-deployment-runbook.md` | DONE (current-state draft) |
| `docs/healthmax-operations-runbook.md` | DONE (current-state draft) |
| `docs/healthmax-disaster-recovery-runbook.md` | DONE (current-state draft) |
| `docs/healthmax-security-and-privacy-summary.md` | DONE (current-state draft) |
| `docs/healthmax-known-limitations.md` | DONE (current-state draft) |
| `docs/healthmax-final-test-evidence.md` | DONE (current-state draft) |

## Next approval needed

**Push `phase9-integration` (10.2).** Committing the Phase 10 local changes (10.2a) can be reviewed first if they
should travel on the same branch.
