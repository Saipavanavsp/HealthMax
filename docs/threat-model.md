# Threat model (Phase 7)

Scope: the Docker Compose deployment of HealthMax AI (Phases 1–6) used for local development and demonstration
with simulated or test data. This is an internal review by the development team, **not an independent assessment**.

## System and trust boundaries

```
 Browser (patient / caregiver / professional / admin)
   │  HTTPS in production (HTTP on localhost in development)
   ▼
 [TB1] Next.js server (3000) ── rewrites /api/v1/* ──► [TB2] FastAPI (8000, localhost only)
                                                          │
          ┌───────────────────────────┬───────────────────┼──────────────────────┬──────────────────────┐
          ▼                           ▼                   ▼                      ▼                      ▼
   PostgreSQL 16 + pgvector     Redis 7 (rate limits, SeaweedFS S3 (private  Ollama on the host     Model artifacts
   (users, health data,         live-event pub/sub)   documents; presigned   (qwen3 / llama3.1;     (read-only,
   documents, agent runs,                             download URLs)         [TB3] untrusted model  checksummed)
   checkpoints, audit log)                                                   output)
```

| Boundary | Crossing | Controls |
| --- | --- | --- |
| TB1 browser → Next.js | all user input | same-origin app; security headers; no secrets in the browser except the in-memory access token |
| TB2 Next.js → API | every API call | JWT bearer (15 min) bound to a server-side session; HttpOnly SameSite=Strict refresh cookie scoped to `/api/v1/auth`; server-side authorization on every route |
| TB3 LLM output, retrieved documents, uploaded PDFs | untrusted content entering prompts and results | prompt-injection scan and neutralisation, grounding and citation checks, safety agent, no tool selection by the LLM |
| TB4 internal services | DB, Redis, object store, Ollama | bound to `127.0.0.1` / the Compose network; credentials from `.env` |

## Assets

| Asset | Sensitivity |
| --- | --- |
| Health measurements, ML outputs (anomaly runs, fall-like events, activity), reports, agent results | special-category health data |
| Uploaded medical documents, extracted page text, chunks, embeddings | special-category health data |
| Accounts: e-mail, name, password hash, sessions, care relationships, consents | personal data / credentials |
| Audit log | integrity-critical |
| JWT signing key, database, S3 and Redis credentials | secrets |
| Model artifacts and evaluation results | integrity (provenance claims) |

## Actors

Anonymous internet user; authenticated patient; caregiver (read-only on shared patients); healthcare professional
(read/write on shared patients; self-registration allowed, verification by an administrator); administrator;
malicious document author (content of an uploaded or library PDF); compromised or misbehaving LLM; local
attacker on the same host/network.

## Attack surface (measured 2026-11-14)

110 API operations (`/openapi.json`). Called without credentials, all return 401/403 except `POST /auth/register`,
`POST /auth/login`, `POST /auth/logout`, `GET /healthz`, `GET /readyz`. Plus: the Server-Sent Events stream
(`GET /stream`, bearer header), presigned object-store URLs (5 min), the Next.js pages, and the host ports
3000, 8000, 5432, 6379, 8333 bound to `127.0.0.1`.

## Threats (STRIDE) and mitigations

| # | Threat | Mitigation | Residual risk / finding |
| --- | --- | --- | --- |
| S1 | Credential stuffing, brute force | Argon2id; per-IP rate limit on register/login/refresh; account lockout after 5 failures | IP derived from client-controlled `X-Forwarded-For` (see findings) |
| S2 | Stolen refresh token | HttpOnly, SameSite=Strict, path-scoped cookie; rotation with reuse detection revokes the family | — |
| S3 | Stolen access token (XSS) | 15 min lifetime; token in memory only; React escaping | No Content-Security-Policy (see findings) |
| S4 | Impersonating a professional | Admin verification status; patient must grant access | Unverified professionals receive write access when granted (see findings) |
| T1 | Tampering with reports after approval | SHA-256 content hash bound to the approval and re-verified before recording/sharing | — |
| T2 | Prompt injection via documents | injection scan, neutralised text, documents never change tools/authorization | lexical defences only |
| T3 | Model artifact tampering | checksums verified before load | — |
| R1 | Repudiation of access | audit log for logins, reads by others, approvals, shares, exports | audit table writable by the app's DB role |
| I1 | Cross-patient data access | central `access_control` policy, tools without patient arguments, cross-patient check in the safety agent, visibility filter in retrieval | Administrators may read patient data (see findings) |
| I2 | Leakage through logs/traces/events | scrubbed traces, argument kinds only, no request bodies in logs, live events carry ids only | verified in Stage 3 |
| I3 | Health data to third parties | external LLM, PubMed, LangSmith all off unless explicitly approved | — |
| D1 | Resource exhaustion (LLM, uploads, streams) | upload size/page limits, agent concurrency limits, LLM semaphore, 5 streams per user, run rate limit | measured in Stage 7 |
| E1 | Privilege escalation (role change, admin APIs) | roles server-side, admin routes guarded by `require_roles(ADMIN)` | tested in Stage 2 |
| E2 | Agent acting beyond its authority | per-agent tool allow-lists, no write tools for records/thresholds, bound human approval | tested in Stage 5 |

Findings with severity, evidence and fixes: [penetration-testing.md](penetration-testing.md).
