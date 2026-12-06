# Phase 9.3 — Independent security audit

Date: 2026-11-23. Repository: HEAD `7e31e75` on `main`, level with `origin/main`. Nothing was committed, pushed or
deployed. Only synthetic accounts and synthetic data were used. Companion documents:
[phase9-3-test-results.md](phase9-3-test-results.md), [phase9-3-blocker-register.md](phase9-3-blocker-register.md),
[phase9-3-staging-readiness.md](phase9-3-staging-readiness.md).

## 1. Executive summary

This phase did not assume earlier reports were correct; every area was rechecked against the repository and the
running local stack.

* **No CRITICAL or HIGH finding.** Authentication and authorization held under live attack from five synthetic
  accounts (one per role, plus a second patient): **78/78 checks**. The server-rendered HTML holds no patient data:
  **79/79 checks**.
* **4 MEDIUM, 6 LOW and 7 INFORMATIONAL findings.** Every MEDIUM and LOW finding was fixed, except the scanner false
  negative (P93-02). That one is a scanner-process issue: it is documented and the true counts are recorded.
* **Most important finding:** for the first 10 minutes after the host boots, the backend's check that the object
  store refuses invalid credentials was skipped. That is the start-up window in which an open store must be caught.
  It is now fixed, with a regression test (P93-01).
* **The scanner under-reports.** The 2026-11-23 Trivy database no longer reports CVE-2026-97054, yet the advisory
  is still valid and the affected binaries were confirmed from their embedded Go build information. Raw scanner
  counts went **down** with no image change. The true counts are kept in the register, and nothing was suppressed
  (P93-02).
* **The local images were missing Debian security fixes.** The cached `apt-get upgrade` layer left 56 fixable HIGH
  findings in the local backend image. A rebuild without cache gives 0 fixable (P93-03).
* **Hardening added:**
  * two authentication-abuse alerts (P93-04);
  * the image verifier binds the provenance to the deployed commit and fails closed on any unexpected error
    (P93-05);
  * the private test-key containers now run on an internal network (P93-06);
  * 5 new image-verification scenarios and a 48-check verifier unit test (P93-07);
  * node-exporter upgraded to a release with 0 HIGH (P93-09).
* **SeaweedFS "intermittently open store": 0 of 15 fresh, isolated stores opened.**
  * The only open state found is a gateway started **without** `-s3.config`, which is SeaweedFS's default.
  * A missing, unreadable or malformed configuration makes the gateway exit (fail closed).
  * The repository's health check detects a genuinely open store.
  * Root cause: substantially explained, not definitively confirmed.
* **Staging: NOT READY. Production: NOT READY.** The repository side reports 0 FAIL. Nine BLOCKED preflight items
  remain, plus the external items in the blocker register. None can be resolved locally.

## 2. Scope and method

| Area | Method |
|---|---|
| A. Dashboard authentication and the Instant Navigation fix | Code review (AppShell, layouts, auth provider, API deps, access control, stream); live probes on the production build (port 3000) |
| B. Image signing and supply chain | Workflow and verifier review; isolated-registry tests with disposable keys; unit tests with hostile cosign outputs and signer identities |
| C. Vulnerability management | Fresh Trivy 0.69.3 scans (13 images plus a candidate), SBOMs, npm and pip audits, upstream release check, Go build-info extraction, OSV and Go vulndb lookups |
| D. SeaweedFS | Configuration review; 15 isolated reproduction trials (3 start modes); 7 configuration variants; open-store control; live store check |
| E. Backup and recovery | Encrypted drill with ephemeral test keys; 8 restore/backup refusal tests; 7 off-host refusal tests; leftover checks |
| F. Application security | Live cross-tenant and role probe (78 checks); code review of authentication, sessions, hashing, CSRF, SSRF, uploads, SQL, rate limits; backend suites |
| G. Monitoring and incident response | Rule review; promtool tests; Grafana checks; Alertmanager grouping and inhibition; local SMTP suite |
| H. Deployment and infrastructure | Preflight and its self-test; Compose (3 variants); actionlint; Caddy (2 TLS modes); container hardening; secret scan |

