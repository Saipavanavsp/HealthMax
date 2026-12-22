# Phase 9.1 — Residual-risk review (exceptions E1–E13)

Date: 2026-11-18. The evidence is from fresh scans: Trivy 0.69.3 (digest-pinned), npm audit, and repository
inspection. Raw files are in `security-reports/phase9-1/` (one `*.vuln.json` plus a CycloneDX `*.cdx.json` per image,
and `summary.json`). No exception is closed without fresh evidence, and none is suppressed. The canonical register
remains docs/residual-risk-register.md, updated with this review.

| ID | Original finding | Current status | Current evidence (2026-11-18) | Fix exists? | Fix applied? | Remaining exposure | Mitigation | Owner / action |
|---|---|---|---|---|---|---|---|---|
| E1 | `minimatch` 10.2.6 in typescript-eslint (frontend **dev**), 7 moderate | **Open, wider than before** | `npm audit`: **6 moderate + 12 high, all dev-only**; production dependencies **0**. New root cause: `picomatch` ReDoS GHSA-fc5q-39xc-vjpf (high) via vite, vitest, tinyglobby, fdir, fast-glob and micromatch; affected range ≤ 4.0.7 and **4.0.7 is the latest release**, so **no patched picomatch exists**. `minimatch` (moderate) has a non-breaking update (typescript-eslint 8.73.0, vitest 5.1.1 per `npm audit fix --dry-run`). | high: **no** (npm offers only major *downgrades*); moderate: yes | **No.** Dev tooling only; needs a reviewed dependency update with a full frontend regression, not done in a closure phase. | Developer machines and CI only; never shipped (the production image audit is 0) | Patterns come from the project's own config; the production audit gate in CI | Frontend maintainer: apply the non-breaking update in a dependency-update change; adopt picomatch when fixed |
| E2 | torch 2.11.0+cu128 (training image), CVE-2025-3000 low | **Open, unchanged** | `ml/requirements.lock` still pins torch 2.11.0+cu128; image `healthmax-ml:dev` present (not rebuilt, not in the running stack) | Yes (2.13) | No (changes GPU support and reproducibility) | Offline training only | Separate `ml` profile, never started by default | ML engineer, at the next retraining |
| E3 | Debian packages in the backend image | **Open, unchanged** | backend: **1 CRITICAL / 133 HIGH, 0 fixable** (identical to Phase 7 and 9) | No (Debian `will_not_fix` / `fix_deferred`) | n/a | Libraries in the image (libxml2, Kerberos, tesseract stack…) | Non-root, read-only, no capabilities; no untrusted XML or GSSAPI; OCR is size- and time-limited | Platform engineer: monthly rebuild |
| E4 | pgvector image (`gosu` Go stdlib, Debian 12) | **Open, unchanged** | **4 CRITICAL (1 fixable) / 139 HIGH (25 fixable)**, fixable ones in `gosu` | Upstream only | No (upstream image) | Database container | Runs as `postgres` from the start, so `gosu` never executes; read-only; no capabilities; no host port in production | Platform engineer: managed PostgreSQL for production, or re-pin when upstream rebuilds |
| E5 | SeaweedFS `golang.org/x/net` | **Open, unchanged** | **0 CRITICAL / 1 HIGH (fixable upstream)** | Upstream only | No | Object store; HTML parser not on the S3 path | uid 1000, no capabilities, read-only; no host port; health check requires auth enforcement | Platform engineer: next SeaweedFS release, or managed storage |
| E6 | `@tailwindcss/oxide-wasm32-wasi` packaging quirk | **Open, unchanged (not installed)** | Not present in `node_modules` on this platform | n/a | n/a | None on Linux or Windows x64 | — | Frontend maintainer: watch Tailwind releases |
| E7 | `ml.Dockerfile` runs as root, no HEALTHCHECK | **Open, unchanged** | No `USER` or `HEALTHCHECK` lines | Yes (configuration) | No | Offline training only | Not part of the running stack | ML engineer, if the image is ever used in shared environments |
| E8 | Lockfiles pin versions, not hashes | **Open, unchanged** | 0 `--hash=` entries in the backend and ML lockfiles | Yes (`pip-compile --generate-hashes`) | No | A compromised index could serve a different file for a pinned version | Exact versions, digest-pinned base images, scans on every change | Platform engineer: before the production build pipeline |
| E9 | setuptools 81 in the training image | **Open, unchanged** | Tied to torch 2.11 (E2) | Yes (with E2) | No | Offline training only | — | ML engineer, together with E2 |
| E10 | Caddy reverse proxy | **Open, reduced (retained)** | Patched build `healthmax-proxy:local`: **0 CRITICAL / 1 HIGH, 0 fixable** (`go-jose/v3` CVE-2026-116587). The fixable `x/net` HIGH was removed by the Phase 9 rebuild. | No (no go-jose fix released) | Partial (x/net) | **Internet-facing**; affects ACME message handling with the CA, not client traffic | Read-only, only `NET_BIND_SERVICE`, admin API off | Platform engineer: weekly re-scan; switch back to upstream Caddy when it ships both fixes |
| E11 | Prometheus / Alertmanager / node-exporter | **Open, unchanged (retained)** | Prometheus 2 HIGH, Alertmanager 2 HIGH, node-exporter 16 HIGH, all fixable **upstream**; the pinned versions are the newest releases | Only in future upstream releases | No | Local-only (127.0.0.1), not proxied | nobody user, read-only, no capabilities | Platform engineer: re-pin when new releases appear (`security-rescan.yml`) |
| E12 | Object store as uid 0 + `DAC_OVERRIDE` | **Closed (2026-11-18), re-verified** | Runs as uid 1000, `cap_drop: ALL`, read-only; fresh and live checks pass; documents intact | Applied | Yes | — | — | — |
| E13 | Grafana 13.2.6 bundled plugins | **Open, reduced** (see docs/phase9-1-grafana-security.md) | **0 CRITICAL / 19 HIGH, all fixable upstream**; 13.3.1 has 20 (rejected). 15 unused plugins disabled: 18/19 findings are in binaries that no longer run, and 1 is in the running Prometheus plugin. | Only in a future Grafana release | Partial (disabled, **not suppressed**) | One DoS-class HIGH in a local-only, authenticated ops tool | Local-only, authenticated, read-only, no plugin downloads, Prometheus-only datasource | Platform engineer: upgrade when fixed; weekly re-scan |

## Phase 9 findings reconfirmed this round

| Finding | Status |
|---|---|
| P7-07 superuser DB login | Mitigated (unchanged; CI least-privilege step and API role verified in Phase 9) |
| A-15 object-store least privilege | Mitigated and re-verified (docs/phase9-1-storage-security.md) |
| Intermittently open SeaweedFS stores (hand-started) | **Root cause not determined**; layered safeguards verified, including a new health check that fails on an open store |
| SeaweedFS filer IAM gRPC unauthenticated | Signing key in place; exploitability not demonstrated (unchanged) |
| Workflow `DEPLOY_DIR` injection (new, 9.1) | **Fixed**: validated in the deploy preflight; injection attempt refused |
| Clinical, ML and evaluation-label risks | **Unchanged.** Not in Phase 9.1 scope; still blockers for real use. |

No independent penetration test has been performed.
