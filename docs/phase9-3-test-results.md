# Phase 9.3 — Test results

Date: 2026-11-23, final working tree. Windows 11, Docker Desktop 29.9.2. Only synthetic accounts and data were used.
Local stack: frontend and backend images rebuilt in this phase; node-exporter 1.13.1. Evidence files are in
`security-reports/phase9-3/` (scans, SBOMs, pip-audit). Findings are in
[phase9-3-independent-security-audit.md](phase9-3-independent-security-audit.md).

## Summary

| # | Test | Result |
|---|---|---|
| 1 | Backend, PostgreSQL | **299 passed, 1 skipped, 0 failed** (300). The skip is `test_api_container_gets_no_storage_admin_keys`, which needs `docker-compose.yml` mounted; that file was re-run with the mount: **25/25 passed** |
| 1a | Backend lint | ruff check, ruff format (168 files) and mypy (135 files): clean |
| 2 | Backend, SQLite | **297 passed, 3 skipped, 0 failed** (300). Skips are PostgreSQL-only or need the compose file |
| 3 | Frontend unit tests (Vitest) | **64/64** (10 files) |
| 4 | TypeScript (`tsc --noEmit`) | clean |
| 5 | ESLint | clean |
| 6 | Production build (`next build`, Next.js 16.4.6 Turbopack) | succeeded; 30 pages; `/dashboard` static (○). Docker images rebuilt: frontend, and backend (runtime stage without cache) |
| 7 | Playwright (production images, port 3000) | **18/18** in 3.5 min |
| 8 | Authentication and authorization, live probe | **78/78** (cross-tenant, caregiver, professional, role restrictions, admin, session end, token tampering, anonymous) |
| 9 | All four roles | Authorization probe (patient, second patient, caregiver, professional, admin); Instant Navigation and pages for patient, caregiver, professional and admin |
| 10 | Instant Navigation validation (dev overlay) | 4 roles × 21 pages: **0 warnings**, 0 other instant-validation issues, 0 hydration or page errors; client navigation, refresh, back and forward correct |
| 10a | Server-render exposure (production build) | **79/79**: identical HTML with and without a session on 22 pages; no account data; anonymous browser calls only `auth/refresh` |
| 11 | Docker Compose validation | base, monitoring + Grafana, production overlay: valid (the overlay correctly refuses to render without `PUBLIC_HOSTNAME`) |
| 12 | Grafana checks | **18/18** (before and after the node-exporter change); only the Prometheus plugin runs; uid 472, read-only, `cap_drop: ALL`, 127.0.0.1:3002 |
| 13 | Backup and restore | encrypted drill **passed**; backup and restore refusals **8/8**; off-host refusals **7/7** |
| 14 | SMTP security (local Mailpit, test CA) | **4/4** (no plaintext fallback, untrusted certificate refused, wrong password refused, correct password delivered); password never in logs or rendered config |
| 15 | Object-storage security | open-store reproduction **0/15 open**; 7 configuration variants; health check detects a true open store (exit 1); live store: anonymous 403, 21/21 documents readable, readiness ok |
| 16 | Image signing (isolated registry, disposable keys) | **13/13**; keys destroyed; no leftovers |
| 17 | Image-verification negative tests (unit, no Docker) | **48/48** |
| 18 | SBOM and provenance | CycloneDX SBOM per scanned image; SBOM and SLSA v1 attestations required and verified (tests 16–17) |
| 19 | Vulnerability scans (Trivy 0.69.3, digest-pinned) | 13 images plus the node-exporter 1.13.1 candidate; see the table below. pip-audit: 0 (runtime 120, dev 157). npm: production 0, dev 7 moderate |
| 20 | Secret scanning (Gitleaks 8.30.1) | working tree: 9 findings, all in the git-ignored `.env`; git history: **no leaks** |
| 21 | Deployment preflight self-test | **pass, 0 failures** |
| 21a | Preflight, staging and production | **39 PASS, 1 WARNING, 9 BLOCKED, 0 FAIL** each (exit 2 = NOT READY). No `.env` value in text or JSON output |
| 22 | Operational script lint | `ruff check scripts` and `ruff format --check scripts` (ruff 0.17.5): clean, 12 files |
| — | Alert rules | `promtool check rules`: 18 rules; `promtool test rules`: SUCCESS |
| — | Workflows | actionlint 1.7.12: clean |
| — | Reverse proxy | `caddy validate`: valid in the `acme` and `internal` modes |

No test assertion was weakened. No failure was ignored.

## Failures found and how they were resolved