Restrictions observed:
* no commit, push or deployment;
* no operational keys, and no secret printed;
* no real SMTP server, external backup or GitHub change;
* no deletion of existing data;
* no reset, stash or discard of the pre-existing uncommitted work.

Network use was limited to:
* public metadata: GitHub release pages, OSV, Go vulndb;
* public image pulls;
* the Trivy and npm/PyPI advisory databases.

## 3. Findings

Severity: CRITICAL, HIGH, MEDIUM, LOW, INFORMATIONAL. "Fixed" means changed in the working tree and re-tested.

| ID | Severity | Area | Finding | Status |
|---|---|---|---|---|
| P93-01 | MEDIUM | D/F | Object-store auth-enforcement readiness check skipped for 10 min after host boot | **Fixed** + regression test |
| P93-02 | MEDIUM | C | Trivy database dropped a valid advisory (CVE-2026-97054): silent under-reporting | Documented; true counts recorded |
| P93-03 | MEDIUM | C/H | Local backend image missed Debian security updates (cached `apt-get upgrade` layer): 56 fixable HIGH | **Fixed** locally (rebuilt); CI builds are uncached |
| P93-04 | MEDIUM | G | No alert for authentication abuse (credential stuffing, authorization probing) | **Fixed**: 2 alerts, tests, runbooks |
| P93-05 | LOW | B | Verifier did not bind provenance to the deployed commit; an unexpected error aborted with a traceback | **Fixed** |
| P93-06 | LOW | B | Signing test used the private test key in containers that had Internet egress | **Fixed** (internal network, asserted) |
| P93-07 | LOW | B | Negative-test gaps: missing provenance, untrusted signer, digest mismatch, keyless identity patterns | **Fixed** (+5 scenarios, +48 unit checks) |
| P93-08 | LOW | F | Authorization tests never exercised patient-filtered lists when the target patient has records | **Fixed** (test added; no vulnerability) |
| P93-09 | LOW | C | node-exporter 1.12.1: 17 HIGH (16 reported + 1 dropped by the scanner) with a fixed release available | **Fixed**: 1.13.1, 0 HIGH |
| P93-10 | LOW | E | Nine plaintext backups of the development database (synthetic data, Argon2 hashes, documents) in git-ignored `backups/` | Documented; operator to purge before any real data |
| P93-11 | INFO | F | Open live streams may deliver event *signals* (ids, no data) for up to 30 s after logout or revocation | Accepted; REST access ends immediately |
| P93-12 | INFO | F | Patients get 403 for another patient's id and 404 for an unknown id (existence oracle) | Accepted: ids are random UUIDs |
| P93-13 | INFO | H | Security harnesses (Grafana, SMTP, storage, backup refusals, scans) live outside the repository | Recommendation |
| P93-14 | INFO | D | SeaweedFS secrets are written into JSON with `printf`; a `"` or `\` in a key yields a malformed file | Fail-closed (gateway exits); keys must be alphanumeric |
| P93-15 | INFO | F/H | Per-client rate limits depend on Next.js forwarding `X-Forwarded-For` unchanged | Verify on the first staging deployment |
| P93-16 | INFO | A | Instant Navigation fix verified safe; Next.js renders its own empty `<div hidden>` | No action |
| P93-17 | INFO | D | Filer IAM gRPC unauthenticated (known); static identities visible in `docker inspect` to host administrators | Unchanged; operator-controlled |

### P93-01 (MEDIUM, fixed): auth-enforcement check skipped after host boot

* **Where:** `backend/app/storage/__init__.py`, `S3Storage._assert_auth_enforced`.
* **Cause:** the last-checked time defaulted to `0.0` and was compared with `time.monotonic()`. On Linux that clock
  counts from **host boot**, so `monotonic() - 0.0 < 600` held, and the probe with deliberately invalid credentials
  was skipped for the first 10 minutes of uptime.
* **Impact:** after a reboot, an object store that accepts any credentials passed readiness and fed
  `healthmax_dependency_up{dependency="storage"}=1` for up to 10 minutes. That is the start-up window in which the
  unexplained open-store state was seen. The store's own health check still worked; this was the second, backend
  layer.
* **How it was found:** `test_readiness_fails_if_the_store_accepts_invalid_credentials[None-False]` failed. Docker's
  VM had been up 388 s (`/proc/uptime`), so the test failed now and passed in Phase 9.2.
* **Fix:** the attribute is `None` ("never checked") until the first successful check.
  * New test `test_open_store_is_detected_right_after_host_boot` pins the clock at 5 s and expects the open store to
    be detected. It also checks that an enforcing store is re-checked only once per interval.
  * The other `monotonic()` caches were reviewed. They are throttles or caches without security effect, and the
    circuit breaker already uses `None`.

### P93-02 (MEDIUM, documented): scanner false negative for CVE-2026-97054

| Image | Trivy 2026-11-19 | Trivy 2026-11-23 | CVE-2026-97054 in Go build info (independent) | True HIGH |
|---|---|---|---|---|
| Grafana 13.2.6 | 33 | 19 | server go1.26.10, plugins go1.27.3: **affected** | 33 |
| Prometheus 3.16.0 | 4 | 2 | go1.27.3: **affected** | 4 |
| Alertmanager 0.35.0 | 4 | 2 | go1.27.3: **affected** | 4 |
| node-exporter 1.12.1 | 17 | 16 | go1.26.5: **affected** (replaced by 1.13.1: go1.27.4, 0 HIGH) | 17 → 0 |
| cosign 3.1.4 | 6 | 5 | go1.27.1: **affected** (client only; the flaw is in HTTP/1 servers) | 6 |
| Caddy proxy / SeaweedFS 4.54 | — | — | go1.27.4 / go1.26.11: not affected | — |

* **Upstream record:** OSV and vuln.go.dev both list `GO-2026-6859` (alias CVE-2026-97054): "HTTP/1 server crash due
  to MaxBytesReader header race in net/http". It is **not withdrawn**. Affected: `introduced=0, fixed=1.26.11` and
  `introduced=1.27.0-0, fixed=1.27.4`.
* **Scanner:** the image digests are unchanged, so the drop comes from the scanner database.
* **Exploitability in HealthMax:**
  * DoS-class: a crash of an HTTP/1 server whose handler reads the body while writing the response.
  * The affected servers (Grafana, Prometheus, Alertmanager) listen on 127.0.0.1 or the internal Docker network
    only, and are never proxied.
  * The Grafana plugin speaks gRPC, not HTTP/1.
  * cosign is a client.
  * Residual: local denial of service of monitoring components. LOW in context.
* **Process implication:** the CI gate and the weekly re-scan trust a single scanner database. A database regression
  can hide findings. Recommendation: cross-check Go binaries with `govulncheck` or OSV on a schedule. The extraction
  script used here reads Go build info without running the binary.

### P93-03 (MEDIUM, fixed locally): stale Debian packages from the build cache

The backend Dockerfile runs `apt-get update && apt-get upgrade`, but `docker compose build` reused that layer from
17–19 November.

| | Before | After |
|---|---|---|
| Local image | 1 CRITICAL / 136 HIGH, **56 fixable**: CVE-2026-107364, -112315, -112316 and 11 more, in `libgssapi-krb5-2`, `libk5crypto3`, `libkrb5-3`, `libkrb5support0` at `1.21.3-5+deb13u1` | Rebuilt with `--no-cache-filter runtime`: `deb13u2`, **1 CRITICAL / 80 HIGH, 0 fixable** |

* The deploy workflow builds on fresh GitHub runners, where its Trivy gate (`--ignore-unfixed --exit-code 1`) would
  have caught this.
* Release builds must stay uncached, or use `--pull --no-cache`.

### P93-04 (MEDIUM, fixed): no authentication-abuse alerting

Two alerts were added to `infrastructure/monitoring/prometheus/rules/healthmax-alerts.yml` (group
`healthmax-security`). They use only route-template and status labels, so no users, IPs or ids appear:
* `HealthMaxAuthAbuse`: 50 or more 401/429 responses on login, refresh and register within 10 minutes;
* `HealthMaxAuthorizationProbing`: 100 or more 403 responses within 10 minutes.

Evidence:
* promtool: 18 rules; unit tests pass for attack traffic (alerts fire with exact values 80 and 150) and for normal
  use (no alert);
* runbooks added to `docs/phase9-observability.md`.

### P93-05, P93-06, P93-07 (LOW, fixed): image verification

* **`verify_image.py`:**
  * `--expect-commit <40-hex>` requires the SLSA provenance to name the deployed commit. It is refused without
    `--require-attestation slsaprovenance1` or with a short id.
  * Any unexpected exception (cosign missing, timeout, unexpected output) now reports `FAIL` for that image and
    continues with the others. Previously it aborted with a traceback; that was still a failing exit, but without a
    per-image report.
* **`deploy-reusable.yml`:** passes `--expect-commit "$SHA"`.
* **`test_image_signing.py`:**
  * the private test key is used only on a Docker `--internal` network, asserted by checking the container has no
    default route;
  * new scenarios: missing provenance, image signed and attested only by an attacker key, signed repository name with
    another image's digest, and provenance commit match and mismatch. **13/13.**
* **`test_verify_image.py` (new, no Docker, added to CI):** 48 checks.
  * Crafted outputs: wrong digest, empty or malformed signatures, timeout, wrong predicate type, empty SBOM, missing
    or mismatched provenance, envelope without payload.
  * The **exact** keyless identity pattern from the workflow is matched against hostile identities: other
    repository, fork, a look-alike name where `.` would otherwise act as a wildcard, other workflow, look-alike
    workflow file, feature branch, `main-evil`, tag ref, pull-request ref, other host prefix. **All refused.**

### P93-08 (LOW, fixed): authorization coverage

* **Question:** `report_service.list_visible` selects any patient's reports by `patient_id` in SQL and filters them in
  Python with `can_view`. Is that safe?
* **Code review:** `can_view` refuses non-creators, non-patients, non-linked members and administrators. Totals are
  computed after filtering. `/notifications` and `/agents/runs` are scoped to the caller in SQL.
* **New test:** `test_patient_filtered_lists_hide_existing_records_from_others` creates a run, a report and
  notifications for the victim first. A stranger patient, a stranger caregiver, the admin and a revoked caregiver
  then each get a denial or an empty list with `total` 0. **No vulnerability.**

### P93-09 (LOW, fixed): node-exporter

* Re-pinned `prom/node-exporter:v1.13.1@sha256:7296504d…` (released 2026-11-19, Go 1.27.4).
* Trivy: 0 HIGH/CRITICAL, previously 16.
* Verified live: Prometheus target up; 49 filesystem series used by the disk alert; 4 backup textfile series.

### P93-10 (LOW, documented): plaintext development backups

* `backups/` (git-ignored) holds nine plaintext backup folders (`db.dump`) from Phases 9–9.2. They contain the
  synthetic development database, including Argon2id hashes and synthetic document copies.
* This phase's drill produced only an encrypted archive, which was removed after verification.
* **Not deleted:** this phase may not delete existing data.
* **Action:** the operator deletes them before any real data enters this environment. Production uses `--encrypt`
  only; the deploy workflow enforces it.

## 4. Audit A — Dashboard authentication and the Instant Navigation fix

| Question | Answer | Evidence |
|---|---|---|
| 1. Does server-rendered HTML contain patient information? | **No** | No server component in `app/` fetches data or reads cookies or headers, and there is no middleware. On all 22 app pages the HTML is **byte-identical** with and without a session cookie (scripts and nonces excluded) and contains no marker from the signed-in account |
| 2. Can signed-out visitors see protected data in page source? | **No** | The hidden server copy contains only the loading skeleton ("Loading your dashboard…") |
| 3. Does hidden content trigger server-side data fetching? | **No** | `/dashboard` is a static (○) page in the build; pages fetch only through TanStack Query in the browser |
| 4. Can hidden components trigger API requests? | **No** | `ServerRenderOnly` suspends in the browser, so the subtree never mounts. An anonymous browser made only `POST /api/v1/auth/refresh` across 5 protected pages |
| 5. Another patient's data? | **No** | 24 cross-tenant checks (reads, writes, deletes, analysis and agent runs) denied, or empty for caller-scoped lists; owner's reading intact |
| 6. Patient using caregiver or professional functions? | **No** | `/care/overview` shows only the patient's own data; `/patients/{other}` 403 |
| 7. Non-admins on admin content? | **No** | 5 admin GETs and 1 PATCH → 403 for patient, caregiver and professional; the UI shows no administration data |
| 8. Does session end immediately block protected operations? | **Yes** | Old token 401 right after logout; refresh 401; revoking from another device, removing a caregiver and deactivating an account all take effect on the next request (`get_current_user` checks the session on every call). Live streams re-check within 30 s (P93-11) |
| 9. Are authentication redirects reliable? | **Yes** | Anonymous `/dashboard`, `/admin`, `/monitoring`, `/documents` and `/care` all go to `/login`. Login always lands on the fixed `/dashboard`: no `next=` parameter, so no open redirect |
| 10. Hydration or caching problems? | **None** | No hydration or page errors signed in or anonymous. No `div[hidden]` with content remains after sign-in (the only one is Next.js's own empty Suspense marker). HTML is not marked private-cacheable |

Tampered tokens (`role=admin` in the payload, or a missing signature) are rejected with 401. Twelve anonymous API
calls, including `/stream` and `/users/me/export`, return 401. The administrator manages accounts only and receives
no patient health data (5 health endpoints and `/patients/{id}` denied, or empty for the caller-scoped list).

## 5. Audit B — Signing and supply chain (verified properties)

| Property | Verified value |
|---|---|
| Signing identity | GitHub OIDC (keyless), issuer `https://token.actions.githubusercontent.com` |
| Permitted repository, workflow and branch | `^https://github\.com/<repo with dots escaped>/\.github/workflows/deploy-reusable\.yml@refs/heads/main$` (anchored; 22 hostile identities refused) |
| Exact digest | `repo@sha256:<64 hex>` only. The signature payload and every attestation subject must equal the digest. The host pulls the same digests |
| SBOM | CycloneDX attestation required, with components |
| Provenance | SLSA v1 attestation required. **New:** it must name the deployed commit |
| Signature | cosign verification with the transparency log (keyless); key mode only for local tests |
| Ordering | preflight → checkout → cosign installer → **verification** → SSH (step order asserted by test) |
| Fail-closed | Any failure exits non-zero before the SSH steps. The deploy job has no `id-token` and cannot sign |
| Negative tests | unsigned; modified content (new digest); wrong key; untrusted signer only; mutable tag; moved tag; digest mismatch; missing SBOM; missing provenance; provenance for another commit; invalid or empty signature output; wrong repository, workflow or branch (pattern level) |

