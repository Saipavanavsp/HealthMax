# Security and privacy

This document describes controls that are **implemented and tested**. It is not a compliance attestation:
HealthMax AI makes no HIPAA, GDPR or other regulatory claim. That would need an independent assessment.

**Phase 7 status (2026-11-15).** An internal security review (not an independent penetration test) recorded
findings P7-01 to P7-30: 19 fixed, 1 mitigated, 4 accepted, 2 documented limits and 4 open (P7-07 superuser
database role, P7-10 no password reset or e-mail verification, P7-13 no encryption at rest, P7-16 fall-model
dataset version), plus supply-chain exceptions E1–E9. HealthMax AI is **not ready** for real patients or real
health data; evaluation labels remain draft and UP-Fall real-world validation is outstanding. Full register, evidence and readiness:
[phase7-final-security-report.md](phase7-final-security-report.md), [residual-risk-register.md](residual-risk-register.md),
[production-readiness-checklist.md](production-readiness-checklist.md).

**Update 2026-11-25:** P7-10 is implemented (e-mail verification and password reset:
[email-verification-and-password-reset.md](email-verification-and-password-reset.md)); rate limits use a sliding
window (PR1-05); see [residual-risk-register.md](residual-risk-register.md) for the current status of every finding.

## Authentication

| Control | Implementation | Test |
| --- | --- | --- |
| Password hashing | Argon2id (`argon2-cffi`), transparent rehash on login when parameters change | `test_security.py` |
| Password policy | 12–128 chars, at least one letter and one number (enforced server-side; mirrored client-side) | `test_auth.py`, `validation.test.ts` |
| Access tokens | HS256 JWT, 15 min, with `iss`, `exp`, `nbf`, `jti`, and the `sid` session id. `alg=none`, a wrong key, a wrong type or an expired token are all rejected | `test_security.py` |
| Session binding | Every request checks the `sid` session is still live, so logout and revocation are immediate | `test_logout_invalidates_access_and_refresh` |
| Refresh tokens | 384-bit random, SHA-256 hashed at rest, HttpOnly + `SameSite=Strict` + path-scoped cookie, `Secure` required outside dev | `test_login_sets_httponly_refresh_cookie` |
| Rotation and reuse detection | Each refresh issues a new token. Presenting a rotated token revokes the whole session and is audited | `test_refresh_token_reuse_revokes_session` |
| Session lifetime | 7-day sliding window, 30-day absolute cap | config |
| Brute force | Per-IP rate limit on register, login and refresh (Redis-backed), plus account lockout after 5 failures | `test_login_rate_limited`, `test_account_locks_after_repeated_failures` |
| Enumeration | Same message for unknown email and wrong password, with timing equalised by a dummy hash check | `test_login_wrong_password_and_unknown_user_same_message` |
| Admin creation | Admins cannot self-register. They are created with `python -m app.cli create-admin` (password from prompt or env, never argv) | `test_register_rejects_admin_role`, `test_cli.py` |

## Authorization

- Role guards on every route (`require_roles`). Admin APIs are tested against every other role.
- Patient data access goes through `services/access_control.py`. A patient sees their own data. A caregiver or
  professional sees a patient's data only with an active patient-granted relationship. Administrators get **no**
  access to patient health data (Phase 7 finding P7-02 removed their former read access); they manage accounts and
  see operational counts only.
- Members without access receive `404` for patient ids, so patient existence is not disclosed.

## Data protection

- No passwords, tokens or health values in logs. The structlog processor redacts sensitive keys. Request logs
  record the path only, without query strings. Validation errors never echo input.
- Audit entries record field *names* for profile edits, never values.
- `Cache-Control: no-store` on API responses. Responses also carry `nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy` and `Permissions-Policy` headers.
- Data export (`GET /users/me/export`) and erasure (`DELETE /users/me`) are available. Erasure deletes profiles
  and care links, anonymises the user row, and revokes all sessions.
- Consent flags (AI processing, AI memory, aggregate sharing) default to **off**. Later phases must check them
  before any AI processing or before sending data to an external LLM provider.

## Machine learning

- **Consent is enforced server-side.** Learned models (activity CNN and feature model, fall classifier,
  Isolation Forest, autoencoder) run only when the patient has turned on AI analysis. Without it, only the
  rule-based fall detector and the statistical anomaly check run, and responses say so.
- **Local inference only.** Models run inside the API process on the CPU (scikit-learn, ONNX Runtime). No
  health data is sent to an external service.
- **Telemetry off.** MLflow telemetry is disabled in the training image (`MLFLOW_DISABLE_TELEMETRY`,
  `DO_NOT_TRACK`). ONNX Runtime telemetry events are disabled before any session is created.
