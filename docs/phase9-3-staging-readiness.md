# Phase 9.3 — Staging and production readiness

Date: 2026-11-23. HEAD `7e31e75` (`main`, level with `origin/main`). Nothing was committed, pushed or deployed.

## 1. Decisions

| Environment | Decision | Reason |
|---|---|---|
| **Staging** | **NOT READY** | The repository side shows 0 FAIL, but 9 preflight items are BLOCKED and further external items are open (S1–S14 in the [blocker register](phase9-3-blocker-register.md)). The keyless signing path has never run. Local tests do not stand in for any of these. |
| **Production** | **NOT READY** | Everything for staging, plus: an E10 decision, an independent penetration test, clinical review, ML validation, privacy and regulatory review, a successful staging deployment, and encryption at rest. |

**Locally complete (Phase 9.3):** yes, against the acceptance criteria in section 4. Every audit area was
investigated. There is no CRITICAL or HIGH finding; MEDIUM and LOW findings are fixed or documented. All applicable
tests pass, and every outstanding blocker is documented.

## 2. Readiness items (PASS / WARNING / BLOCKED / FAIL)

| Area | Item | Status | Evidence |
|---|---|---|---|
| Configuration | Staging env file | BLOCKED | Not supplied (S1) |
| Configuration | Secret validation (lengths, placeholders, no app/admin key reuse) | PASS | Preflight self-test; compose entrypoint guard |
| Authentication | Session revocation, token tampering, anonymous access | PASS | Live probe 78/78 |
| Authorization | Cross-patient isolation; caregiver read-only; professional linked-only; admin without health data | PASS | Live probe; backend suite with new list test |
| Dashboard | Instant Navigation fix: no data exposure, no hydration problems, all roles | PASS | 79/79; 4 roles × 21 pages, 0 warnings |
| Data at rest | Encryption at rest | BLOCKED | S13 |
| Object storage | Auth enforcement (health check plus readiness, now including right after boot) | PASS | P93-01 fix; open-store control detected |
| Object storage | Open-store root cause | WARNING | Not reproducible (0/15); explanation established but not proven |
| Backups | Encryption, tamper and wrong-key rejection, isolated restore, cleanup | PASS | Drill passed; refusals 8/8 and 7/7 |
| Backups | Operational keys, destination, credentials, schedule, external test | BLOCKED | S2–S6 |
| Supply chain | Digest-only, signature, SBOM and provenance, commit binding, fail-closed before SSH | PASS | 13/13, 48/48, actionlint, preflight 14 checks |
| Supply chain | Keyless signing on GitHub | BLOCKED | S14 |
| Supply chain | Vulnerability exceptions E1–E4, E6–E11, E13, E14 | WARNING | Open with documented mitigations; the scanner under-reports CVE-2026-97054 (P93-02) |
| Supply chain | Fixable HIGH/CRITICAL in shipped HealthMax images | PASS | backend 0 fixable (after the uncached rebuild), frontend 0, proxy 0 fixable, backup-tools 0 |
| Monitoring | Service, dependency, storage, disk, backup and auth-abuse alerts; tests | PASS | promtool 18 rules, tests pass |
| Monitoring | Grafana hardening and authentication | PASS | 18/18 |
| Monitoring | Real e-mail delivery | BLOCKED | S7, S8 |
| Monitoring | `GRAFANA_ADMIN_PASSWORD` in the deployment env | WARNING | Optional profile refuses to start without it |
| Deployment | Workflow gates (main and green CI, staging first, reviewers, preflight, host key, backup before migrations) | PASS | Preflight; actionlint |
| Deployment | GitHub environments, reviewers, hosts, `DEPLOY_DIR` | BLOCKED | S9–S12 |
| Secrets | No secrets in the repository or its history | PASS | Gitleaks (only the git-ignored `.env`) |
| Testing | Backend, frontend, E2E, ops scripts | PASS | [phase9-3-test-results.md](phase9-3-test-results.md) |
| Production only | E10 decision, penetration test, clinical review, ML validation, privacy review | BLOCKED / OPEN | P1–P6 |

FAIL items: **none.**

## 3. Before and after Phase 9.3