Limits:
* the keyless path (Fulcio certificate, Rekor) cannot run locally and stays **BLOCKED** until the first real
  workflow run;
* the provenance is generated by the workflow itself, not by an isolated builder, which roughly corresponds to SLSA
  Build L2, not L3;
* protection against a modified workflow on another branch relies on the GitHub environment's deployment-branch
  rule (`main`), which is part of the administrator checklist.

Cosign test-key exception: disposable keys were generated with `--network none` and used only on an internal network
with synthetic images. They were never exported beyond a temporary directory, which was destroyed. The run confirmed
destruction (`disposable test keys destroyed: True`), and no container, network or directory was left over. No
operational key was generated.

## 6. Audit C — Vulnerabilities (fresh scan 2026-11-23, Trivy 0.69.3 pinned)

| Image | CRITICAL (fixable) | HIGH (fixable) | True HIGH (P93-02) | Exception |
|---|---|---|---|---|
| healthmax-backend (rebuilt) | 1 (0) | 80 (0) | 80 | E3 |
| healthmax-frontend | 0 | 0 | 0 | — |
| healthmax-proxy | 0 | 1 (0) | 1 | E10 (go-jose v3: no release since v3.0.5) |
| healthmax-backup-tools | 0 | 0 | 0 | — |
| pgvector | 4 (1) | 139 (25) | 139 | E4 |
| redis | 0 | 0 | 0 | — |
| seaweedfs 4.54 | 0 | 0 | 0 | — |
| prometheus 3.16.0 | 0 | 2 (2) | 4 | E11 |
| alertmanager 0.35.0 | 0 | 2 (2) | 4 | E11 |
| node-exporter **1.13.1** | 0 | 0 | 0 | E11 (reduced) |
| grafana 13.2.6 | 0 | 19 (19) | 33 | E13 |
| grafana 13.3.1 (candidate) | 0 | 20 (20) | 35 (Phase 9.2 count) | rejected |
| cosign 3.1.4 | 0 | 5 (5) | 6 | E14 |

