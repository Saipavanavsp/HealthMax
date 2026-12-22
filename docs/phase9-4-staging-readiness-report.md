# Phase 9.4 — Staging readiness report

Date: 2026-11-23. HEAD `7e31e75` on `main`, level with `origin/main`. **Nothing was committed, pushed or deployed. No
production action. No external service was configured, contacted or changed.**

## 1. Decision

**Staging: NOT READY. Phase 9.4 is NOT complete.**
* The first staging deployment did not happen. It needs an approved commit and push (S0), and infrastructure,
  credentials and approvals that do not exist yet (S1–S14).
* This phase did the work that can be done locally and verified it.
* No local result is presented as external verification.

**Production: NOT READY**, and out of scope for this phase.

## 2. Acceptance criteria

| Criterion | Status | Evidence |
|---|---|---|
| Staging infrastructure configured | **BLOCKED** | No host, DNS or database (S11) |
| Staging secrets injected securely | **BLOCKED** | No env file (S1). The injection rules are in place: template, API validation, preflight reuse checks |
| TLS verified | **WARNING** | Proxy behaviour 19/19 in `internal` mode (local); a real certificate needs DNS (`acme`) |
| Encryption at rest verified | **BLOCKED** | S13; only backups are encrypted |
| Database least privilege verified | **WARNING** | Verified locally in earlier phases (separate owner and runtime roles, non-superuser API); not on staging |
| Object-storage least privilege verified | **WARNING** | Verified locally (app identity bucket-scoped, admin separate, anonymous 403); not on staging |
| Signed image provenance verified | **WARNING** | Local 13/13 and 48/48; keyless path on GitHub BLOCKED (S14) |
| GitHub staging deployment protection works | **BLOCKED** | S9 |
| Encrypted off-host backups work | **BLOCKED** | S2–S5. The local encrypted drill passed |
| Recovery works in isolation | **WARNING** | Local isolated restore passed; the real recovery key has not been tested (S2) |
| SMTP delivery verified | **BLOCKED** | S7, S8; local 4/4 |
| First approved staging deployment succeeds | **NOT TESTED** | Not attempted |
| All four authorization roles pass | **NOT TESTED** on staging | Local 78/78; four roles × 21 pages (Phase 9.3) |
| Privacy and security probes pass | **NOT TESTED** on staging | Local 79/79; this phase: bundle and log scans clean |
| Monitoring and alerting work | **NOT TESTED** on staging | promtool 18 rules; Grafana 18/18 (local) |
| AI and ML failure handling works | **NOT TESTED** on staging | Local suites |
| Rollback verified | **NOT TESTED** | Needs two real deployments |
| Performance measurements documented | **NOT TESTED** | No staging metric exists; none invented |

FAIL: none. Repository-side preflight: **39 PASS, 1 WARNING, 9 BLOCKED, 0 FAIL** (staging and production).

## 3. Work done in Phase 9.4

| Change | Files | Verification |
|---|---|---|
| **Removed the liver, stomach and kidneys from the body explorer** (owner request): HealthMax has no measurement type for them, so they only ever showed "No data available yet". The part list, 3D hotspots, organ switcher, organ dashboards, navigation keywords, generated layout, model build script and attribution now cover brain, heart, lungs and legs. The three unused models (≈ 386 KB) are no longer shipped. `/body/liver` etc. now return the 404 page | `frontend/components/body-explorer/{parts.ts, body-scene.tsx, organ-dashboard.tsx, anatomy-layout.ts}`, `frontend/components/app-shell.tsx`, `frontend/scripts/anatomy/build-models.mjs`, `frontend/public/models/ATTRIBUTION.txt`; deleted `liver.glb`, `stomach.glb`, `kidneys.glb`; tests `anatomy-models.test.ts`, `anatomy.spec.ts`, `anatomy-no-webgl.spec.ts`, `visual.spec.ts` (+3 updated screenshot baselines, 1 removed) | tsc and ESLint clean; Vitest 62/62; anatomy E2E 10/10 (incl. axe, hotspot spacing, model error and retry); visual 6/6 after reviewing the diffs (only the organ switcher changed) |
| Preflight: secrets must not be shared with the development `.env` or the other environment; object-store keys must be JSON-safe | `scripts/deployment/preflight.py`, `test_preflight.py` | self-test pass (5 new cases); values never printed |
| Env templates completed: TLS mode, recipients path, SMTP, Grafana | `infrastructure/env/{staging,production}.env.example` | unedited template refused by the preflight (11 FAIL) and the API |
| Read-only deployment-host check | `scripts/deployment/host_check.sh` (new) | shellcheck clean; exercised in a container |
| Reports | `docs/phase9-4-*.md` (11); updates to `phase9-3-blocker-register.md` and `production-readiness-checklist.md` | — |

Local checks in this phase:
* proxy 19/19 (`internal` TLS);
* production-overlay port review;
* frontend image and container-log secret scans (0 findings);
* ops scripts ruff clean;
* preflight self-test pass;
* full Playwright 18/18.

## 4. Test results (this phase)

| Test | Result |
|---|---|
| TypeScript, ESLint | clean |
| Vitest | 62/62 (64 → 62: three model-file cases removed with their models, one new test) |
| Playwright, anatomy and no-WebGL specs | 10/10 |
| Playwright, visual suite | 6/6 (3 baselines updated after review, 1 removed) |
| Playwright, full suite (local stack, rebuilt frontend) | **18/18** in 3.0 min |
| Preflight self-test | pass, 0 failures |
| Preflight staging / production | 39 / 1 / 9 / 0 each |
| Ops scripts (ruff 0.17.5) | clean |
| `host_check.sh` | shellcheck clean |
| Proxy, `internal` TLS | 19/19 |
| Secret scans: frontend image, container logs | 0 findings |

Backend code was not changed in this phase. The Phase 9.3 backend results (PostgreSQL 299 + 1, SQLite 297 + 3)
stand.

## 5. Blockers

* **Resolved:** none.
* **Still open:**
  * S0 (new): approved commit and push of the Phase 9–9.4 work;
  * S1–S14: env file, age public keys, off-host destination and credentials, backup test approval, schedule, SMTP and
    delivery approval, GitHub environments, secrets and reviewers, hosts, `DEPLOY_DIR`, encryption at rest, first
    workflow run.
* **External services configured:** none.
* **Production blockers (unchanged):** E10 decision, penetration test, clinical review, ML validation, privacy review,
  a successful staging deployment of the same commit, encryption at rest.

## 6. What is needed from you, in order

1. Review the working tree, then approve a commit and push (S0). Nothing is committed without your instruction.
2. Repository administrator: GitHub environments `staging` and `production`, with environment-scoped secrets,
   branch rule `main` and two production reviewers (S9, S10, S12).
3. Operator: staging host, DNS, firewall, encrypted disks; run `host_check.sh` (S11, S13).
4. Operator: `staging.env` from the secret manager; preflight shows no FAIL (S1).
5. Key custodians: two age **public** keys (S2). Operator: off-host bucket and backup-only identity (S3, S4).
6. Operator: SMTP provider values (S7).
7. Written approvals: external backup test (S5), real e-mail test (S8), first staging deployment (Stage 9).
