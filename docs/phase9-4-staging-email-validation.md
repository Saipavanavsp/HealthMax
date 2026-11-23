# Phase 9.4 — Staging e-mail validation (Stage 7)

Date: 2026-11-23. Status: **BLOCKED.** No SMTP provider, sender, recipients or credentials have been configured
through a secret manager (S7), and real delivery has not been approved (S8). **No e-mail was sent to any real
address**, and no real SMTP server was contacted.

## Required checks and their status

| Check | Staging status | Local evidence (Mailpit and a throwaway test CA, `.test` addresses; 2026-11-23) |
|---|---|---|
| TLS certificate validation | BLOCKED | Untrusted certificate → not delivered ("x509: certificate signed by unknown authority") |
| No plaintext fallback | BLOCKED | `require_tls=true` against a server without STARTTLS → not delivered |
| Authentication | BLOCKED | Wrong password refused; correct password delivered |
| Credential protection | BLOCKED | Password in a tmpfs file, never in the rendered config or the logs (all 4 scenarios) |
| Sender and recipient restrictions | BLOCKED | `render-config.sh` accepts only `local@domain.tld` addresses and a `host:port` smarthost; injection attempts refused (Phase 9.1; also a CI step) |
| One approved operational alert | BLOCKED | Needs S8 |
| Alert resolution message | BLOCKED | "RESOLVED" messages verified locally (Phase 9.1/9.2) |
| Operational content only | BLOCKED | Subject `[HealthMax FIRING:n] <alert> (<component>)`; body without UUIDs, e-mail addresses, health values or HTML (Phase 9.1 content suite). Alert labels come from metrics that carry only route templates and status codes |

The new security alerts (`HealthMaxAuthAbuse`, `HealthMaxAuthorizationProbing`) use the same receiver and carry no
user, IP or account data.

## To unblock

1. The operator puts the `ALERT_*` values (now listed in `staging.env.example`) in the staging env file from the
   secret manager.
2. The preflight "Alert e-mail" section shows PASS.
3. After written approval, follow the 5-step authorized delivery test in docs/phase9-1-email-validation.md: one
   synthetic alert to the approved operations recipient, then its resolution, then a header and content check.