* **Upstream releases (2026-11-23):**
  * Grafana 13.3.1, Prometheus 3.16.0, Alertmanager 0.35.0, cosign 3.1.4 and Caddy 2.11.9 are still the newest;
  * node_exporter 1.13.1 was adopted;
  * SeaweedFS 4.55 was released today, but its image is not on Docker Hub yet (4.54 has 0 HIGH).
* **Dependencies:**
  * pip-audit: 0 known vulnerabilities (120 runtime, 157 dev);
  * npm: production 0; dev 7 moderate (E1, `minimatch`).
* **E13:** only the Prometheus plugin runs among the bundled plugins. Grafana is local-only, authenticated and
  hardened (18/18 checks).
* **E14:** a build-time and CI tool, not runtime. Trust rests on cryptographic verification, and the HTTP/1 server
  flaw is not reachable in a client. There is no safer maintained release.

## 7. Audit D — SeaweedFS

| Item | Result |
|---|---|
| Configuration | The entrypoint writes `/tmp/s3.json` (umask 077, tmpfs) from environment variables, refuses an admin key equal to the app key, unsets the secrets, writes a random filer signing key, and `exec`s `weed server -s3 -s3.config=/tmp/s3.json -master.telemetry=false`. The `&&` chain stops before `exec` on any failure |
| Identities | `healthmax-app`: Read, Write, List and Tagging on the bucket only. `healthmax-admin`: used only by storage-init |
| Exposure | 127.0.0.1:8333 locally; no host port in the production overlay; uid 1000, read-only, `cap_drop: ALL` |
| Reproduction | **0 of 15 open**: 5 repository-service trials, 5 hand-started (root, bind-mounted config), 5 restarts on a persisted volume. Each probed every 0.5 s for 60 s from container start with wrong credentials, an anonymous request and the valid key (positive control: accepted every time). The first answer after about 1.1–1.7 s was already a refusal |
| Configuration states | **Open only with no `-s3.config`** (SeaweedFS default). Missing file, directory (a failed bind mount), empty file or malformed JSON: the gateway exits fatally. `{}` or an empty identity list: closed (403) |
| Health check | On a genuinely open store (no config): exit 1, unhealthy. On closed stores: exit 0 |
| Backend layer | After P93-01, readiness detects an open store at once after boot, then every 10 minutes |
| Live store | Anonymous 403; 21/21 documents readable with the application identity; readiness ok |

