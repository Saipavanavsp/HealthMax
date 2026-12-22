# Phase 9 — Security reassessment

This reassesses the Phase 7 residual-risk register (docs/residual-risk-register.md), including supply-chain
exceptions E1–E9, after the Phase 9 changes. It also records risks introduced by Phase 9.

Every status below is backed by evidence from this phase; no item is closed without it. **This is an internal
engineering review, not an independent penetration test.** No independent penetration test has been performed.

Status values: **Mitigated (verified)**, **Partially mitigated**, **Unchanged**, **New**.

## 1. Phase 7 open findings

| ID | Phase 7 severity | Phase 9 status | Evidence | What remains |
|---|---|---|---|---|
| P7-07 superuser DB login | Low (High with real data) | **Mitigated (verified)** | The API runs as `healthmax_app` (NOSUPERUSER, DML only). Verified on a scratch DB, the dev DB (34 tables re-owned, e2e 18/18) and staging: `CREATE`/`ALTER`/`DROP`/`TRUNCATE`/`CREATE INDEX` and writes to `alembic_version` are denied. Staging and production refuse a superuser login (a real process exited with code 3). A CI step repeats the check. | `healthmax_owner` keeps DDL rights during migrations by design. The superuser remains for roles and backups: protect `POSTGRES_PASSWORD`. |
| P7-10 no password reset / e-mail verification | Info | **Unchanged** | Not in Phase 9 scope | As before |
| P7-13 no encryption at rest | Low (High with real data) | **Unchanged, and wider**: backups are now written unencrypted too | docs/phase9-backup-restore.md "Gaps" | Encrypted volumes or managed services, plus encrypted off-host backups, **before real data** |
| P7-16 fall-model dataset version | Low | **Unchanged** | | Next training run |
| P7-03 unverified professionals | Medium | **Unchanged** (enforced in staging/production by the validator, re-verified in the staging rehearsal) | | Product work |
| P7-08 targeted lockout | Info | **Unchanged** (accepted) | | |
| P7-09 rate limits fail open without Redis | Info | **Unchanged** (accepted). Redis outages are now alerted (*HealthMaxDependencyDown*). | Alert rule and promtool test | |
| P7-11 no TLS | Info | **Partially mitigated** | TLS at the Caddy proxy: TLS 1.3, HSTS, HTTP→HTTPS, internal endpoints blocked. Verified in the staging rehearsal with an internal CA. | Traffic inside the compose network (DB, Redis, S3) is still plaintext; acceptable only on one host. A real ACME certificate has not been issued (no public host). |
| P7-15 anomaly false-alarm range | Medium | **Unchanged** | | ML evaluation on consented data |
| P7-19 capacity of one process | Medium | **Unchanged; re-measured** | about 10 active users at p95 around 1 s; CPU-bound (docs/phase9-performance-report.md) | Worker split and replicas |
| P7-04 CSP `'unsafe-inline'` | Low | **Unchanged** | | Nonce-based CSP |
| P7-22 storage outage behaviour | Low | **Partially mitigated** | Readiness and metrics probes now fail in at most 3 s (were over 8 s, measured) with a fast-fail S3 probe client; the storage outage alert was verified end to end | The upload/download path still uses the 3 s connect timeout with one retry; not re-measured |
| P7-23 single-process workflow recovery | Medium | **Unchanged** | | Lease or leader election before replicas |
| P7-30 orphaned upload file | Low | **Unchanged** | | Orphan sweep |
| Backup/restore | High | **Partially mitigated** (still **High for real data**) | Backup, isolated restore with integrity checks and row counts, and drills passed twice, the second after hardening (it found and fixed a defect). Backup alerts tested. | No encryption, no off-host copy, no schedule configured on any host, no PITR (RPO 24 h). |
| AI safety (clinical) | High | **Unchanged**. Phase 9 changed no safety, approval or consent logic; the safety test suites pass. Added: an LLM circuit breaker and degradation alerts. | | Clinical safety review |
| ML validity (clinical) | High | **Unchanged**. A tampered fall classifier now falls back to rules **visibly** (logged, counted, readiness fails). | | UP-Fall and real-data evaluation |
| Evaluation labels | Medium | **Unchanged** (still draft; not marked reviewed) | | Independent reviewers |

