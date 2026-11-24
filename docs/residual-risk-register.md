# Residual risk register

Risks that remain after Phase 7 (2026-11-15). The project has no named security or clinical owner yet, so "Owner"
names the role that must act; the project owner assigns people. Severity is rated for a deployment holding real
health data; the current local stack holds synthetic data only. Fixed findings are listed in the master register
([phase7-final-security-report.md](phase7-final-security-report.md#3-master-findings-register-p7-01-to-p7-30)).

**Phase 9 update (2026-11-18):** reassessed in [phase9-security-review.md](phase9-security-review.md).
* P7-07 is mitigated and verified: the API now uses a DML-only role. The row is kept below for traceability.
* P7-11, P7-22 and Backup/restore are partially mitigated.
* All other rows and E1–E9 are unchanged.
* New exceptions E10–E13 are added at the end. E10 and E11 are retained (no upstream fixes); the weekly `security-rescan.yml` workflow tracks them.
* Phase 9.1 review (2026-11-18, [phase9-1-residual-risk-review.md](phase9-1-residual-risk-review.md)): all of E1–E13 re-assessed with fresh scans. E1 is wider (new dev-only picomatch advisory without an upstream fix); E10, E11 and E13 retained; E12 closed and re-verified.
* Phase 9.2 (2026-11-19, [phase9-2-security-closure-report.md](phase9-2-security-closure-report.md)): E5 resolved (SeaweedFS 4.54); E1 back to one moderate dev-only root cause; E11/E13 counts rose with a new Go stdlib advisory (not suppressed); new E14 (cosign tool). SeaweedFS outbound telemetry found and disabled.
* Follow-up 2026-11-18: A-15 (object-store least privilege) mitigated; backup encryption and off-host copy implemented (not yet configured with real keys or a destination).

## Open, accepted and documented findings

| ID | Severity | Risk | Mitigations in place | Owner / action | Reconsider when |
| --- | --- | --- | --- | --- | --- |
| P7-07 | Mitigated (Phase 9, verified) | ~~Application connects to PostgreSQL as a superuser~~. The API now uses `healthmax_app` (DML only); migrations use `healthmax_owner`; deployed environments refuse a superuser login. | Roles job, CI least-privilege step, staging rehearsal | Protect the bootstrap superuser password (roles and backups only) | If the role model changes |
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
| Backup/restore | High (partially mitigated, Phase 9) | Real age keys and the off-host destination are not yet configured on any host; no schedule; RPO 24 h (no PITR) | Backup, isolated restore with integrity and row-count validation, age encryption (two recipients) and verified, deletion-protected off-host upload: all implemented; five passing drills incl. encrypted; backup and off-host alerts (docs/phase9-backup-restore.md) | Operator: generate keys offline, configure the destination, schedule; Platform engineer: PITR | Before any real data |
| AI safety | High (clinical) | Safety checks are lexical rules plus an LLM review that can only remove text; novel phrasings may pass | Fail-closed safety agent, bound human approvals, citation verification, red-team 8/8 | Clinical safety lead with ML engineer: clinical review and adversarial evaluation | Before any clinical use |
| ML validity | High (clinical) | Fall model synthetic-only; HAR not robust to wear position; anomaly evaluated on simulated data | Labelled everywhere; human review of every fall-like event | ML engineer: UP-Fall and real-data evaluation | Before any fall or monitoring claim |
| Evaluation labels | Medium | 30 RAG and 92 agent evaluation cases are draft (developer-written) | Reported as draft everywhere | Independent reviewers | Before quoting evaluation results as validated |

## Supply-chain exceptions E1–E9

Details and scan evidence: [supply-chain.md](supply-chain.md); latest scans in `security-reports/stage10/` and
`security-reports/stage11/`.

| ID | Affected package / service | Reason for exception | Exposure | Mitigations | Owner / action | Reconsider when |
| --- | --- | --- | --- | --- | --- | --- |
| E1 | ~~Frontend **dev** dependencies: 7 moderate (`minimatch` GHSA-g3hv-75wg-m249 via typescript-eslint)~~ **Resolved 2026-11-23 (Phase 10):** non-breaking `npm audit fix` (typescript-eslint 8.72.2 → 8.73.0, minimatch 10.2.6 → 11.0.9; 14 dev-only packages, lockfile only). `npm audit`: **0** (all and production). ESLint, tsc, Vitest 62/62 and the production build pass | — | — | — | Frontend maintainer: keep auditing in CI | — |
| E2 | `torch 2.11.0+cu128`, CVE-2025-3000 (Low), training image only | Upgrade to 2.13 changes GPU support and training reproducibility | Offline training; needs local code execution; API has no PyTorch | Training image not part of the running stack | ML engineer | Next model retraining |
| E3 | Debian 13 packages in the backend image: 1 Critical (libxml2 CVE-2026-6653) and 133 High (Kerberos libraries, libxml2, expat, tesseract/leptonica, util-linux). **Phase 9.3 (2026-11-23):** the cached local image showed 56 *fixable* HIGH (14 Kerberos CVEs × 4 packages, fixed in `1.21.3-5+deb13u2`) because Docker reused the build's `apt-get upgrade` layer; rebuilt without cache: **1 Critical / 80 High, 0 fixable** | No Debian fix published (`affected`, `will_not_fix`, `fix_deferred`) | API parses no untrusted XML; no Kerberos/GSSAPI configured; OCR input size- and time-limited in a worker | Non-root, read-only, capability-free container; build applies all available updates; CI gate fails on any fixable HIGH/CRITICAL | Platform engineer: monthly re-pin and rebuild | Debian publishes fixes |
| E4 | `pgvector/pgvector:pg16` image: 1 Critical and 25 High with an upstream fix, all in the Go standard library compiled into `gosu` 1.24.6; plus unfixed Debian 12 packages | Upstream image; building a custom PostgreSQL image is out of scope locally | `gosu` only drops privileges at container start and does no networking or TLS; port on 127.0.0.1 | Digest-pinned; `no-new-privileges` | Platform engineer: use a managed PostgreSQL in production | New upstream build; production deployment |
| E5 | ~~SeaweedFS 4.53 `golang.org/x/net` (High)~~ **Resolved 2026-11-19**: upgraded to SeaweedFS 4.54 (0 HIGH/CRITICAL). Tested on isolated stores (least privilege, early probing, storage-init) and on the live volume (18/18 documents verified against a pre-upgrade backup), drills and e2e passed | — | — | — | Re-scan weekly | — |
| E6 | `@tailwindcss/oxide-wasm32-wasi` (optional) bundles `@emnapi/*` versions that differ from its declared ranges | Upstream packaging quirk | None: never installed on Linux/Windows x64; `npm ci` succeeds | Full SBOM generated by Trivy from the lockfile | Frontend maintainer | Tailwind release |
| E7 | `ml.Dockerfile` runs as root, no HEALTHCHECK (Trivy DS-0002, DS-0026) | Offline training image with the source bind-mounted and installed editable at start | Developer machine only; not in the running stack | Separate profile (`ml`), never started by default | ML engineer | If the image is used in shared or automated environments |
| E8 | Lockfiles pin versions but not hashes | Hash pinning needs a compile step (`pip-compile --generate-hashes`) not yet adopted | A compromised package index could serve a different file for a pinned version | Versions pinned and verified; digests pinned; scans on every change | Platform engineer | Before any production build pipeline |
| E9 | `setuptools 81.0.0` in the training image: PYSEC-2026-3447, GHSA-xmj3-9gf7-h52w | torch 2.11 requires `setuptools<82`; fixes are in 83.0/84.1 | Build tool in the offline training image; not in the API image | Newest compatible release installed | ML engineer | torch upgrade (with E2) |

### Added in Phase 9 (scan 2026-11-18; details in phase9-security-review.md)

| ID | Affected package / service | Reason for exception | Exposure | Mitigations | Owner / action | Reconsider when |
| --- | --- | --- | --- | --- | --- | --- |
| E10 | Caddy 2.11.9 reverse proxy: `go-jose/v3` CVE-2026-116587 (HIGH, no fix released); the fixable `x/net` HIGH is removed by the patched build (`proxy.Dockerfile`) | No upstream fix | **Internet-facing** in production; affects ACME message handling | Patched build, read-only, only `NET_BIND_SERVICE`, admin API off | Platform engineer: re-scan monthly, switch back to upstream when fixed | go-jose / Caddy release |
| E11 | Prometheus 3.16.0 / Alertmanager 0.35.0: **2 / 2 HIGH**, fixable upstream only; both are the newest releases. node-exporter re-pinned to 1.13.1 (0 HIGH/CRITICAL, Phase 9.3). **Phase 10 correction:** CVE-2026-97054 (GO-2026-6859) was not dropped by the scanner; it was **re-rated HIGH → MEDIUM** (CVSS 5.9) and still applies (Go 1.27.3 binaries; DoS-class, HTTP/1 servers). The earlier "true 4 / 4" counts are withdrawn | Upstream images | 127.0.0.1 only; not proxied | nobody user, read-only, no capabilities | Platform engineer: re-pin when releases appear (weekly re-scan now derives its list from the pins and keeps all severities) | Next upstream releases |
| E12 | ~~Object store runs as uid 0~~ **Resolved 2026-11-18**: runs as uid 1000 with no capabilities | Volume migrated with `chown`; drill passed | – | – | Older volumes: one-time `chown` | – |
| E13 | Grafana 13.2.6: **19 HIGH** (current rating), all fixable only in a future release (13.3.1: 20, rejected; still newest on 2026-11-23). 15 unused plugins disabled: most findings are in binaries that never run. **Phase 10 correction:** CVE-2026-97054 is now MEDIUM, so the earlier "true 33" is withdrawn; it still applies to the server (Go 1.26.10) and the Prometheus plugin (Go 1.27.3) as a MEDIUM DoS-class issue; CVE-2026-78661 (x/net) remains HIGH in the running Prometheus plugin | No Grafana release with the fixes | 127.0.0.1 only; authenticated | Plugins disabled (not suppressed), read-only, capability-free, no plugin downloads, Prometheus-only datasource | Platform engineer: upgrade when fixed; weekly re-scan with the OSV Go cross-check | Next Grafana release |
| E14 | cosign 3.1.4 (image verification tool; CI binary and local test image): **5 HIGH** in its Go build (stdlib incl. crypto/x509 CVE-2026-111943, x/net), fixable only by a new cosign release; 3.1.4 is still the newest (2026-11-23). CVE-2026-97054 is now MEDIUM and concerns HTTP/1 servers, which a client does not expose | Upstream tool | Runs in CI/test only, against GHCR and Sigstore | Deployment trust rests on cryptographic verification of the signature and certificate identity, not on the TLS channel; pinned version and digest | Platform engineer: upgrade cosign when a rebuilt release ships | Next cosign release |

### Added in Phase 10 (2026-11-23)

| ID | Finding | Status |
| --- | --- | --- |
| P10-01 | The weekly `security-rescan.yml` scanned a hard-coded image list that had drifted from the deployed pins (SeaweedFS 4.53 and node-exporter 1.12.1 after both were upgraded; no Grafana candidate, cosign or backup tools), and kept only HIGH/CRITICAL, so severity re-ratings vanished silently (the cause of the P93-02 misreading) | **Fixed:** the list is derived from `docker-compose*.yml` and the verifier pin, reports keep all severities with MEDIUM counts, and an OSV Go-stdlib cross-check runs; guarded by `scripts/security/test_go_stdlib_crosscheck.py` (10/10, in CI) |

### Added for PR #1 CI (2026-11-24; details in pr1-ci-failure-analysis.md)

| ID | Finding | Status |
| --- | --- | --- |
| PR1-01 | Live stream: a reading saved right after a care-team grant could be filtered against the old patient set and its signal dropped (the REST API was always correct) | **Fixed** in `a8b0d8f` (broker applies access changes before later events); regression tests; green on GitHub |
| PR1-02 | Live stream over Redis: a revocation published while a backend's listener was reconnecting was lost (pub/sub does not buffer), so the revoked caregiver kept receiving "new readings" signals (IDs and counts, never values) for up to 30 s | **Fixed** in `a8b0d8f` (fail-closed resync after reconnect; versioned access reads; listener connections closed). Real-Redis tests, green on GitHub |
| PR1-03 | Software WebGL (no GPU, e.g. CI runners and some virtual desktops): the 3D image-based lighting blocked the page's main thread for ~7 s each time the dashboard was shown, so it stayed frozen showing stale data. Caused 2 flaky end-to-end tests on GitHub | **Fixed** in the seventh PR #1 commit (`fix(frontend): avoid main-thread freeze…`); GitHub verification is the CI run on that commit. Light quality (software WebGL or phone-sized viewports) uses direct and ambient light instead; desktop GPU rendering is unchanged. The longest block measured at 1 CPU drops from 7.1–7.3 s to ≤ 1.3 s. Measured with software WebGL only, not on a real GPU |
| PR1-05 | Rate limiter uses fixed windows: a burst straddling a window boundary can reach up to twice the limit (e.g. 20 sign-ins in ~1 s at 10/min), and the count restarts at each boundary. The latter made `test_login_rate_limited` fail intermittently (PR #1 CI run 45391858322) | **Documented limitation.** Tests now pin the limiter's clock, and the boundary behaviour has its own test. Consider a sliding-window or token-bucket limiter before public sign-up |
| PR1-04 | `main` has no enforceable branch protection or required checks: the private repository's current GitHub plan returns HTTP 403 for branch protection and rulesets | **Open (governance).** The owner must either upgrade the plan or make the repository public, then require the CI checks and reviews before any merge. Until then, merges rely on process |

False positives (not risks): F1 synthetic test password and public example JWT (Gitleaks); F2 "GCP service account"
pattern in Anthropic SDK docstrings (Trivy secrets); F3 `setuptools 70.3.0` listed in pip's `vendor.txt` (Trivy).