Assessment of the Phase 9.1 observation:
* The repository configuration never produced an open store in any trial or mode.
* The only open state is a gateway without a configuration file, and the earlier logs show harness-generated JSON
  being mangled by PowerShell quoting.
* Most likely, the earlier open stores were started without a usable configuration.
* This is **not proven**, because the original containers no longer exist. The two detection layers are verified.

## 8. Audit E — Backup and recovery

| Control | Result |
|---|---|
| Age encryption, two recipients | Encrypted drill **passed**: age header present, plaintext removed, no plaintext markers |
| Two-custodian recovery | The **recovery** key decrypts; procedure in docs/phase9-backup-restore.md ("Two-custodian key lifecycle") |
| Key separation | One recipient refused; a private key in the recipients file refused; encryption without recipients refused |
| Restore isolation | Restored into project `healthmax-drill` with new volumes and no host ports; the live project is refused |
| Integrity | 34 tables and 450,574 rows match; 21/21 objects with 0 checksum mismatches; the API is ready on restored data as the least-privilege role; synthetic sign-in 200 with 3 readings |
| Tamper detection | Tampered archive rejected; tampered dump (one flipped byte) rejected |
| Wrong-key rejection | Wrong key rejected |
| Temporary file cleanup | Ephemeral keys and the test archive removed; temporary decrypted copy removed; no `.restore-tmp*` folders |
| Object lock and versioning | Enforced by `offsite.py` (Phase 9.1/9.2 local test store). Not re-run against a server this phase; the 7 local refusals were re-run |
| Off-host account separation | The application key, application admin secret and application endpoint are refused as the destination |
| External destination | **BLOCKED**: not configured; nothing uploaded |