| Aspect | Before (Phase 9.2 report) | After (Phase 9.3, verified) |
|---|---|---|
| Readiness auth check after host boot | Silently skipped for 10 min (undetected) | Runs on the first probe; regression test |
| Auth-abuse alerting | None | 2 alerts plus runbooks, tested |
| Verifier ↔ deployed commit | Not bound | Provenance must name `inputs.sha` |
| Verifier on unexpected errors | Traceback (fail-closed, no per-image report) | Per-image FAIL, continues, "DO NOT DEPLOY" |
| Test-key isolation during signing | Bridge network (Internet egress) | Internal network, asserted |
| Image-verification tests | 7 scenarios | 13 scenarios plus 48 unit checks (identity patterns included) |
| node-exporter | 1.12.1, 17 HIGH | 1.13.1, 0 HIGH |
| Local backend image | Stale Debian packages (56 fixable HIGH as of today) | Rebuilt: 0 fixable |
| Reported scanner counts | Taken at face value | Cross-checked against Go build info and OSV/Go vulndb; true counts recorded |
| Preflight | 39 / 1 / 9 / 0 | 39 / 1 / 9 / 0 (unchanged: the same external blockers) |
| Backend tests | 298 PostgreSQL / 296 + 2 skipped SQLite | 300 PostgreSQL (299 + the 1 compose-mounted test re-run) / 297 + 3 skipped SQLite |

## 4. Acceptance criteria (Phase 9.3, local)

| Criterion | Met? |
|---|---|
| All audit areas investigated | Yes (A–H) |
| Critical and High findings addressed or documented | None found |
| Authentication and authorization independently verified | Yes (live, four roles plus a second patient) |
| Image verification tested against malicious and invalid inputs | Yes |
| Backup and recovery controls intact | Yes |
| Storage security verified | Yes |
| Monitoring and alerting tested | Yes |
| Existing functionality preserved | Yes (E2E 18/18; suites green) |
| All applicable tests pass | Yes |
| Outstanding blockers documented | Yes |

## 5. Operational backup and recovery procedure (exact)

The procedure needs operational keys, a destination and approval, none of which exist yet. It must not be run until
S2–S5 are resolved.

**One-time key ceremony.** Two custodians, offline machines, never on a networked system.
1. Each custodian runs `age-keygen -o primary.key` or `age-keygen -o recovery.key` on separate offline media.
2. Only the two public lines (`age1…`) are copied into the backup host's recipients file (template:
   `infrastructure/backup/age-recipients.example`). Set `BACKUP_AGE_RECIPIENTS_FILE` to it.
3. The `.key` files stay with their custodians at two sites. Record who holds which key and where.
4. Run `python scripts/deployment/preflight.py --environment staging`. "age recipients file" must be PASS (two
   public keys, no private key).

**Daily backup** (scheduler on the host, S6):
1. `python scripts/backup/backup.py --encrypt --keep 14`. It refuses to run without two recipients, and the plaintext
   is removed after encryption.
2. `python scripts/backup/offsite.py --latest --config infrastructure/backup/backup-offsite.env`. It checks
   versioning, object lock and retention, uploads, re-downloads and verifies the sha256.
3. Alerts: `HealthMaxBackupFailed`, `HealthMaxBackupMissing` (26 h), `HealthMaxOffsiteBackupStale` (26 h).

**Pre-deploy backup:** `deploy-reusable.yml` runs `backup.py --encrypt --keep 14` on the host before migrations, and
stops if recipients are missing.

**Recovery** (on a recovery machine, not the backup host):
1. Download the archive with a read-only identity, and compare its sha256 with the `.json` record.
2. Restore in isolation:
   `python scripts/restore/restore.py <archive>.tar.age --identity <offline media>/primary.key --project healthmax-recovery-test --confirm <name> --teardown`.
   * Refusals: the live project `healthmax`, a wrong confirmation, a reused environment without `--replace`, and a
     tampered dump.
   * Validation: row counts, the Alembic revision, every object's sha256, API readiness as the least-privilege
     role.
3. If the primary custodian is unavailable, repeat with `--identity <media>/recovery.key`.
4. Promote only after validation, following the deployment guide ("Rollback"). Database roles are recreated from the
   secret store (`roles.sql`), not from the backup.
5. Record date, people, archive, duration and result. Hold quarterly real-key drills, and rotate keys yearly or when
   a custodian changes.

**Never:** put a private key on a networked host, upload a plaintext backup, use application object-store
credentials for the backup destination, or restore into the live project.

## 6. Next steps, in order

1. Operator and custodians: S1, S2, S3, S4, S6, S7, S11, S12, S13 (values only through the secret manager).
2. Repository administrator: S9 and S10 per docs/phase9-1-github-validation.md.
3. Owner: review the working tree, then commit and push (not done here). Wait for green CI; that is S14, part 1.
4. With written approval only: S5 (external backup test) and S8 (e-mail delivery test).
5. Re-run `python scripts/deployment/preflight.py --environment staging --deploy-dir <DEPLOY_DIR>`. The target is
   0 FAIL and 0 BLOCKED.
6. GitHub Actions → "Deploy to staging" with the full SHA. Confirm in the log that verification passed before SSH,
   then do L4 (distinct client IPs in the audit log).
7. For production: P1–P6.