## 2. Supply-chain exceptions E1–E9 (re-scanned 2026-11-18, Trivy 0.69.3 pinned by digest)

| ID | Phase 9 status | Evidence (HIGH/CRITICAL, total / with a fix) |
|---|---|---|
| E1 `minimatch` in typescript-eslint (dev) | **Unchanged** | Frontend production image: 0 HIGH / 0 CRITICAL |
| E2 torch (training image) | **Unchanged** | Training image not rebuilt in Phase 9 |
| E3 Debian packages in the backend image | **Unchanged** | 1 CRITICAL / 0 fixable; 133 HIGH / 0 fixable. Same as Phase 7. The image is non-root, read-only and capability-free. |
| E4 pgvector image (`gosu` Go stdlib, Debian 12) | **Unchanged, and slightly worse upstream** | 4 CRITICAL (1 fixable), 139 HIGH (25 fixable, all Go stdlib in `gosu`). Mitigation improved: the container now runs as `postgres` **from the start**, so `gosu` is never executed. It is also read-only, capability-free and has no host port in production. |
| E5 SeaweedFS `golang.org/x/net` | **Unchanged** | 1 HIGH (fixable upstream). Root filesystem now read-only with only `DAC_OVERRIDE`; no host port in production. |
| E6 `@tailwindcss/oxide-wasm32-wasi` | **Unchanged** | |
| E7 ML training image root / no healthcheck | **Unchanged** | |
| E8 lockfiles without hashes | **Unchanged** | Images are now built in the deploy workflow; hash pinning still not adopted |
| E9 setuptools in the training image | **Unchanged** | |

None of E1–E9 is resolved by Phase 9; all stay in the register.

### New exceptions introduced by Phase 9

| ID | Component | Finding | Exposure | Mitigation | Action |
|---|---|---|---|---|---|
| E10 | Reverse proxy (Caddy 2.11.9) | Upstream image: 2 HIGH. **Reduced to 1 HIGH**: `infrastructure/docker/proxy.Dockerfile` rebuilds the same Caddy version with `golang.org/x/net` v0.62.0 (fixes CVE-2026-78661; re-scanned). Remaining: `go-jose/v3` v3.0.5 CVE-2026-116587, **no fix released**; used for ACME messages with the certificate authority, not client traffic | **Internet-facing** | Patched build; digest-pinned bases; only `NET_BIND_SERVICE`; read-only; admin API off; staging rehearsal 14/14 with the patched image | Return to the upstream image once a Caddy release ships both fixes |
| E11 | Prometheus 3.16.0, Alertmanager 0.35.0, node-exporter 1.12.1 (monitoring profile) | 2 / 2 / 16 HIGH, all fixable upstream (Go `x/net`, `x/crypto`, `x/text`, stdlib) | Local-only (127.0.0.1); not routed by the proxy | Digest-pinned; nobody user; read-only; no capabilities | Re-pin to patched releases monthly; never publish these ports |
| E12 | Object store ran as uid 0 with `DAC_OVERRIDE` | **Resolved (2026-11-18)**: dev volume migrated (`chown`, 108 files, all 13 backed-up objects verified intact afterwards), service now `user: 1000:1000` with no capabilities; third restore drill passed on fresh volumes | | | Older deployments run the one-time `chown` (deployment guide) |
| E13 | Grafana 13.2.6 | **Scanned 2026-11-18**: 0 CRITICAL, 19 HIGH, all fixable upstream in bundled plugin binaries (Tempo, `golang.org/x/net`). Needs a Grafana release. | Local-only (127.0.0.1:3002); authenticated | uid 472, read-only, no capabilities, no plugin downloads, Prometheus datasource only | Upgrade when a release fixes them; weekly re-scan |

## 3. New risks and controls from Phase 9 changes