The exact operational procedure is in [phase9-3-staging-readiness.md](phase9-3-staging-readiness.md), section 5.

## 9. Audit F — Application security (code review highlights)

* **Passwords:** Argon2id (`argon2-cffi` defaults).
* **Tokens:**
  * HS256 access tokens; the verifier allows only the configured algorithm and requires `exp`, `iat`, `sub`, `sid`,
    `type` and `iss`;
  * every request checks the session (`session_is_active`).
* **Sessions:** the refresh token is in an `HttpOnly`, `SameSite=strict` cookie scoped to `/api/v1/auth`. Reuse
  detection revokes the whole token family.
* **CSRF:** the API uses bearer tokens from memory; the only cookie endpoint is refresh, protected by
  `SameSite=strict`.
* **SQL:** SQLAlchemy with bound parameters throughout. The only f-string SQL is a migration with a constant. The
  ruff `S` rules are clean.
* **XSS:** the one `dangerouslySetInnerHTML` is the static theme script; there is a CSP with nonces.
* **SSRF:** no user-controlled URL is fetched. PubMed has a fixed host, is off by default and needs explicit
  approval. The LLM endpoint comes from configuration.
* **Uploads:**
  * checks: size limit, `.pdf` extension, `%PDF-` header, `%%EOF` marker, encrypted PDFs refused;
  * storage keys are generated by the server and path-checked;
  * OCR is time- and size-limited.