| Failure | Investigation | Resolution |
|---|---|---|
| `test_readiness_fails_if_the_store_accepts_invalid_credentials[None-False]` (first PostgreSQL run) | Not flaky. The host had been up 388 s, and the check compared `time.monotonic()` with a 0.0 default, so it was skipped during the first 600 s after boot | Product bug fixed (P93-01) and a deterministic regression test added; full suite green |
| Authorization probe, first run 71/78 | Two were errors in the probe itself (missing `metric_type`; wrong request field). Five were 200 responses with empty lists on caller-scoped list endpoints | Probe corrected. Empty caller-scoped lists confirmed safe in code and by the new backend test with real records present; **78/78** |
| Server-render audit, first run 78/79 | The remaining `<div hidden>` is Next.js's own empty `<!--$--><!--/$-->` marker under `<body>`, not page content | Check narrowed to hidden elements *with content*; **79/79** |
| Local backend image, 56 fixable HIGH | Cached `apt-get upgrade` layer | Runtime stage rebuilt without cache; 0 fixable |
| Open-store "control" not open | An empty identity list keeps authentication on in SeaweedFS 4.54 | A real open control (no `-s3.config`) was used; the health check detected it |

## Vulnerability scan (2026-11-23)

| Image | CRITICAL (fixable) | HIGH (fixable) | Note |
|---|---|---|---|
| healthmax-backend (rebuilt) | 1 (0) | 80 (0) | before the rebuild: 136 (56 fixable) |
| healthmax-frontend | 0 | 0 | |
| healthmax-proxy | 0 | 1 (0) | E10 |
| healthmax-backup-tools | 0 | 0 | |
| pgvector | 4 (1) | 139 (25) | E4 |
| redis | 0 | 0 | |
| seaweedfs 4.54 | 0 | 0 | |
| prometheus 3.16.0 | 0 | 2 (2) | true 4 (CVE-2026-97054 no longer reported by the scanner) |
| alertmanager 0.35.0 | 0 | 2 (2) | true 4 |
| node-exporter 1.12.1 → **1.13.1** | 0 | 16 → **0** | re-pinned |
| grafana 13.2.6 | 0 | 19 (19) | true 33 |
| grafana 13.3.1 (candidate) | 0 | 20 (20) | rejected |
| cosign 3.1.4 | 0 | 5 (5) | true 6 |

Go toolchain versions taken from binary build info (independent of Trivy): Grafana server go1.26.10, Prometheus
plugin go1.27.3, Prometheus go1.27.3, Alertmanager go1.27.3, node-exporter 1.12.1 go1.26.5 → 1.13.1 go1.27.4, cosign
go1.27.1, Caddy (proxy) go1.27.4, SeaweedFS go1.26.11.

## Image verification: reasons recorded for each refusal (test 16)

| Scenario | Verifier output |
|---|---|
| tag reference | not an immutable reference (tags are refused) |
| unsigned image | no signatures found |
| wrong public key | accepted signatures do not match threshold, Found: 0, Expected 1 |
| signed, no SBOM | none of the attestations matched the predicate type: cyclonedx |
| signed with SBOM, no provenance | none of the attestations matched the predicate type: slsaprovenance1 |
| signed and attested only by an untrusted key | accepted signatures do not match threshold |
| signed repository with another image's digest | no signatures found |
| provenance for another commit | provenance does not name the expected source commit |
| tag moved to other content | new digest: no signatures found; original digest still verified |
| `--offline-test` without a key | refused by argument validation |

## SeaweedFS reproduction (test 15)

| Mode | Trials | Open | First answer |
|---|---|---|---|
| Repository service (exact compose entrypoint, synthetic keys, no host ports) | 5 | 0 | refusal at about 1.1–1.7 s |
| Hand-started (root, bind-mounted `s3.json`, no `security.toml`) | 5 | 0 | refusal at about 1.2–1.7 s |
| Restart of a healthy store on its persisted volume | 5 | 0 | refusal at about 1.2–1.7 s |
| Positive control (valid app key) | 15 | accepted in all | |

| Configuration state | Gateway | Health check |
|---|---|---|
| no `-s3.config` | **open (anonymous 200)** | exit 1 (unhealthy) |
| file missing / directory / empty / malformed | exits (fail-closed) | n/a |
| `{}` / empty identity list | closed (403) | exit 0 |

## Encrypted backup drill (test 13)

| Item | Result |
|---|---|
| Backup | 15,857,568-byte dump; 450,574 rows in 34 tables; 21 objects; Alembic 0008; 7.0 s |
| Archive | age header present; plaintext removed; no plaintext markers |
| Recovery key | decrypts |
| Wrong key, tampered archive | rejected, rejected |
| Isolated restore | `healthmax-drill` (new volumes, no host ports); rows match; 21/21 objects, 0 checksum mismatches |
| Restored API | ready (database, redis, storage, models, checkpoints ok) as the least-privilege role; synthetic sign-in 200, 3 readings |
| Restore duration | 33.9 s |
| Cleanup | isolated environment removed; temporary decrypted copy removed; ephemeral keys and test archive removed; no leftover containers, volumes or temporary folders |

## Synthetic accounts created in the local development database

Registered through the public API: `p93-*-1795416217@example.org`, `p93-*-1795417169@example.org` (probe runs),
`p93-ssr-*@example.org`, `p93-hid-*@example.org`, and the Instant Navigation probe accounts.

Administrators were created with `python -m app.cli create-admin`, with a generated password that was never printed
or stored: `p93-admin-<stamp>@example.org` (two) and `p93-inadmin-<stamp>@example.org`.

The E2E suite also created its usual synthetic accounts. No real person's data was used.