| Area | Risk | Control | Verified |
|---|---|---|---|
| `/metrics` endpoint | Operational data disclosure | Bearer token (constant-time compare), required in staging/production; not routed by the proxy; route **templates** only (a unit test checks no identifiers) | 401/401/200 in staging; proxy 404 |
| Logs | Secret or PHI leakage | Key and URL-credential redaction; no bodies or query strings; Caddy access log strips query, cookies and auth headers | Unit test; Caddy config validated |
| Backups | Contain all health data | Git-ignored; no credentials inside; restore only into isolated projects with typed confirmation; checksum verified | Negative tests: live project refused, wrong confirmation refused, tampered dump rejected, existing project refused |
| Deploy workflows | Pipeline compromise leading to production | `workflow_dispatch` only; SHA must be on main with green CI; production requires the same SHA green on staging, typed confirmation and environment reviewers; deploy-only SSH key with a pinned host key; actions pinned by SHA | actionlint clean. **Never executed** (no hosts or secrets configured). |
| API container env | Infrastructure secrets readable by the API | Superuser, owner and Grafana passwords blanked for the API | Checked inside the staging container |
| Host header | Cache poisoning / host confusion | `TrustedHostMiddleware` in deployed environments | `Host: evil.example` → 400 |

## 4. Follow-up after the 2026-11-18 decisions

| Item | Result | Evidence |
|---|---|---|
| **A-15: least-privilege object-store identity** | **Mitigated (verified).** Two identities: `healthmax-app` (the API) has Read, Write, List and Tagging on the HealthMax bucket only. `healthmax-admin` is used only by the one-shot `storage-init` job; its keys are blanked in the API and migrate containers. | On fresh isolated stores and on the live dev store: the app can head, put, get, presign, list and delete objects in the bucket. It is **denied** creating or deleting buckets, and all access to other buckets. Data was intact after migration (14/14 objects). e2e 18/18; encrypted and plaintext drills passed. |
| **Fail-open safeguard** | Scratch SeaweedFS runs started by hand **accepted invalid credentials**. The Compose-launched store does reject them (verified fresh and live), but the cause of the difference was not identified. The API now checks every 10 minutes that the store **rejects invalid credentials**, and readiness fails otherwise. The storage-init job checks this at every start, and so does every restore environment. | Unit tests (accepted bogus credentials make readiness fail); storage-init output |
| **SeaweedFS filer IAM gRPC unauthenticated** (new, internal) | SeaweedFS warned that its filer IAM gRPC service was **unauthenticated**: anyone who can reach the port could create users and policies. That port is reachable only on the compose network. A per-start random `jwt.filer_signing` key is now written to tmpfs; the warning and the IAM error are gone. | Identity injection with `weed shell s3.configure -apply` **failed both with and without** the key, so exploitability was **not demonstrated**. The key is kept as defence in depth; this is not claimed as a closed exploit. |
| **Grafana outbound plugin downloads** (new) | Grafana 13 downloaded plugins from grafana.com at start. **Fixed**: pre-install and plugin admin disabled. | Startup log shows no install attempts; datasource health OK |
| **E13 Grafana** | Now scanned: 0 CRITICAL, 19 HIGH, all fixable upstream in bundled plugins. SBOM produced. Local-only, authenticated, read-only container. | `security-reports/phase9/grafana-13.2.6.*` |
| **Backup encryption** (P7-13 for backups) | **Implemented, verified with test keys.** age, two recipients; the backup host holds public keys only. | Encrypted drill: recovery key decrypts, wrong key and tampering rejected, plaintext removed |
| **Off-host backups** | **Implemented, verified against a local test store; not configured for real.** Refuses application credentials, unencrypted files, and buckets without versioning, object lock and retention. | Refusal tests; locked test bucket refused deletion |
| **E-mail alerts** | **Implemented, verified with a local SMTP capture.** Operational content only; SMTP password in a tmpfs file; YAML injection refused. | Mailpit test, `amtool` |
| **E10 / E11** | **Retained, unchanged.** No upstream fix exists for the remaining proxy HIGH (`go-jose`). The monitoring images are the newest releases. Tracked by the weekly `security-rescan.yml`, which reports newly fixable findings. | Re-scan 2026-11-18 |

## 5. Summary

* **Closed with evidence:** P7-07 (superuser database login).
* **Reduced:** P7-11 (TLS at the edge), P7-22 (probe latency), Backup/restore (procedure and drills exist).
* **Unchanged:** all clinical, ML and evaluation risks; encryption at rest; capacity; E1–E9.
* **New:** E10–E13. E10 reduced to one HIGH with no upstream fix (patched build); E12 resolved; E11 and E13 open.
* No independent penetration test, clinical validation or regulatory assessment has been performed.
