# HealthMax - Security and reliability review (2026-11-26)

**Scope:** the working tree of `phase9-integration` at `06fecf5` plus the uncommitted changes listed in
[FINAL_EXECUTION_SUMMARY.md](FINAL_EXECUTION_SUMMARY.md). **Internal review by the development team only: this is not
an independent security assessment** (that is task V-01 in [independent_validation_plan.md](independent_validation_plan.md)).
All data synthetic. No deployed environment exists.

## 1. Scanner runs (this review)

| Scan | Tool / version | Database / source freshness | Result |
|---|---|---|---|
| Container images, all severities | Trivy **0.69.3** (pinned digest) | vulnerability DB updated **2026-11-26 07:04 UTC** | table in §2 |
| Backend Python locks | pip-audit **2.10.1** (`--require-hashes`) | PyPI/OSV at run time | `requirements.lock`: 0; `requirements-dev.lock`: 0 |
| ML Python locks | pip-audit 2.10.1 | same | `requirements-ci.lock`: 0; `requirements.lock`: 0, **except `torch 2.11.0+cu128` not auditable** (PyTorch-index build, not on PyPI; its known CVE-2025-3000 is exception E2) |
| Frontend | npm audit (npm 11, lockfile) | registry at run time | all dependencies 0; production 0 |
| Secrets, git history | Gitleaks **8.30.1**, repo config | - | all refs, ~7.25 MB: **no leaks** |
| Secrets, working tree | Gitleaks 8.30.1 `dir` | - | 9 hits, **all in `.env`** (git-ignored, untracked: the local development secrets, known false-positive class F1/`.env` in docs/supply-chain.md). New and changed files: no leaks |
| Alert rules | promtool (Prometheus 3.16.0 image) | - | 21 rules valid; all unit tests pass incl. 4 new object-store tests |

## 2. Image findings (full severity; "fixable" = a fixed version exists)

| Image (pinned digest) | CRIT | HIGH | MED | LOW | UNK | Fixable CRIT/HIGH | Change since 2026-11-25 | Exception |
|---|---|---|---|---|---|---|---|---|
| `healthmax-backend:local` | 1 | 83 | 147 | 173 | 19 | **0** | MED 146 -> 147 | E3 (Debian, no fix) |
| `healthmax-frontend:local` | 0 | 0 | 0 | 0 | 0 | 0 | - | - |
| `healthmax-proxy:local` | 0 | 1 | 5 | 0 | 1 | 0 | UNK +1 | **E10** (go-jose v3, no fix) |
| `pgvector/pgvector:pg16` | 4 | 141 | 243 | 200 | 26 | 26 | MED 245 -> 243 | E4 (upstream `gosu`, Debian) |
| `redis:7-alpine` | 0 | **2** | 7 | 6 | 0 | **2** | **HIGH 0 -> 2** (CVE-2026-124709, libssl3/libcrypto3 3.5.9-r0, fixed in Alpine 3.5.9-r2) | **E15 (new)** |
| `chrislusf/seaweedfs:4.55` | 0 | 0 | 0 | 0 | **1** | 0 | UNK 0 -> 1 (GO-2026-5932, `golang.org/x/crypto` 0.58.0, severity not yet rated) | **E16 (new)** |
| `prom/prometheus:v3.16.0` | 0 | 2 | 4 | 0 | 2 | 2 | HIGH 1 -> 2 (CVE-2026-78661 `x/net` in `prometheus` and `promtool`) | E11 |
| `prom/alertmanager:v0.35.0` | 0 | 2 | 4 | 0 | 2 | 2 | HIGH 1 -> 2 | E11 |
| `prom/node-exporter:v1.13.1` | 0 | 0 | 0 | 0 | 1 | 0 | UNK +1 (GO-2026-5932) | E16 (new) |
| `grafana/grafana:13.2.6` | 0 | 19 | 58 | 5 | 5 | 19 | table of 11-25 listed 10 HIGH; register already 19 | E13 |
| `cosign:v3.1.5` | 0 | 0 | 2 | 0 | 0 | 0 | - | E14 |

Notes:
* "Fixable" in upstream images means a fixed *package/module* exists, not that a rebuilt image exists. The pinned
  `redis:7-alpine` digest is still the newest `7-alpine` build (checked 2026-11-26); no newer Prometheus,
  Alertmanager, Grafana or SeaweedFS release exists with the fixes.
