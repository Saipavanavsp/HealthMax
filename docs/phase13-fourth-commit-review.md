# Phase 13 — Fourth-commit review (pre-staging)

Date: 2026-11-23. Review only. **Nothing is staged, committed or pushed.** The three approved commits are unchanged:

| Commit | Files | Message |
|---|---|---|
| `b1fa684a65da3b1d2e3d84f4256513dd189e39c1` | 91 | `feat(frontend): …` |
| `3d8d17354b5b1fdca457c3989ed9aacd947fc0e1` | 88 | `feat(platform): …` |
| `2ce8bbb8c01e8e5ec868050c0f80620f6acbba88` | 84 | `docs: …` |

Local `main` is 3 commits ahead of `origin/main` (`7e31e75`). The repository is private.

## 1. Summary of the new fixes

1. **E1 resolved:** a non-breaking `npm audit fix` updated typescript-eslint 8.72.2 → 8.73.0 and its nested minimatch
   10.2.6 → 11.0.9. The lockfile is the only file changed (14 dev-only packages, 1 added).
2. **P93-02 corrected:** CVE-2026-97054 (GO-2026-6859) was **re-rated HIGH → MEDIUM** (Red Hat CVSS 5.9). It was not
   dropped by the scanner. The Phase 9.3 "true HIGH" counts (33 / 4 / 4 / 6) are withdrawn; current HIGH counts are
   19 / 2 / 2 / 5. The advisory still applies, as a MEDIUM DoS-class issue in HTTP/1 servers.
3. **P10-01 fixed:** the weekly `security-rescan.yml` had a hard-coded image list that had drifted from the pins
   (SeaweedFS 4.53 and node-exporter 1.12.1 after both upgrades), and it filtered to HIGH/CRITICAL, which is how the
   re-rating vanished. Now:
   * the list is derived from `docker-compose*.yml` plus the verifier's cosign pin, and the locally built proxy;
   * all severities are kept, and MEDIUM counts are shown;
   * the OSV Go standard-library cross-check runs.
4. **New tool:** `scripts/security/go_stdlib_crosscheck.py` reads each Go binary's toolchain version without executing
   it, queries OSV for Go stdlib advisories (sending only version numbers), and compares them with Trivy.
5. **Tracking and handover documents:** the master tracker, the Phase 14 and 15 reports, and the Phase 17 handover
   set. All are marked as current state, and the conclusion is **NOT READY FOR PRODUCTION**.

## 2. Test and scan results (2026-11-23, on the working tree)

| Check | Result |
|---|---|
| `npm audit`, all severities, 721 dependencies | **0** (info, low, moderate, high and critical all 0) |
| `npm audit --omit=dev` | **0** |
| ESLint / `tsc --noEmit` | clean / clean |
| Vitest | 62/62 (10 files) |
| `next build` | compiled; 30/30 pages |
| `scripts/security/test_go_stdlib_crosscheck.py` | **10/10** (build-info parser; every Compose pin re-scanned; cosign pin included; digest-only; workflow derives its list, has no hard-coded list and no severity filter, runs the cross-check) |
| `scripts/deployment/test_verify_image.py` | 48/48 (unchanged script, regression) |
| actionlint (all workflows) | clean |
| ruff check / format (`scripts/`) | clean |
| Register IDs before → after | 24 → 25: **none removed**; added P10-01; E1 marked resolved with evidence (struck through, not deleted) |

### Full-severity Trivy (0.69.3, digest-pinned), images from the repository pins and the local proxy

| Image | CRITICAL (fixable) | HIGH (fixable) | MEDIUM | LOW | UNKNOWN |
|---|---|---|---|---|---|
| pgvector/pgvector:pg16 | 4 (1) | 139 (25) | 239 | 204 | 24 |
| redis:7-alpine | 0 | 0 | 1 | 0 | 0 |
| chrislusf/seaweedfs:4.54 | 0 | 0 | 6 | 4 | 1 |
| prom/prometheus:v3.16.0 | 0 | 2 (2) | 4 | 0 | 2 |
| prom/alertmanager:v0.35.0 | 0 | 2 (2) | 4 | 0 | 2 |
| prom/node-exporter:v1.13.1 | 0 | 0 | 0 | 0 | 1 |
| grafana/grafana:13.2.6 | 0 | 19 (19) | 58 | 5 | 5 |
| ghcr.io/sigstore/cosign:v3.1.4 | 0 | 5 (5) | 13 | 1 | 2 |
| healthmax-proxy:local | 0 | 1 (0) | 12 | 4 | 1 |

CVE-2026-97054 appears as **MEDIUM** in pgvector (`gosu`), Prometheus, Alertmanager, Grafana and cosign.

### OSV Go standard-library cross-check (exact output)

| Image | Go binaries | Go versions | OSV stdlib advisories | Not in Trivy report |
|---|---|---|---|---|
| pgvector/pgvector:pg16 | 1 | go1.24.6 | 60 | none |
| redis:7-alpine | 0 | - | 0 | none |
| chrislusf/seaweedfs:4.54 | 1 | go1.26.11 | 0 | none |
| prom/prometheus:v3.16.0 | 2 | go1.27.3 | 1 | none |
| prom/alertmanager:v0.35.0 | 2 | go1.27.3 | 1 | none |
| prom/node-exporter:v1.13.1 | 1 | go1.27.4 | 0 | none |
| grafana/grafana:13.2.6 | 14 | go1.26.10, go1.26.7, go1.27.3 | 15 | none |
| ghcr.io/sigstore/cosign:v3.1.4 | 1 | go1.27.1 | 15 | none |
| healthmax-proxy:local | 1 | go1.27.4 | 0 | none |