* **Rate limiting:** per IP, taking the configured number of hops from the **right** of `X-Forwarded-For` (P7-01 fix;
  see P93-15).
* **Logs and audit:**
  * audit entries hold actor, action, IP and user agent, but no health values;
  * metrics hold only route templates;
  * alert e-mails are operational only (SMTP suite);
  * the preflight output contains no `.env` value (checked against every value of 12 or more characters).
* **Document Q&A, ML and notifications:** covered by the backend authorization suite and the live probe.
  Notifications are scoped to the recipient in SQL; administrators receive no patient notifications.
* **Real-time:** the app uses Server-Sent Events with bearer authentication, never a token in a URL. Streams re-check
  the session and accessible patients every 30 s and on care-team changes. There are no WebSockets.

## 10. Audit G — Monitoring and incident response

| Item | Result |
|---|---|
| Service failure | `HealthMaxBackendDown`, `HealthMaxDependencyDown` (database, Redis, storage including auth enforcement, models, checkpoints) |
| Storage exhaustion | `HealthMaxDiskSpaceLow` (below 15% free; tested) |
| Backup failure | `HealthMaxBackupMissing`, `HealthMaxBackupFailed`, `HealthMaxOffsiteBackupStale` (tested) |
| Authentication abuse | **New:** `HealthMaxAuthAbuse`, `HealthMaxAuthorizationProbing` (tested) |
| Deduplication | Alertmanager groups by `alertname, component`; group interval 5 min; repeat 4 h (critical 1 h); `HealthMaxBackendDown` suppresses dependent alerts |
| Retry | Failed e-mail notifications are retried with back-off (SMTP suite: "Notify attempt failed, will retry later") |
| Monitoring authentication | `/metrics` needs a bearer token (401 without); Grafana: no anonymous access, no sign-up, default password refused (18/18) |
| Sensitive data | Metrics labels are route templates and status codes; the Grafana dashboard queries only operational metrics |
| Container health checks | Backend, frontend, database, Redis, object store (auth-enforcing), Grafana, Prometheus, Alertmanager |

Gap noted (not fixed): an unhealthy container status does not by itself raise an alert. The object store and backend
cases are covered through the readiness metric (`dependency_up`).

## 11. Audit H — Deployment and infrastructure

* **Preflight (no `--deploy-dir`):** staging and production each **39 PASS, 1 WARNING, 9 BLOCKED, 0 FAIL**. It
  modifies nothing, contacts no host and prints no secret.
  * Unsafe `DEPLOY_DIR` values are rejected: 6 cases in the self-test.
  * Tag references are refused, and the verifier refuses tags live.
  * Signing and monitoring prerequisites are checked statically.
  * Missing credentials and infrastructure are listed as BLOCKED.