* HealthMax-built images: **0 fixable CRITICAL/HIGH** (the CI gate's condition). This does **not** mean they are
  vulnerability-free: the backend carries 1 CRITICAL / 83 HIGH without fixes (E3) and the proxy 1 HIGH (E10).
* `healthmax-proxy:local` was built 2026-11-25; rebuild before any release scan.

### New exceptions (proposed; owner/reviewer to accept)

| ID | Item | Exposure | Mitigation | Revisit |
|---|---|---|---|---|
| E15 | `redis:7-alpine` OpenSSL CVE-2026-124709 (HIGH, fix in Alpine 3.5.9-r2, no rebuilt official image yet) | Redis is internal (no host port in production; `127.0.0.1` locally); TLS is not enabled in Redis, but libssl is linked | Password-protected; network-isolated | Re-pin as soon as the official image is rebuilt (weekly re-scan). Alternative if it stays unfixed: derive an image with `apk upgrade` (adds an image to the build/sign pipeline) |
| E16 | `golang.org/x/crypto` GO-2026-5932 in SeaweedFS 4.55 and node-exporter 1.13.1, severity unrated | Both internal, no host port in production | - | Next upstream releases; re-check when rated |

## 3. Application security - category by category

"Evidence" is internal (tests in CI on `6c48772` and locally on the current tree, plus Phase 7 probes). Nothing here is
an external penetration test.

| Category | Status | Evidence | Gap |
|---|---|---|---|
| Authentication | Implemented | Argon2id; timing-equalised unknown account; JWT alg/expiry/type checks; session re-check per request (`test_auth.py`, `test_security.py`, docs/penetration-testing.md "Verified controls") | External test |
| Sessions / refresh rotation | Implemented | Rotation, reuse revokes family, HttpOnly + SameSite=Strict + path-scoped cookie; reset and e-mail change revoke all sessions (`test_account_recovery.py`, `test_email_change.py`) | - |
| Account enumeration | **Partially uniform** | Reset, verification, change-email and login 401 are uniform (tests) | **Registration 409 (decision A); lockout 423 reveals existing accounts after 5 failures (AUTH-ENUM-2, new, Low)** |
| Authorization / RBAC / consent | Implemented | OpenAPI-driven cross-patient matrix, role escalation, consent withdrawal (`test_security_authz.py`, `test_rbac.py`, `test_documents_api.py`) | External test |
| Rate limiting / lockout | Implemented | Sliding window, shared via Redis, per-IP and per-address/account; lockout 5/15 min (`test_multi_replica.py`, rate-limit tests) | P7-08 targeted lockout accepted |
| SQL injection | Low surface | SQLAlchemy ORM/parameterised queries throughout; malformed-token tests include SQL meta-characters | No dedicated fuzzing; external test |
| XSS | Mitigated | React escaping; CSP (P7-04 fixed) | **Residual: CSP allows `'unsafe-inline'` scripts** (P7-04 residual) |
| CSRF | Mitigated by design | API authenticates with a bearer header (not cookies); the refresh cookie is SameSite=Strict, path-scoped; CORS allow-list (`test_system.py::test_cors_allows_configured_origin_only`) | External test |
| SSRF | Minimal surface | Only outbound calls: the operator-configured LLM endpoint and the PubMed research provider (fixed host, off by default, needs `AGENT_EXTERNAL_RESEARCH_APPROVED`). No user-supplied URL is fetched | External test |
| Path traversal | Mitigated | Object keys server-generated; tokens length/charset-checked; presigned URLs tamper-tested | External test |
| File upload | Implemented | PDF magic-byte check, `DOCUMENT_MAX_MB` (20) and `DOCUMENT_MAX_PAGES` (300) limits, server-generated storage key (`documents/{id}.pdf`; the client filename never reaches the path), CSV imports capped at 5 MB, AI-consent gate, prompt-injection scanning of PDFs (`backend/app/rag/pdf.py`, `api/v1/documents.py`, `api/v1/health.py`; `test_documents_api.py`, `test_document_intelligence.py`) | **No malware scanning** of uploaded PDFs |
| Prompt injection / agent boundaries | Implemented, internally tested | Injection in PDFs flagged and not obeyed; chat injection cannot widen scope or call tools; bound human approvals; red-team 8/8 (`test_ai_safety.py`, `test_agent_safety.py`, `test_agent_bypass.py`) | Lexical rules + LLM review; independent adversarial evaluation (V-04) |
| Object storage | Implemented | Least privilege 14/14 (+ harness check) on isolated 4.55 stores; anonymous 403 health check; open-store probes closed 3/3 | **SW-1 capacity** (monitoring added; budget = decision B) |
| TLS | Configured, not exercised on a host | Caddy config validated in CI (acme, internal) | No real certificate yet (staging) |
| Database permissions | Implemented | DML-only runtime role, CI least-privilege step | - |
| Redis exposure | Implemented | Password, no host port in production | E15 |
| Sensitive logging | Implemented | Redaction tests (`test_phase9_reliability.py::test_logs_redact_secret_fields_and_url_credentials`, audit/log hygiene in account tests) | - |
| Backup encryption / restore integrity | Implemented locally | age, two recipients; five drills incl. encrypted; restore with row counts and checksums (docs/phase9-backup-restore.md) | No real keys, no off-host destination (S2-S5) |
| Multi-replica correctness | Implemented locally | 17 tests + two-process verification 34/34 (docs/multi-replica.md) | No load balancer, no replica load test (P7-19) |
| Encryption at rest | **Not implemented locally** | Preflight blocks without evidence | P7-13, S13 |

## 4. Reliability findings from this review

| ID | Finding | Status |
|---|---|---|
| SW-1 | All 8 SeaweedFS volume slots allocated; a new bucket cannot store data; the document bucket can still grow ~3.76 GB | **Reproduced** on an isolated 4.55 store (8/8 -> new bucket write FAILED) and **recovery verified** (raise `SEAWEEDFS_VOLUME_MAX` to 20 -> new bucket write OK, 5/5 earlier objects intact). New: configurable cap (default unchanged), `scripts/backup/storage_capacity.py` (15 tests), 3 promtool-tested alerts, runbook. Budget value = owner decision B |
| SW-1a | Each new bucket reserves 7 slots at first write | Measured; used in the decision-B formula |
| CAP-1 | Capacity check right after a store restart saw 0 slots and reported CRITICAL | **Fixed** before release of the script: 0 slots = UNKNOWN (exit 3) + test |
| AUTH-ENUM-2 | Lockout 423 only for existing accounts | New, Low; documented with decision A |

## 5. Not verified in this review

* Any behaviour on a real host: TLS, DNS, SMTP delivery, alert delivery, off-host backup, encryption at rest, load.
* GitHub Actions on the current tree (the 6 local commits and the uncommitted changes have no CI run).
* Independent testing of any kind.