Scanner gaps: **0**.

**What "0 gaps" means, and what it does not:**
* *It means:* for the Go standard library in these 9 images, Trivy and OSV agree.
* *It does not mean the supply chain is vulnerability-free.* The images above still carry CRITICAL, HIGH and MEDIUM
  findings, tracked in the register as E3, E4, E10, E11, E13 and E14.
* *It covers only the Go standard library:* other ecosystems (Debian packages, Go modules, Python, npm) rely on Trivy
  alone, plus pip-audit and npm audit.
* *It does not cover HealthMax's own images* (backend, frontend, backup tools). Those are gated by Trivy in the deploy
  workflow, not by this cross-check.

## 3. Proposed fourth-commit file list (18 files)

Message (proposed): `fix(security): Phase 13 dev-dependency audit fix, re-scan pin coverage and OSV Go cross-check; corrected CVE-2026-97054 severity; Phase 10-17 tracking and readiness reports`

| # | Path | Change | Reason | Finding / fix | Test evidence |
|---|---|---|---|---|---|
| 1 | `frontend/package-lock.json` | M | typescript-eslint 8.73.0, minimatch 11.0.9 (dev only) | E1 | npm audit 0; ESLint, tsc, Vitest 62/62, build |
| 2 | `.github/workflows/security-rescan.yml` | M | Derived image list, all severities, OSV cross-check, MEDIUM column | P10-01, P93-02 | actionlint; test 10/10 |
| 3 | `.github/workflows/ci.yml` | M | Runs the new re-scan coverage test in the ops job | P10-01 | actionlint |
| 4 | `scripts/security/go_stdlib_crosscheck.py` | A | Independent Go stdlib check; pin-derived image list | P93-02, P10-01 | 9-image run: 0 gaps (section 2); ruff |
| 5 | `scripts/security/test_go_stdlib_crosscheck.py` | A | Offline tests and drift guard | P10-01 | 10/10 |
| 6 | `docs/residual-risk-register.md` | M | E1 resolved; E11, E13, E14 corrected; P10-01 added | E1, P93-02, P10-01 | ID diff: none removed |
| 7 | `docs/phase9-3-independent-security-audit.md` | M | Appended dated correction of P93-02 (original text kept) | P93-02 | full-severity scans |
| 8 | `docs/phase13-fourth-commit-review.md` | A | This review | — | — |
| 9 | `docs/healthmax-master-completion-tracker.md` | A | Phase 10–17 task tracker | roadmap | — |
| 10 | `docs/final-production-readiness-report.md` | A | Phase 15 assessment: NOT READY FOR PRODUCTION | roadmap | — |
| 11 | `docs/production-security-and-clinical-readiness-report.md` | A | Phase 14 status: no independent validation yet | roadmap | — |
| 12 | `docs/healthmax-final-project-report.md` | A | Phase 17 current-state report | roadmap | — |
| 13 | `docs/healthmax-deployment-runbook.md` | A | Phase 17 runbook | roadmap | — |
| 14 | `docs/healthmax-operations-runbook.md` | A | Phase 17 runbook | roadmap | — |
| 15 | `docs/healthmax-disaster-recovery-runbook.md` | A | Phase 17 runbook | roadmap | — |
| 16 | `docs/healthmax-security-and-privacy-summary.md` | A | Phase 17 summary | roadmap | — |
| 17 | `docs/healthmax-known-limitations.md` | A | Phase 17 limitations | roadmap | — |
| 18 | `docs/healthmax-final-test-evidence.md` | A | Phase 17 evidence index | roadmap | — |

Not included:
* `docs/phase9-staging-verification-report.md`: untracked by the owner's decision.
* `scripts/security/__pycache__/`: git-ignored, generated by the test run.

Relevance:
* Files 1–7 are the Phase 13 fixes.
* Files 9–18 are the documentation from the same roadmap session (Phases 10, 14, 15, 17). They are not code fixes. The
  owner may move them to a separate commit; nothing in files 1–7 depends on them.

Duplicate check:
* every path appears once;
* the 13 new files exist in no commit;
* the 5 modified files (1, 2, 3, 6 and 7) were last committed in `b1fa684`, `3d8d173` or `2ce8bbb` and change after
  them, as intended.

## 4. Security verification of the proposed files

* **Gitleaks 8.30.1 (repository config):**
  * the 18 proposed files, copied to an isolated folder (125 KB; scanned after this document was written):
    **no leaks**;
  * full Git history (8 commits, 5.89 MB): **no leaks**.
* **Excluded types:** no `.env`, keys, backups, dumps, raw scans, SBOMs, datasets or test output among the 18 paths.
* **Evidence:** no evidence or checksum file changes. `security-reports/MANIFEST-phase9.sha256` and the 19 evidence
  files are untouched.

## 5. Known limitations and outstanding risks

* The cross-check covers only the Go standard library. Go modules (for example `x/net`, `go-jose`) still rely on
  Trivy.
* The weekly re-scan runs only on GitHub and has never run there.
* P7-10 (e-mail verification and password reset), E8 (hash pinning) and multi-replica recovery are **not** in this
  commit. They are recorded in the tracker as next work.
* Every external blocker (S1–S14, Phase 14) is unchanged.

## 6. Recommendation

**APPROVE STAGING of the 18 files** listed in section 3. This is Git staging only, not a deployment. Alternatively,
stage files 1–8 as the fourth commit and files 9–18 as a separate documentation commit. Commit and push each need
separate approval.
