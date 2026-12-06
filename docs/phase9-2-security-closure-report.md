# Phase 9.2 — Security closure report

Date: 2026-11-19. Repository: HEAD `7e31e75` on `main`, in sync with `origin/main`. **Nothing was committed,
pushed or deployed.** No external service was contacted beyond public metadata and image pulls (Docker Hub,
ghcr.io for the cosign image, `git ls-remote` for action tags, and npm and PyPI advisory data).

## 1. Executive summary

**Every locally actionable security gap is closed, and existing functionality is preserved** (all suites pass).
Staging and production remain **NOT READY**. The preflight reports **39 PASS, 1 WARNING, 9 BLOCKED, 0 FAIL** in
both environments. Every blocked item needs credentials, infrastructure, administrator action or written
authorization; none is a repository defect.

Main results:

1. **Image signing and provenance (the priority gap) implemented.**
   * Keyless cosign signatures, a CycloneDX SBOM attestation and SLSA v1 provenance attestations in the build job.
   * Fail-closed verification before any host contact.
   * Digest-only images end to end; tags are refused.
   * **Locally verified 7/7** with an isolated registry and a disposable test key. The keyless path on GitHub cannot
     run locally (BLOCKED).
2. **E5 resolved:** SeaweedFS 4.53 → 4.54 (0 HIGH/CRITICAL). Validated in isolation, then upgraded in place on the
   live volume with 18/18 documents verified against a pre-upgrade backup.
3. **New finding fixed:** SeaweedFS **outbound telemetry**, which was enabled by default, is now disabled.
4. **Preflight extended:**
   * new sections: supply chain (13 static checks plus a live check that the verifier refuses tags), deployment
     target (`DEPLOY_DIR`) and monitoring requirements;
   * immutable digest references only.
5. **Deploy workflow hardened:**
   * `DEPLOY_DIR` now also refuses `..` segments and system directories;
   * the pre-deploy backup is now **encrypted**, so the deploy stops if recipients are missing.
6. **Vulnerability landscape re-scanned** (14 images, SBOMs):
   * new Go stdlib advisory **CVE-2026-97054** raised the counts for Grafana, Prometheus, Alertmanager and
     node-exporter;
   * E13 now has **3 findings in running code**, not 1;
   * new exception **E14** (the cosign tool itself);
   * npm development advisories fell from 18 to 7 because of an advisory-database change; nothing was suppressed.
7. **Two-custodian key lifecycle documented**, including the test-only key exception (age and cosign).

## 2. Changes implemented and files modified (Phase 9.2 only)

| File | Change |
|---|---|
| `.github/workflows/deploy-reusable.yml` | Build job: `id-token: write`; resolve digests; cosign-installer `756fe2d…` (v4.1.3) with cosign v3.1.4; `cosign sign`, attestations (`cyclonedx`, `slsaprovenance1`); outputs are digest references. Deploy job: `packages: read` only; checkout plus verification (`verify_image.py`, signer pinned to `deploy-reusable.yml@refs/heads/main`) **before SSH**; host pulls digests; `backup.py --encrypt`; `DEPLOY_DIR` refuses `..` and system directories. |
| `.github/workflows/deploy-staging.yml`, `deploy-production.yml` | Grant `id-token: write` to the reusable workflow |
| `.github/workflows/ci.yml` | Ops job runs `test_preflight.py` and `test_image_signing.py` |
| `scripts/deployment/verify_image.py` | **New.** Fail-closed verifier: digest-only, signature plus required attestations, subject equals the digest, SBOM must be non-empty; keyless or (test-only) key mode; `--offline-test` refused without a key |
| `scripts/deployment/test_image_signing.py` | **New.** Isolated-registry signing test with a disposable key (7 scenarios) |
| `scripts/deployment/preflight.py` | Digest-only image refs; new sections (supply chain, deployment target, monitoring requirements); `--deploy-dir` |
| `scripts/deployment/test_preflight.py` | New assertions: supply chain, tag vs digest refs, 6 `DEPLOY_DIR` cases |
| `docker-compose.yml` | SeaweedFS `4.54@sha256:4b42c212…`; `-master.telemetry=false` |
| Docs | New: this report. Updated: `residual-risk-register.md` (E1, E5, E11, E13, new E14), `phase9-backup-restore.md` (two-custodian lifecycle, test-key exception), `phase9-deployment-guide.md` (signing), `phase9-1-grafana-security.md`, `phase9-1-storage-security.md`, `phase9-1-github-validation.md` (9.2 addenda), `production-readiness-checklist.md` |

No backend application code changed, and no test assertion was weakened.

## 3. Security improvements: before and after