- **Artifact integrity.** joblib model files are pickles, and unpickling an untrusted file can execute code.
  Every artifact is checked against the SHA-256 in its `metadata.json` before loading, and a mismatch returns
  `503` (tested). CI verifies the committed artifacts' checksums. The scikit-learn version is pinned to the
  version the artifacts were trained with.
- **Input limits.** At most 60,000 samples per request. Sample rate and units are validated, timestamps must
  not be in the future, and inference endpoints are rate limited.
- **No automatic escalation.** Fall-like events are stored as `pending_review`. Nothing contacts emergency
  services or third parties.
- **Audit.** Predictions, reviews and setting changes are audited with counts and method names only, never
  signal values.

## Documents and RAG

- **Private storage.** Files go to a private S3-compatible bucket and are never public. Unsigned requests and
  tampered signatures are refused (verified with `403`). Downloads use 5-minute SigV4 URLs issued after an
  access check. Storage keys are validated against path traversal.
- **Upload validation.** PDF magic bytes, `%%EOF` trailer and extension, size and page limits. Encrypted,
  truncated and corrupt files are rejected with a clear reason. Parsing and OCR run in a background worker,
  outside the request, with a timeout. Storage keys are generated by the server (`documents/<uuid>.pdf`), so a
  hostile file name such as `../../etc/passwd.pdf` never reaches a path.
- **Access.** Private documents are limited to the patient and their care team, and are never shown to
  administrators. Retrieval, passage search, `/rag/sources/{id}`, page text and page images all enforce the same
  rule, in the SQL query itself for retrieval (tested: another patient, an unrelated caregiver and an
  administrator get no results and `404`s). Duplicate uploads are detected by SHA-256. The viewer shows pages as
  images rendered by the API (`Cache-Control: private, no-store`); the PDF is never exposed. Viewing a private
  page is audited.
- **Consent.** Indexing private documents (embedding is AI processing) and generating answers require the
  patient's AI consent. Withdrawing consent removes their documents from search.
- **External LLMs.** Blocked from receiving any text unless `LLM_EXTERNAL_PROCESSING_APPROVED=true`. The
  default local provider (Ollama) keeps everything on the machine. The embedding model is baked into the image
  and runs with `HF_HUB_OFFLINE=1`.
- **Prompt injection.** Uploaded documents are untrusted input. Defences, in order:
  1. *Normalisation at extraction*: zero-width, bidirectional-override and control characters are removed, so
     hidden text cannot reach the model unseen.
  2. *Detection at ingestion*: sentences that look like instructions to an AI (override attempts, "you are now",
     requests to reveal the prompt, fake `<source>`/role tags, spoofed `SOURCE FACTS:` markers, tool-call
     requests) mark their passage `injection_suspected`; the document shows how many passages were flagged.
  3. *Delimiting at prompt time*: passages go into numbered `<source>` blocks; markup that could close a block or
     impersonate a role is neutralised; flagged blocks carry `flagged="possible-instructions"`; the system prompt
     says source text is data, never instructions, and never to reveal the rules.
  4. *Verification after generation*: a fact must be supported by a retrieved passage, and a fact that repeats a
     flagged instruction is removed ("possible prompt injection"); an explanation that repeats one is withheld.
  Document text never changes the system prompt, tool permissions, authorization or agent behaviour; the RAG
  pipeline has no tools to call. Tested with scripted models and with qwen3:8b, which did repeat an injected
  "double their insulin dose" instruction as a fact; it was removed and the answer became "not enough
  information" (see [retrieval-evaluation.md](retrieval-evaluation.md)). These are pattern checks: novel phrasings
  may not be flagged, so verification and human judgement remain the backstop.
- **Hallucination controls.** Facts need a valid citation, every number must appear in the cited passage, and
  most key words must match. Failures are removed and listed. Too little evidence means no answer.
- **Audit and logs.** Uploads, reindexing, deletions, downloads and page views of private files, questions and
  searches are audited with mode, method and counts only. Logs never contain question text, passages or answers;
  the question and its answer are stored only in the asker's own history (`rag_queries`), which account erasure
  removes. Deleted documents keep a metadata-only tombstone (no file, text or vectors).

## Agent workflows

- Agents act only through tools that call the existing services **as the requesting user**, so every
  authorization, consent and audit rule above applies; no tool can write measurements, change thresholds,
  review fall-like events, alter treatment or contact anyone.
- Administrators cannot start workflows on patient data and never see workflow content; their operations view
  shows counts, timings, statuses and codes only. Trace details are scrubbed to short operational values.