* **Compose:** base, monitoring + Grafana and the production overlay are valid. The overlay refuses to render without
  `PUBLIC_HOSTNAME`.
* **actionlint:** clean on all workflows. **Caddy:** valid in the `acme` and `internal` TLS modes.
* **Containers:**
  * non-root (backend `app`, object store uid 1000, Grafana uid 472, Prometheus `nobody`);
  * read-only root filesystems; `cap_drop: ALL` (the proxy keeps only `NET_BIND_SERVICE`); `no-new-privileges`;
  * monitoring bound to 127.0.0.1.
* **Firewall and segmentation:** these are host-level assumptions, documented in the deployment guide and not
  verifiable here (BLOCKED with the hosts).

## 12. Changes made in Phase 9.3

| File | Change |
|---|---|
| `backend/app/storage/__init__.py` | P93-01 fix |
| `backend/app/tests/test_phase9_reliability.py` | Regression test for P93-01 |
| `backend/app/tests/test_security_authz.py` | Test for P93-08 |
| `scripts/deployment/verify_image.py` | `--expect-commit`; fail closed per image on unexpected errors |
| `scripts/deployment/test_image_signing.py` | Internal network for key use; 5 new scenarios (13 in total) |
| `scripts/deployment/test_verify_image.py` | **New:** 48-check unit test |
| `.github/workflows/deploy-reusable.yml` | Verification passes `--expect-commit "$SHA"` |
| `.github/workflows/ci.yml` | Ops job runs `test_verify_image.py` |
| `docker-compose.yml` | node-exporter 1.13.1 (pinned by digest) |
| `infrastructure/monitoring/prometheus/rules/healthmax-alerts.yml` | Two security alerts |
| `infrastructure/monitoring/prometheus/tests/healthmax-alerts.test.yml` | Tests for them |
| `docs/phase9-observability.md` | Two runbooks |
| `docs/residual-risk-register.md` | E3, E11, E13 and E14 updated |
| `docs/phase9-3-*.md` | The four Phase 9.3 reports |
| `security-reports/phase9-3/` | Scans, SBOMs, pip-audit JSON (untracked evidence) |

The local dev stack was rebuilt (frontend and backend images) and node-exporter was re-pinned. No test assertion was
weakened. The one relabelled test case corrected a mislabel in my own new test.

## Correction (Phase 10, 2026-11-23): P93-02 was a severity re-rating, not a dropped advisory

The Phase 9.3 conclusion in P93-02 ("the Trivy database stopped reporting CVE-2026-97054; scanner false negative";
"true HIGH counts" 33 / 4 / 4 / 6) is **wrong**, and is corrected here.

* **What happened:**
  * A full-severity re-scan with the same pinned Trivy 0.69.3 still reports CVE-2026-97054 in Grafana, Prometheus,
    Alertmanager, cosign and pgvector's `gosu`.
  * On 2026-11-19 the record was **HIGH**, with no CVSS. It is now **MEDIUM** (Red Hat CVSS 3 score 5.9).
  * The Phase 9.x scans keep only HIGH and CRITICAL, so the re-rating made the finding disappear from those reports.
* **Independent check:**
  * New `scripts/security/go_stdlib_crosscheck.py` reads each binary's Go version and queries OSV.
  * Against unfiltered Trivy reports it finds **0 gaps** across all 9 images.
  * Against the HIGH-only reports it "finds" the re-rated advisory (and every MEDIUM/LOW one), which is exactly how the
    misreading arose.
* **Corrected counts (HIGH, current rating):**
  * Grafana 13.2.6: 19 (+ CVE-2026-97054 as MEDIUM);
  * Prometheus: 2; Alertmanager: 2;
  * cosign: 5.

  The scanner numbers of 2026-11-23 are right. The advisory still applies (DoS-class, HTTP/1 servers), now rated
  MEDIUM.
* **Process fix:**
  * the weekly `security-rescan.yml` now keeps all severities and shows MEDIUM counts, so a re-rating is visible as a
    change;
  * it derives its image list from the repository's pins (it had kept SeaweedFS 4.53 and node-exporter 1.12.1 after
    both were upgraded);
  * it runs the OSV cross-check;
  * test: `scripts/security/test_go_stdlib_crosscheck.py` (10/10).