| Area | Before (Phase 9.1) | After (Phase 9.2) |
|---|---|---|
| Image integrity at deploy | Tag `ghcr.io/…:<sha>` (mutable), no signature | Digest only; signature, SBOM and provenance verified fail-closed before host contact |
| Signer trust | n/a | Only this repository's `deploy-reusable.yml` on `main` via GitHub OIDC (keyless; public transparency log) |
| Build/deploy permission split | Build `packages: write` | The build can sign (`id-token`); the deploy job cannot sign and is read-only |
| Pre-deploy backup | Plaintext | **Encrypted** (age); fails closed without recipients |
| `DEPLOY_DIR` | Character allow-list | Plus no `..` and no system directories (workflow and preflight agree) |
| Object store | SeaweedFS 4.53 (1 HIGH), telemetry **on** | 4.54 (0 HIGH), telemetry **off** |
| Preflight | 23 PASS / 7 BLOCKED (33 checks) | 39 PASS / 1 WARNING / 9 BLOCKED (49 checks) |

## 4. Vulnerability findings (fresh, 2026-11-19; Trivy 0.69.3 pinned; `security-reports/phase9-2/`)

| Image | CRITICAL (fixable) | HIGH (fixable) | 9.1 (HIGH) | Note |
|---|---|---|---|---|
| healthmax-backend (E3) | 1 (0) | 133 (0) | 133 | Debian, no fixes |
| healthmax-frontend | 0 | 0 | 0 | |
| healthmax-proxy (E10) | 0 | 1 (0) | 1 | go-jose, no fix released |
| healthmax-backup-tools | 0 | 0 | 0 | |
| pgvector (E4) | 4 (1) | 140 (26) | 139 | the pinned digest **is** the newest `0.8.7-pg16` |
| redis | 0 | 0 | 0 | |
| **seaweedfs 4.54 (E5)** | 0 | **0** | 1 (4.53) | **resolved** |
| prometheus (E11) | 0 | 4 (4) | 2 | newest release; +CVE-2026-97054 |
| alertmanager (E11) | 0 | 4 (4) | 2 | newest release; +CVE-2026-97054 |
| node-exporter (E11) | 0 | 17 (17) | 16 | newest release |
| grafana 13.2.6 (E13) | 0 | 33 (33) | 19 | +14 = CVE-2026-97054; 30 in disabled plugins, **3 in running code** |
| grafana 13.3.1 (candidate) | 0 | 35 (35) | 20 | rejected |
| cosign 3.1.4 tool (E14, new) | 0 | 6 (6) | — | newest cosign; Go 1.27.1 build |

Dependencies:
* Python (`pip-audit`): **no known vulnerabilities** in `requirements.lock` or `requirements-dev.lock`.
* npm production: **0**.
* npm development: **7 moderate, 0 high**. There is one root cause, `minimatch` GHSA-g3hv-75wg-m249 via
  typescript-eslint. The high picomatch advisory seen on 2026-11-18 is no longer reported; the lockfile is
  unchanged, so this came from the advisory database. A non-breaking update exists and was not applied (see E1).

## 5. Test results (final working tree, 2026-11-19)

| # | Test | Result |
|---|---|---|
| 1 | Backend PostgreSQL | **298 passed**; ruff, format and mypy clean |
| 2 | Backend SQLite | **296 passed, 2 skipped** |
| 3 | Frontend unit tests | **64/64** |
| 4 | TypeScript | clean |
| 5 | ESLint | clean |
| 6 | Production frontend build | succeeded (Docker image), deployed to the dev stack |
| 7 | Playwright | **18/18** |
| 8 | Docker Compose validation | base, monitoring + Grafana, production overlay: valid |
| 9 | Grafana security | 18/18 checks; only the `prometheus` plugin runs; 36 plugins; read-only, uid 472, 127.0.0.1 only |
| 10 | Backup/restore drills | encrypted **passed** (recovery key decrypts, wrong key and tamper rejected, plaintext removed, 0 leftovers); plaintext **passed**; refusals **8/8**; off-host rules **7/7**; on the SeaweedFS 4.54 test store: versioning and lock required, upload verified, deletion refused |
| 11 | SMTP (local capture) | TLS/certificate/auth/redaction **4/4**; content suite PASS (2 firing, 2 resolved); recipient validation 5/5 (valid accepted; malformed, injection, no port and bad `require_tls` refused) |
| 12 | Object storage | fresh 4.54 store: least privilege 0 failures, early probing closed ×2; live after upgrade: 18/18 documents intact, app checks pass, readiness ok |
| 13 | Image signing and verification | **7/7** (valid; tag refused; unsigned refused; wrong key refused; missing SBOM refused; moved tag refused while the original digest still verifies; offline-without-key refused); disposable keys destroyed |
| 14 | SBOM and vulnerability scans | 14 images: vuln JSON plus CycloneDX SBOM each |
| 15 | Secret scanning | Gitleaks working tree: only the git-ignored `.env` (9); git history: **no leaks** (5 commits) |
| 16 | Preflight self-tests | **31/31 assertions pass**; no secret value in text or JSON output |
| — | Other | actionlint clean (5 workflows); ops-script lint clean (11 files); promtool 16 rules and tests pass; Caddy valid (both TLS modes); workflow preflight step: 6 scenarios correct and step order verified |

