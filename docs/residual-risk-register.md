# Residual risk register

Risks that remain after Phase 7 (2026-11-15). The project has no named security or clinical owner yet, so "Owner"
names the role that must act; the project owner assigns people. Severity is rated for a deployment holding real
health data; the current local stack holds synthetic data only. Fixed findings are listed in the master register
([phase7-final-security-report.md](phase7-final-security-report.md#3-master-findings-register-p7-01-to-p7-30)).

## Open, accepted and documented findings

| ID | Severity | Risk | Mitigations in place | Owner / action | Reconsider when |
| --- | --- | --- | --- | --- | --- |
| P7-07 | Low (High with real data) | Application connects to PostgreSQL as a superuser that owns the schema | Port bound to 127.0.0.1; parameterised queries (SQLAlchemy); authorization tests | Platform engineer: migration role plus a least-privilege runtime role | Before any shared or production deployment |
| P7-10 | Info | No password reset or e-mail verification | Admin can deactivate accounts; password change requires the current password | Product/backend: e-mail delivery, verification, reset flow | Before public sign-up |
| P7-13 | Low (High with real data) | No encryption at rest (Docker volumes, PostgreSQL, object storage) | Local machine only; synthetic data | Platform engineer: encrypted volumes / managed services, `S3_SERVER_SIDE_ENCRYPTION` | Before any real data |
| P7-16 | Low | Fall model metadata lacks the dataset version | Model labelled synthetic everywhere | ML engineer: record dataset version at the next training run | Next fall-model training (with UP-Fall) |
| P7-03 | Medium | Unverified professionals get read access when granted (write blocked only when `REQUIRE_VERIFIED_PROFESSIONALS=true`) | Enforced in staging/production by the startup validator; patient chooses whom to grant | Product: show verification status in the care-team screen; registry check | Before onboarding real professionals |
| P7-08 | Info | Targeted account lockout by anyone knowing an e-mail | Rate limits; 15-minute lockout | Accepted | If abuse is observed |
| P7-09 | Info | No rate limiting while Redis is down (fails open) | Logged; Redis restart measured at 0.7 s | Accepted | If the threat model requires fail-closed limits |
| P7-11 | Info | HTTP and no database TLS locally | Ports on 127.0.0.1; production validator requires secure cookies | Platform engineer: TLS at the proxy and to the database | Any non-local deployment |
| P7-15 | Medium | Anomaly false-alarm rate varies between simulated seed blocks (ensemble 6.4%–9.7%) | Reported as a range; highlights, not alarms | ML engineer: evaluate on real (consented) data | Before any claim about alarm rates |
| P7-19 | Medium | One backend process handles ~10 active users with p95 ≤ 1 s | Documented; rate limits | Platform engineer: replicas with shared state (see multi-replica below) | Before more than a demo audience |
| P7-04 residual | Low | CSP allows `'unsafe-inline'` scripts (Next.js bootstrap) | Other CSP directives, no third-party scripts, access token only in memory | Frontend: nonce-based CSP with dynamic rendering | Next frontend hardening pass |
| P7-22 residual | Low | Storage outage takes ~12 s to fail; download links issued while storage is down | Clear `503`; links expire in 300 s | Accepted for local use | Managed object storage |
| P7-23 residual | Medium | Workflow startup recovery assumes one backend process per database | `AGENT_RECOVER_ON_STARTUP` documented; manual resume of stalled runs works | Backend: lease or leader election | Before running replicas |
| P7-30 residual | Low | A crash between storing an upload and committing its row can still leave one unreferenced file | Failed commits clean up; hash-verified orphan clean-up procedure used in Stage 10 | Backend: periodic orphan sweep | Production storage |
| Backup/restore | High | No backup procedure; restore never tested | None | Platform engineer | Before any real data |
| AI safety | High (clinical) | Safety checks are lexical rules plus an LLM review that can only remove text; novel phrasings may pass | Fail-closed safety agent, bound human approvals, citation verification, red-team 8/8 | Clinical safety lead with ML engineer: clinical review and adversarial evaluation | Before any clinical use |
| ML validity | High (clinical) | Fall model synthetic-only; HAR not robust to wear position; anomaly evaluated on simulated data | Labelled everywhere; human review of every fall-like event | ML engineer: UP-Fall and real-data evaluation | Before any fall or monitoring claim |
| Evaluation labels | Medium | 30 RAG and 92 agent evaluation cases are draft (developer-written) | Reported as draft everywhere | Independent reviewers | Before quoting evaluation results as validated |

## Supply-chain exceptions E1–E9

Details and scan evidence: [supply-chain.md](supply-chain.md); latest scans in `security-reports/stage10/` and
`security-reports/stage11/`.

| ID | Affected package / service | Reason for exception | Exposure | Mitigations | Owner / action | Reconsider when |
| --- | --- | --- | --- | --- | --- | --- |
| E1 | `minimatch` 10.2.6 inside `typescript-eslint` 8.72.2 (frontend dev dependency), 7 moderate advisories, one root cause | Fix (11.0.1) is outside the range the latest `typescript-eslint` accepts; forcing a major override inside the linter risks breaking it | Developer machines and CI only; never shipped; the linter expands the project's own glob patterns | Production dependencies audit at 0; CI audits production dependencies | Frontend maintainer: watch `typescript-eslint` releases | `typescript-eslint` accepts minimatch 11 |
| E2 | `torch 2.11.0+cu128`, CVE-2025-3000 (Low), training image only | Upgrade to 2.13 changes GPU support and training reproducibility | Offline training; needs local code execution; API has no PyTorch | Training image not part of the running stack | ML engineer | Next model retraining |
| E3 | Debian 13 packages in the backend image: 1 Critical (libxml2 CVE-2026-6653) and 133 High (Kerberos libraries, libxml2, expat, tesseract/leptonica, util-linux) | No Debian fix published (`affected`, `will_not_fix`, `fix_deferred`) | API parses no untrusted XML; no Kerberos/GSSAPI configured; OCR input size- and time-limited in a worker | Non-root, read-only, capability-free container; build applies all available updates; CI gate fails on any fixable HIGH/CRITICAL | Platform engineer: monthly re-pin and rebuild | Debian publishes fixes |
| E4 | `pgvector/pgvector:pg16` image: 1 Critical and 25 High with an upstream fix, all in the Go standard library compiled into `gosu` 1.24.6; plus unfixed Debian 12 packages | Upstream image; building a custom PostgreSQL image is out of scope locally | `gosu` only drops privileges at container start and does no networking or TLS; port on 127.0.0.1 | Digest-pinned; `no-new-privileges` | Platform engineer: use a managed PostgreSQL in production | New upstream build; production deployment |
| E5 | `chrislusf/seaweedfs:4.53`: `golang.org/x/net/html` DoS (High) | Upstream image | HTML parser not on the S3 API path used; port on 127.0.0.1 | Digest-pinned; `no-new-privileges` | Platform engineer: managed object storage in production | Next SeaweedFS release; production deployment |
| E6 | `@tailwindcss/oxide-wasm32-wasi` (optional) bundles `@emnapi/*` versions that differ from its declared ranges | Upstream packaging quirk | None: never installed on Linux/Windows x64; `npm ci` succeeds | Full SBOM generated by Trivy from the lockfile | Frontend maintainer | Tailwind release |
| E7 | `ml.Dockerfile` runs as root, no HEALTHCHECK (Trivy DS-0002, DS-0026) | Offline training image with the source bind-mounted and installed editable at start | Developer machine only; not in the running stack | Separate profile (`ml`), never started by default | ML engineer | If the image is used in shared or automated environments |
| E8 | Lockfiles pin versions but not hashes | Hash pinning needs a compile step (`pip-compile --generate-hashes`) not yet adopted | A compromised package index could serve a different file for a pinned version | Versions pinned and verified; digests pinned; scans on every change | Platform engineer | Before any production build pipeline |
| E9 | `setuptools 81.0.0` in the training image: PYSEC-2026-3447, GHSA-xmj3-9gf7-h52w | torch 2.11 requires `setuptools<82`; fixes are in 83.0/84.1 | Build tool in the offline training image; not in the API image | Newest compatible release installed | ML engineer | torch upgrade (with E2) |

False positives (not risks): F1 synthetic test password and public example JWT (Gitleaks); F2 "GCP service account"
pattern in Anthropic SDK docstrings (Trivy secrets); F3 `setuptools 70.3.0` listed in pip's `vendor.txt` (Trivy).