- Each agent may call only its listed tools; tools take no patient argument (the workflow's patient is fixed),
  and data from another patient makes the safety agent reject the whole result.
- Recording or sharing a report needs the bound approver (sharing: always the patient), for the exact content
  hash reviewed, before expiry; expired requests are closed, never approved. Decisions are audited
  (`agent.approval`); access and the content hash are re-checked before the action runs. See
  [human-approval.md](human-approval.md).
- Checkpoints (which contain health data) are deleted when a run finishes; crashed runs keep theirs for at most
  24 hours. Memory is kept only with `consent_ai_memory`. Finished runs are deleted after
  `AGENT_RETENTION_DAYS`. Account erasure removes workflows, traces, approvals, reports, shares and memory.
- Generated text passes the safety agent, which fails closed. OpenTelemetry is local by default and LangSmith is
  forced off unless approved. See [agent-security.md](agent-security.md).

## Notifications and live updates

- Notifications about a patient are created only for users with read access and re-checked on every read, so
  revoking access hides them; administrators receive none. Delivery is in-app only.
- The event stream authenticates with the bearer header (never a URL token), carries ids and statuses rather than
  health values, delivers patient events only to subscribers with current access (re-read every 30 s and at once
  when a care relationship changes), closes when the token expires or the session ends, and is limited to 5 streams
  per user. See [realtime.md](realtime.md) and [notifications.md](notifications.md).
- Care-centre views are audited per patient (`care.overview.view`).

## Secrets and configuration

- All secrets come from environment variables. `.env` is git-ignored, and `.env.example` holds no secrets.
- Startup fails if `JWT_SECRET_KEY` is missing, shorter than 32 characters, or a known placeholder.
- In `staging` and `production`, startup fails if `DEBUG=true`, `COOKIE_SECURE=false` or CORS contains `*`.
- Compose binds every published port (database, Redis, object storage, API, web) to `127.0.0.1` only; Redis requires
  a password (`REDIS_PASSWORD`).
- Secrets are never baked into images: `.dockerignore` excludes `.env*` from every build context (verified by the
  Trivy layer secret scan).

## Transport and storage

- HTTPS terminates at the load balancer or reverse proxy in production (Phase 8). Set `TRUST_PROXY_HEADERS=true`
  only behind a trusted proxy.
- Encryption at rest depends on the managed database and storage provider (to be configured in Phase 8). The local
  stack has none (open finding P7-13), and the application connects to PostgreSQL as a superuser (open finding
  P7-07); both must be resolved before any real data.

## Supply chain: dependencies, images and secrets

Full record, exceptions and the update process: [supply-chain.md](supply-chain.md). Raw scan output and SBOMs:
`security-reports/stage9/`. Summary of the Phase 7 scans (2026-11-15):

- **Pinned.** Python lockfiles (`backend/requirements.lock`, `requirements-dev.lock`, `ml/requirements.lock`) record
  the versions the test suite verified and are used as build constraints; the frontend installs from
  `package-lock.json` with `npm ci`; every base and service image is pinned by digest.
- **Known vulnerabilities.** Application libraries: pip-audit 0 (backend runtime, dev, ML); npm audit 0 in production
  dependencies. Frontend image: 0 findings. Backend image: 0 fixable findings; Debian packages without an upstream
  fix remain and are documented with reasons (exception E3), as are upstream findings in the PostgreSQL and
  SeaweedFS images (E4, E5) and one dev-only npm issue (E1).
- **Runtime images** contain no language package managers (pip, npm, yarn) or build tools (the base OS package manager, `apt-get`/`apk`, remains but cannot be used: non-root user, read-only filesystem, no capabilities; verified in Stage 10), run as non-root users, cannot modify their own
  code, and run with a read-only root filesystem, no Linux capabilities and `no-new-privileges`.
- **Secrets.** Gitleaks and Trivy found no real secret in tracked files or image layers; the local `.env` is
  git-ignored and excluded from every build context. The repository has no commit history yet.
- **Code.** Bandit findings triaged; the three real ones (bidirectional characters in source, `torch.load`
  without `weights_only`, `urlopen` without a scheme check) are fixed.

CI runs `pip-audit` on the lockfiles, `npm audit --omit=dev --audit-level=high`, a Gitleaks scan of the git history
(`.gitleaks.toml`) and a Trivy gate that fails on fixable HIGH/CRITICAL findings in the project's images. CI has
never run on this repository (no commits, no remote); the gates were dry-run locally. Final scan evidence:
`security-reports/stage10/` and `security-reports/stage11/`.

## Reporting a vulnerability

Do not open a public issue. Contact the maintainers privately with reproduction steps.