Two items were investigated rather than glossed over:
* A background email-suite job reported exit 1. The cause is the job's last command, the *expected* rejection of an
  invalid `require_tls` value; every assertion passed.
* The live least-privilege probe again reported the harness's own first admin write into a brand-new scratch bucket
  as `InternalError`. This is known volume-allocation behaviour and is unrelated to the application identity.

## 6. Remaining exceptions

| ID | Status |
|---|---|
| E1 | Open, back to the original form: dev-only, 7 moderate (`minimatch`); production 0 |
| E2 | Open: torch in the offline training image |
| E3 | Open: backend Debian packages, none fixable |
| E4 | Open: pgvector; the pin is the newest build |
| **E5** | **Resolved** (SeaweedFS 4.54) |
| E6 | Open (not installed) |
| E7 | Open: ML image runs as root (offline) |
| E8 | Open: lockfiles without hashes |
| E9 | Open: setuptools in the training image |
| E10 | Open, retained: proxy go-jose HIGH, no fix released (Internet-facing) |
| E11 | Open, retained: monitoring images, newest releases, fixable upstream only |
| E12 | Closed (re-verified) |
| E13 | Open: Grafana, 33 HIGH; 3 in running code (server binary and Prometheus plugin), local-only and authenticated |
| **E14** | **New, open**: cosign 3.1.4 (CI/test tool) has 6 HIGH in its Go build, including crypto/x509. Trust rests on cryptographic signature and identity verification, not on TLS; upgrade when a rebuilt release ships. |

Other open items:
* The open state of hand-started SeaweedFS stores: **root cause undetermined**. It reproduces on 4.53 and 4.54,
  and the bind-mount hypothesis was rejected. Safeguards are verified.
* The clinical, ML and evaluation-label risks are unchanged.
* No independent penetration test has been performed.

## 7. External blockers (BLOCKED — require credentials, infrastructure, authorization)

| # | Item | Owner |
|---|---|---|
| 1 | Staging and production env files | Operator |
| 2 | age **public** recipients (two-custodian ceremony) | Key custodians |
| 3 | Off-host backup destination and backup-only credentials; the authorized 8-step external test | Operator, plus written approval |
| 4 | Backup schedule on the host | Operator |
| 5 | SMTP provider, sender, recipients and credentials; the authorized delivery test | Operator, plus written approval |
| 6 | GitHub environments, secrets, variables and ≥2 required production reviewers | Repository administrator |
| 7 | Deployment hosts and `DEPLOY_DIR` | Operator / administrator |
| 8 | First real workflow run: keyless signing and verification, CI on GitHub | Owner (needs a commit and push, not done) |
| 9 | Encryption at rest (P7-13) | Operator |

## 8. Operational requirements

* Two custodians on two sites; quarterly real-key restore drills; rotation yearly or on custodian change; never a
  private key on any networked system (docs/phase9-backup-restore.md, "Two-custodian key lifecycle").
* Weekly `security-rescan.yml`, plus re-pin on upstream fixes (E10, E11, E13, E14). Re-scan whenever the advisory
  database changes materially. This phase showed that counts move without any image change.
* Before every deployment request: `python scripts/deployment/preflight.py --environment <env> --deploy-dir <path>`
  must show 0 FAIL and no BLOCKED.
* Never re-enable disabled Grafana plugins without a re-scan; never publish Grafana or Prometheus ports.

## 9. Readiness assessment

* **Staging: NOT READY.** The repository side is complete and verified locally (0 FAIL). Nine BLOCKED items remain,
  all external; the keyless signing path is unproven until the first real run.
* **Production: NOT READY.** Beyond staging it needs:
  * encryption at rest;
  * a documented decision on E10 (Internet-facing proxy);
  * an independent penetration test;
  * clinical safety review;
  * ML validation (UP-Fall, consented real data);
  * independent review of the evaluation labels;
  * privacy and regulatory assessment.

  Local simulations are not evidence for any external dependency.

## 10. Exact next commands

```bash
# 1. Preflight (re-run after every configuration step; target: 0 FAIL, 0 BLOCKED)
python scripts/deployment/preflight.py --environment staging --deploy-dir /opt/healthmax
python scripts/deployment/test_preflight.py
python scripts/deployment/test_image_signing.py

# 2. Key custodians, offline machine only (public lines go to the backup operator; .key files stay offline)
age-keygen -o primary.key
age-keygen -o recovery.key

# 3. Repository administrator: docs/phase9-1-github-validation.md checklist (no tokens in chat)

# 4. Owner, when you decide to: review the working tree, commit and push (not done here); wait for green CI

# 5. With written approval only: the authorized off-host backup test and e-mail delivery test
#    (docs/phase9-backup-restore.md, docs/phase9-1-email-validation.md)

# 6. GitHub Actions -> "Deploy to staging" with the full commit SHA; confirm in the job log that the
#    "Verify image signatures, SBOM and provenance" step passed before the SSH step ran
```
