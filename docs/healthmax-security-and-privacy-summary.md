# HealthMax — Security and privacy summary (2026-11-23)

Developer-run evidence only. **No independent penetration test, privacy or regulatory review has been performed, and
no compliance is claimed.** Details: docs/security.md, docs/privacy.md, docs/threat-model.md,
docs/phase9-3-independent-security-audit.md, docs/residual-risk-register.md.

## Identity and access

* **Passwords and tokens:**
  * passwords hashed with Argon2id;
  * HS256 access tokens, algorithm pinned, required claims;
  * every request re-checks the server-side session.
* **Refresh token:** rotating, in an `HttpOnly`, `SameSite=strict` cookie scoped to `/api/v1/auth`; reuse revokes the
  whole session family.
* **Rate limits:** per client IP on sign-in, refresh and registration; account lockout after repeated failures.
* **Access policy, one place** (`access_control.py`):
  * patients see only their own data;
  * caregivers read only, with an active consent link;
  * professionals need a link, and verification to write;
  * administrators manage accounts and **never** see health data.
* **Verified live:** 78/78, including cross-patient reads, writes and deletes, revocation taking effect immediately,
  tampered tokens and anonymous access.

## Data protection

* Server-rendered HTML carries no patient data (79/79). No secrets in the browser bundles.
* Logs, audit and metrics carry no health values or tokens. The proxy access log strips query strings, cookies and
  `Authorization`.
* **Uploads:** PDF-only checks, size limits, encrypted PDFs refused, server-generated storage keys.
* **RAG:** document text is treated as untrusted, injection is neutralised, answers must be grounded and cited.
* **Agents:** tool permissions per agent, a safety agent before release, bound human approvals.
* **External processing off by default:** the LLM is local, external research is not approved, tracing is not
  approved.
* **Encryption:** in transit, TLS at the proxy and TLS-only SMTP. At rest, **only backups** are encrypted (age, two
  recipients); live data needs infrastructure encryption (BLOCKED).

## Platform and supply chain

* **Containers:** non-root, read-only, capability-free; monitoring local-only; least-privilege database and storage
  identities.
* **Configuration:** startup refuses unsafe settings; the preflight refuses placeholders and secret reuse.
* **Images:**
  * digest-pinned;
  * Trivy gate and SBOM;
  * keyless signatures and commit-bound SLSA provenance, verified fail-closed before SSH (local tests 13/13 and
    48/48; keyless path unproven).
* **Monitoring of vulnerabilities:**
  * weekly re-scan of the actual pins with all severities, plus an OSV Go cross-check;
  * alerts for sign-in abuse and authorization probing.
* **Open:**
  * E10 (Internet-facing proxy HIGH, no fix);
  * E3, E4, E11, E13, E14;
  * E8 (hash pinning);
  * P7-10 (account recovery and verification);
  * multi-replica recovery.

## Privacy gaps before any real data

* Jurisdiction-specific assessment and DPIA.
* Retention and deletion policy review.
* Processor agreements.
* Breach-response procedure.
* Deletion of the nine plaintext synthetic development backups.
