# Independent penetration test - checklist (14.1)

| | |
|---|---|
| Status | **BLOCKED** - no independent qualified tester engaged. Nothing below is independent evidence. |
| Prepared | 2026-11-26, against `phase9-integration` (`6c48772` + the documentation commit that adds this file) |
| Companion | [security-review-pack.md](security-review-pack.md) (architecture, API inventory, roles, exposure, evidence), [api-and-data-inventory.md](api-and-data-inventory.md) (114 operations, 30 tables), [../threat-model.md](../threat-model.md), [../residual-risk-register.md](../residual-risk-register.md) |
| Data | Synthetic only. The tester creates throwaway accounts; administrators come from the CLI. No real patient data may be used. |
| Rules of engagement | Scope in security-review-pack §9; denial of service, social engineering and third-party providers are out of scope unless the owner agrees in writing. |

"Developer evidence" is what the project's own tests show (L = local, CI = GitHub Actions). The tester should treat
it as a claim to verify, not as a result.

| # | Area | What HealthMax does | Developer evidence | Tester should try |
|---|---|---|---|---|
| 1 | Authentication | Argon2id; lockout; 15-min access JWT; rotating refresh token (384-bit, hashed, HttpOnly, `SameSite=Strict`, path-scoped); e-mail verification enforced in staging/production | `test_auth*`, `test_security_authz.py` (CI) | Credential stuffing within limits, lockout bypass, JWT tampering (`alg`, `kid`, expiry), refresh reuse after rotation |
| 2 | Authorisation | 4 roles; patient-scoped access through consent and care-team grants; administrators cannot read health data (P7-02) | Live authorisation probe 78/78 (L, 2026-11-23); authz tests (CI) | Horizontal and vertical escalation on every patient-scoped route; grant/revoke timing |
| 3 | IDOR | UUID identifiers plus server-side ownership checks on every patient-scoped object | Probe above; server-render privacy probe 79/79 (L) | Substitute IDs across accounts on documents, reports, runs, approvals, notifications, exports |
| 4 | Privilege escalation | Role fixed at registration (no admin self-registration); unverified professionals limited (P7-03) | Tests (CI) | Mass assignment on `PATCH /users/me`, role in register body, professional verification bypass |
| 5 | Session fixation / revocation | New session per sign-in; sign-out and reset revoke sessions; access tokens checked against the session | Account-recovery tests; two-replica check (session refused on the other replica after reset, L 2026-11-26) | Fixation, revocation latency, parallel refresh races |
| 6 | Token replay | Verification/reset tokens: SHA-256 hashed, single use via atomic conditional update, expiry, purpose-bound | 33 tests incl. concurrent redemption on PostgreSQL (CI); replay across replicas (L) | Replay, race, cross-purpose use, token in logs or `Referer` (token is in the URL fragment) |
| 7 | Password reset | Identical 202 for every address; per-IP and per-address limits; all sessions revoked; lockout cleared | Tests (CI); real SMTP/STARTTLS sink (L 2026-11-26) | Enumeration by timing or content, host-header link poisoning (links use `APP_PUBLIC_URL`), flooding |
| 8 | Rate limiting | Sliding window on Redis (Lua, server clock), per IP; per-process fallback if Redis is down | Unit + Redis tests (CI); 10 of 30 concurrent sign-ins admitted across 2 replicas (L) | Bypass through `X-Forwarded-For` (P7-01), IPv6 rotation, endpoints without limits |
| 9 | SSRF | No server-side fetch of user-supplied URLs by design; LLM and embedding endpoints come from configuration only | Code review (L) | Any parameter that becomes a URL (document sources, report sharing, research agent when enabled) |
| 10 | SQL injection | SQLAlchemy with bound parameters; full-text queries parameterised | Tests (CI) | Search, filters, sort parameters, CSV import |
| 11 | XSS | React escaping; strict Content-Security-Policy (P7-04); no `dangerouslySetInnerHTML` of user content | Headers checked by the proxy probe 19/19 (L) | Stored XSS through document titles, extracted text, report content, notification text, file names |
| 12 | CSRF | Bearer access token in memory; refresh cookie `SameSite=Strict` and path-scoped; same-origin API through the Next.js proxy | Cookie tests (CI) | Cross-site refresh, login CSRF, CORS misconfiguration |
| 13 | File upload | PDF only: magic bytes, `%%EOF`, extension, 20 MB, 300 pages; encrypted PDFs refused; private object storage with presigned URLs | Upload tests (CI) | Polyglots, zip bombs in streams, path traversal in names, presigned URL scope and lifetime |
| 14 | PDF parsing | Extraction in background workers with timeouts; OCR fallback (Tesseract) | Timeout and malformed-PDF tests (CI) | Parser crashes, resource exhaustion, malicious fonts/images in the OCR path |
| 15 | Prompt injection | Documents treated as data; injection patterns flagged; safety and validation agent; citations verified | AI red-team 8/8 (L, Phase 7); evaluation cases (draft labels) | Indirect injection through uploaded documents and chat; instruction override; tool-call coercion |
| 16 | RAG data leakage | Retrieval filtered by owner/visibility/grants before ranking | RAG access tests (CI) | Cross-patient retrieval, shared/private visibility edges, citation leakage of other users' text |
| 17 | Agent tool misuse | Per-agent tool allow-lists bound to the patient; human approval bound to approver, content hash and expiry | Agent security tests (CI) | Approval bypass, replay of approvals, tool calls outside the bound patient |
| 18 | Live updates (SSE, not WebSocket) | Authenticated Server-Sent Events; Redis pub/sub; access changes applied before later events (PR1-01/02) | Stream tests incl. real Redis (CI) | Subscribing to other patients, revocation latency, connection exhaustion (5 per user per replica) |
| 19 | Redis exposure | Password-protected, internal network only, no published port in production | Compose config (L) | Reachability from the edge or the frontend container |
| 20 | Database access | Runtime role DML-only (`healthmax_app`); owner role for migrations only; superuser refused in deployed environments | Least-privilege step (CI) | Privilege from the API role, reachability, connection-string leakage |
| 21 | Object-store access | Separate application and admin identities; app cannot create buckets; open-store reproduction 0/15 | (L, Phase 9.3) | Anonymous access, bucket listing, presigned URL reuse |
| 22 | Backup exposure | Encrypted (age) backups, off-host target with backup-only credentials (staging not provisioned) | Drill passed, tamper and wrong key rejected (L) | Backup location permissions on a staging host |
| 23 | Secret leakage | Secrets only in env files from a secret manager; preflight rejects placeholders; Gitleaks in CI | Gitleaks clean on full history (L 2026-11-26, CI) | Error pages, logs, `/docs` and `/openapi.json` (404 at the proxy), client bundles, image layers |
| 24 | Container security | Non-root, read-only root filesystems, all capabilities dropped, `no-new-privileges`, digest-pinned images | Compose config; Trivy gate (CI) | Escape surface, writable paths, mounted sockets (none intended) |
| 25 | Deployment pipeline | Signed images (cosign), SBOM and provenance verification, commit-bound deploy, fail-closed preflight | Signing test 14/14 (CI); verifier 48/48 | Workflow permissions, secret scoping, artifact substitution, `pull_request_target`-style risks |
| 26 | Edge proxy (E10) | Caddy 2.11.9 with go-jose v3 HIGH (no upstream fix) | [E10 record](../decisions/E10-proxy-go-jose-decision-record.md) §9 | Confirm whether the advisory's affected functions are reachable with `TLS_MODE=acme` |

## Deliverables requested from the tester

1. Findings with severity (CVSS or the tester's scale), reproduction steps and affected endpoints.
2. A statement of what was **not** tested.
3. Explicit sign-off on E10 reachability (row 26), because the E10 decision depends on it.
4. A retest after fixes. Only then can the readiness report move "independent penetration test" to DONE.
